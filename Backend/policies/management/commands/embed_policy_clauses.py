from django.core.management.base import BaseCommand, CommandError

from policies.embeddings import get_embedder
from policies.models import PolicyClause
from policies.retrieval import index_clauses


class Command(BaseCommand):
    help = "Build pgvector embeddings for every policy clause that has none for the configured model."

    def handle(self, *args, **options):
        embedder = get_embedder()
        if embedder is None:
            raise CommandError("Embeddings are off or the model could not be loaded. Check POLICY_EMBEDDINGS.")
        added = 0
        clauses = PolicyClause.objects.order_by("version_id", "position")
        for start in range(0, clauses.count(), 256):
            added += index_clauses(clauses[start : start + 256])
        self.stdout.write(self.style.SUCCESS(f"Embedded {added} clauses with {embedder.name}."))
