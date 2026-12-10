import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ai.evaluation import corpus_digest, evaluate_retrieval, evaluate_verdicts
from ai.models import PolicyEvaluation
from ai.provider import get_provider
from organizations.models import Organization


class Command(BaseCommand):
    help = "Evaluate policy retrieval on the fictional gold set. Live Gemini calls require --live and a budget."

    def add_arguments(self, parser):
        parser.add_argument("--live", action="store_true")
        parser.add_argument("--organization")
        parser.add_argument("--limit", type=int, default=12)
        parser.add_argument("--out", help="Also write the retrieval comparison to this JSON file.")

    def handle(self, *args, **options):
        if not options["live"]:
            result = evaluate_retrieval()
            summary = {key: value for key, value in result.items() if key not in {"cases", "precisionRecall"}}
            if options["out"]:
                with open(options["out"], "w", encoding="utf-8") as file:
                    json.dump({**summary, "cases": result["cases"]}, file, indent=2, ensure_ascii=False)
                    file.write("\n")
            self.stdout.write(json.dumps(summary, indent=2))
            return
        if not 1 <= options["limit"] <= settings.GEMINI_MAX_REQUESTS_PER_RUN:
            raise CommandError("Use at least one case and stay within GEMINI_MAX_REQUESTS_PER_RUN.")
        organization = Organization.objects.filter(slug=options["organization"]).first()
        if organization is None:
            raise CommandError("Choose an existing organization with --organization.")
        provider = get_provider()
        if provider is None:
            raise CommandError("GEMINI_API_KEY is required for --live.")
        metrics = evaluate_verdicts(provider, options["limit"])
        PolicyEvaluation.objects.create(organization=organization, corpus_sha256=corpus_digest(), metrics=metrics)
        self.stdout.write(json.dumps(metrics, indent=2))
