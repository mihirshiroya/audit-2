from django.core.management.base import BaseCommand, CommandError

from organizations.models import Organization

from ...mcp_server import build_server


class Command(BaseCommand):
    help = "Serve the read-only audit tools over MCP (stdio by default) for one organization."

    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True, help="Organization slug the server is scoped to")
        parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
        parser.add_argument("--host", default="127.0.0.1")
        parser.add_argument("--port", type=int, default=8765)

    def handle(self, *args, organization, transport, host, port, **options):
        org = Organization.objects.filter(slug=organization).first()
        if org is None:
            raise CommandError(f"No organization with slug {organization!r}.")
        server = build_server(org)
        if transport == "http":
            server.run(transport="http", host=host, port=port)
        else:
            server.run(transport="stdio", show_banner=False)
