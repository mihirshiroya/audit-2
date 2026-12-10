"""System checks that run with `manage.py check --database default` and before `migrate`."""

from django.core.checks import Error, Tags, register
from django.db import DatabaseError, connections


def database_encodings(alias="default"):
    with connections[alias].cursor() as cursor:
        cursor.execute("SHOW server_encoding")
        server = cursor.fetchone()[0]
        cursor.execute("SHOW client_encoding")
        client = cursor.fetchone()[0]
    return server, client


@register(Tags.database)
def check_utf8_database(app_configs=None, databases=None, **kwargs):
    """Vendor names, policy text and evidence can be in any script, so a non-UTF-8 database would corrupt them."""
    errors = []
    for alias in databases or []:
        try:
            server, client = database_encodings(alias)
        except DatabaseError:
            continue
        if server.upper() not in {"UTF8", "UTF-8"}:
            errors.append(
                Error(
                    f"Database '{alias}' uses {server} encoding; Audit Copilot needs UTF8.",
                    hint=(
                        "Recreate it with: CREATE DATABASE <name> ENCODING 'UTF8' TEMPLATE template0 "
                        "LC_COLLATE 'C.UTF-8' LC_CTYPE 'C.UTF-8';"
                    ),
                    id="common.E001",
                )
            )
        if client.upper() not in {"UTF8", "UTF-8"}:
            errors.append(
                Error(
                    f"Database '{alias}' connection uses {client} client encoding.",
                    hint="Keep OPTIONS['client_encoding'] = 'UTF8' in DATABASES.",
                    id="common.E002",
                )
            )
    return errors
