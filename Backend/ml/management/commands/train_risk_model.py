import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ml.training import TrainingError, train


class Command(BaseCommand):
    help = "Train a new risk model version on a generated, labelled ledger and print its test-split metrics."

    def add_arguments(self, parser):
        parser.add_argument("--rows", type=int, default=10_000)
        parser.add_argument("--seed", type=int, default=11)
        parser.add_argument("--out", type=Path, help="Also write the metrics and training card JSON to this file.")

    def handle(self, *args, **options):
        try:
            model = train(rows=options["rows"], seed=options["seed"])
        except TrainingError as error:
            raise CommandError(str(error)) from error
        card = {
            "version": model.label,
            "weights": model.weights,
            "threshold": model.threshold,
            "metrics": {key: value for key, value in model.metrics.items() if key != "prCurve"},
            "training": model.training,
        }
        text = json.dumps(card, indent=2)
        self.stdout.write(text)
        if options["out"]:
            options["out"].parent.mkdir(parents=True, exist_ok=True)
            options["out"].write_text(text + "\n", encoding="utf-8")
        blended = model.metrics["models"]["blended"]
        self.stdout.write(
            self.style.SUCCESS(
                f"Trained {model.label}: blended AP {blended['averagePrecision']}, "
                f"precision {blended['precision']}, recall {blended['recall']} at threshold {model.threshold}."
            )
        )
