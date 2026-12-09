import os
import re
from datetime import UTC
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import psycopg
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import Q
from psycopg import sql
from psycopg.rows import dict_row

from accounts.models import User

LEGACY_BCRYPT = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")


def read_legacy_users(url):
    parsed = urlsplit(url)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    schema = params.pop("schema", "public")
    # Prisma-specific pool options are not libpq connection parameters.
    for name in ("connection_limit", "pool_timeout", "pgbouncer"):
        params.pop(name, None)
    dsn = urlunsplit(parsed._replace(query=urlencode(params)))
    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        connection.read_only = True
        return connection.execute(
            sql.SQL("""
            SELECT id, email, password, "firstName", "lastName", "isEmailVerified", "isActive",
                   role, provider, "googleId", avatar, "lastLoginAt", "emailVerifiedAt",
                   "createdAt", "updatedAt"
            FROM {} ORDER BY id
        """).format(sql.Identifier(schema, "users"))
        ).fetchall()


def utc(value):
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


class Command(BaseCommand):
    help = "Check or import users from a snapshot of the Prisma PostgreSQL database."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Save the import. The default is a dry run.")

    def handle(self, *args, **options):
        source_url = os.getenv("LEGACY_DATABASE_URL")
        if not source_url:
            raise CommandError("Set LEGACY_DATABASE_URL to a read-only legacy PostgreSQL snapshot.")
        try:
            rows = read_legacy_users(source_url)
        except (psycopg.Error, ValueError) as exc:
            raise CommandError("Could not read the legacy users table. Check the snapshot and connection.") from exc

        try:
            imported, skipped = self.import_users(rows, apply=options["apply"])
        except IntegrityError as exc:
            raise CommandError(
                "The import conflicted with an existing Django account. No users were imported."
            ) from exc

        verb = "Imported" if options["apply"] else "Would import"
        self.stdout.write(self.style.SUCCESS(f"{verb} {imported} users. Skipped {skipped} existing IDs."))

    @transaction.atomic
    def import_users(self, rows, *, apply):
        imported = skipped = 0
        emails, subjects = set(), set()
        for row in rows:
            user_id, email, subject = row["id"], row["email"].strip().lower(), row["googleId"] or None
            if not email or email in emails or (subject and subject in subjects):
                raise CommandError("Legacy accounts have conflicting email addresses or Google identities.")
            emails.add(email)
            if subject:
                subjects.add(subject)
            duplicate = Q(email__iexact=email)
            if subject:
                duplicate |= Q(google_id=subject)
            if User.objects.filter(duplicate).exclude(pk=user_id).exists():
                raise CommandError(f"Legacy user {user_id} conflicts with an existing Django account.")
            if User.objects.filter(pk=user_id).exists():
                skipped += 1
                continue

            password = row["password"]
            if password and not LEGACY_BCRYPT.fullmatch(password):
                raise CommandError(f"Legacy user {user_id} has an unsupported password hash.")
            if row["role"] not in User.Role.values or row["provider"] not in User.Provider.values:
                raise CommandError(f"Legacy user {user_id} has an unsupported role or provider.")

            if apply:
                user = User(
                    id=user_id,
                    email=email,
                    first_name=row["firstName"],
                    last_name=row["lastName"],
                    is_email_verified=row["isEmailVerified"],
                    is_active=row["isActive"],
                    role=row["role"],
                    provider=row["provider"],
                    google_id=subject,
                    legacy_google_link=bool(subject),
                    avatar=row["avatar"],
                    last_login=utc(row["lastLoginAt"]),
                    email_verified_at=utc(row["emailVerifiedAt"]),
                    created_at=utc(row["createdAt"]),
                )
                if password:
                    user.password = f"bcrypt${password}"
                else:
                    user.set_unusable_password()
                user.save(force_insert=True)
                User.objects.filter(pk=user.pk).update(updated_at=utc(row["updatedAt"]))
            imported += 1
        return imported, skipped
