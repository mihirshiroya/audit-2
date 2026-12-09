from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from organizations.models import Department, Membership, Organization

APEX = {"slug": "apex-manufacturing", "name": "Apex Manufacturing Pvt. Ltd.", "base_currency": "INR"}

# Fictional organization from PRD §1 and §9 (12 departments).
APEX_DEPARTMENTS = (
    ("PROC", "Procurement"),
    ("FIN", "Finance"),
    ("AP", "Accounts Payable"),
    ("PROD", "Production"),
    ("QA", "Quality Assurance"),
    ("SCM", "Supply Chain and Logistics"),
    ("WH", "Warehouse"),
    ("MNT", "Maintenance"),
    ("SALES", "Sales and Marketing"),
    ("HR", "Human Resources"),
    ("IT", "Information Technology"),
    ("RND", "Research and Development"),
)

DEMO_EMAIL_DOMAIN = "@audit-copilot.test"


class Command(BaseCommand):
    help = "Create Apex Manufacturing with its 12 departments and add the demo accounts as members."

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            action="append",
            default=[],
            help="Also add this existing account to Apex. Repeat for more accounts.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        organization, created = Organization.objects.get_or_create(slug=APEX["slug"], defaults=APEX)
        departments = 0
        for code, name in APEX_DEPARTMENTS:
            _, added = Department.objects.get_or_create(organization=organization, code=code, defaults={"name": name})
            departments += added

        users = User.objects.filter(email__iendswith=DEMO_EMAIL_DOMAIN)
        extra = [email.strip().lower() for email in options["email"]]
        if extra:
            users = users | User.objects.filter(email__in=extra)
            missing = set(extra) - set(User.objects.filter(email__in=extra).values_list("email", flat=True))
            for email in sorted(missing):
                self.stderr.write(self.style.WARNING(f"No account found for {email}."))

        members = 0
        for user in users.distinct():
            membership, added = Membership.objects.get_or_create(user=user, defaults={"organization": organization})
            if membership.organization_id != organization.pk:
                self.stderr.write(self.style.WARNING(f"{user.email} already belongs to another organization."))
            members += added

        verb = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(f"{verb} {organization.name}: {departments} new departments, {members} new members.")
        )
