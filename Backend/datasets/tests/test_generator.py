import csv
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "data" / "fixtures" / "p2p-500"


def load_generator():
    spec = importlib.util.spec_from_file_location("p2p_generator", ROOT / "data" / "generator" / "generate.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def digests(directory: Path) -> dict[str, str]:
    files = sorted(directory.glob("*.csv")) + sorted((directory / "ground_truth").glob("*.csv"))
    return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def test_same_seed_produces_identical_files(tmp_path):
    generator = load_generator()
    generator.generate(500, 42, tmp_path / "a")
    generator.generate(500, 42, tmp_path / "b")
    assert digests(tmp_path / "a") == digests(tmp_path / "b")
    assert digests(tmp_path / "a") == digests(FIXTURE)


def test_different_seed_changes_output(tmp_path):
    generator = load_generator()
    generator.generate(500, 7, tmp_path / "other")
    assert digests(tmp_path / "other")["transactions.csv"] != digests(FIXTURE)["transactions.csv"]


def test_fixture_anomaly_rate_and_hard_negatives():
    manifest = json.loads((FIXTURE / "manifest.json").read_text())
    assert 0.02 <= manifest["anomaly_rate"] <= 0.03
    with (FIXTURE / "ground_truth" / "labels.csv").open() as handle:
        labels = list(csv.DictReader(handle))
    scenarios = {row["scenario"] for row in labels if row["label"] == "hard_negative"}
    assert {"reversal", "installments", "weekend_posting", "partial_delivery"} <= scenarios


def test_labels_never_appear_in_upload_files():
    for path in FIXTURE.glob("*.csv"):
        header = path.read_text().splitlines()[0].split(",")
        assert not {"label", "scenario", "is_anomaly"} & set(header), path.name
