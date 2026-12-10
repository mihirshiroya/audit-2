# Benchmark results (Phase 11)

Measured on 10 December 2026 with `manage.py benchmark_detection` on synthetic procure-to-pay data from `data/generator/generate.py` (seed 7, 2.3% planted anomalies). Every number here comes from the JSON files in this folder. Nothing is projected.

| File | What it is |
|-|-|
| [`phase11-100k.json`](phase11-100k.json) | Extended run: 100,000 transactions, rules + ML, with per-stage timing and memory |
| [`phase11-10k.json`](phase11-10k.json) | PRD-size run: 10,000 transactions, rules + ML, with drift and group flag rates |
| [`phase11-model.json`](phase11-model.json) | Model training metrics on the held-out chronological test split |
| [`phase11-rag.json`](phase11-rag.json) | Policy retrieval evaluation on the 50-case gold set |
| `phase9-10k.json`, `phase10-10k.json` | Earlier rules-only runs, kept for comparison |

## Environment

| | |
|-|-|
| Machine | Vercel Sandbox VM, 2 vCPU, 4.2 GB RAM, 6 GB swap added for the 100k run |
| Database | PostgreSQL 16 with pgvector, same host |
| Settings | `DJANGO_DEBUG=false`, Celery inline (no Redis), Gemini disabled |
| Models | XGBoost `ml-v1`, Isolation Forest, BGE-small embeddings, MiniLM cross-encoder (all CPU) |

## Results against the PRD §15 targets

| Metric | Target | 10k | 100k | Status |
|-|-|-|-|-|
| Seeded anomaly recall | ≥ 90% | 97.4% (224 / 230) | 97.96% (2,254 / 2,301) | Met |
| False-positive rate | ≤ 5% | 0.53% | 0.46% | Met |
| Precision | ≥ 70% (aspirational) | 81.2% | 83.4% | Met |
| Review workload reduction | ≥ 95% (aspirational) | 97.2% (276 flagged) | 97.3% (2,704 flagged) | Met |
| Detection run time | < 60 s on 10k | **7.6 s** | **74.9 s** | Met at 10k. **Missed at 100k** |
| End-to-end audit on 10k | < 5 min (aspirational) | 79 s wall, incl. generation, upload, run, checks and report | 12 min 53 s wall | Met at 10k |
| Paginated API p95 | < 500 ms | 53 ms | 212.5 ms (dashboard 262 ms) | Met |
| Report generation | < 15 s (aspirational) | 0.68 s, 5 pages | 1.09 s, 5 pages | Met |
| Retrieval hit@5 | ≥ 95% | 100% (42 / 42 positive cases) | n/a | Met |
| Citation accuracy (live Gemini, clause + exact quote) | ≥ 90% | **Not measured** | **Not measured** | **Open** |
| Verdict accuracy, unsupported-claim rate, schema validity | ≥ 90%, ≤ 5%, ≥ 99% | **Not measured** | **Not measured** | **Open** |
| Correct refusal rate | ≥ 90% | 100% retrieval-level (8 / 8 negatives) | n/a | Met offline only |

The deterministic citation check (every finding's mapped policy clause resolves to a clause in an effective policy version) passed for all 280 findings at 10k and all 2,740 at 100k. That is a mapping check, not the PRD's citation-accuracy metric, which needs Gemini.

## 100k stage profile

| Stage | Time | Peak RSS |
|-|-|-|
| Generate CSV | 41.5 s | |
| Upload, validate and load (100,000 rows) | 66.6 s | 1.4 GB |
| Load detection context (ORM objects for the whole ledger) | 32.4 s | +2.3 GB, to 3.0 GB |
| 13 rules | 13.4 s (R-007 slowest at 1.7 s) | |
| ML scoring: features 4.2 s, models + SHAP 9.7 s, persist scores | 27.3 s | 3.1 GB |
| **Detection run total** | **74.9 s** | **3.1 GB** |
| Deterministic citation check (2,740 findings) | 581 s | 1.4 GB |
| API latency probe (75 requests) | 3.7 s | |
| Report (PDF) | 1.1 s | |

Detection time scales roughly linearly: 7.6 s at 10k and 74.9 s at 100k (9.9×).

## Limitations and missed targets

1. **Detection at 100k missed the 60 s figure (74.9 s).** The PRD target is set for 10k, which passes with large headroom, but the harness checks 60 s at every size and we report the miss. Context loading (32.4 s) and ML scoring (27.3 s) take 80% of the run; the 13 rules take 13.4 s.
2. **Peak memory is 3.1 GB at 100k, and the first attempt was killed.** The first 100k attempt (with `DJANGO_DEBUG=true` and no swap) was OOM-killed at 3.1 GB during ML scoring on this 4.2 GB host. The measured run needed swap (322 MB used). The cause is `Context.for_version`: `select_related` gives each transaction its own copy of its vendor, employee, PO, invoice, payment and department, so roughly 800,000 model objects stay in memory. A 100k audit needs a host with at least 6 GB free today.
3. **The deterministic citation check is slow (581 s for 2,740 findings, about 0.21 s each).** For each finding it runs the full retrieval (query embedding, pgvector search and cross-encoder rerank on CPU) even though only the mapped clause is being checked. This affects the benchmark and the finding detail page (about 0.2 s per open), not the detection run.
4. **No live Gemini evaluation.** Gemini was disabled for both runs, so citation accuracy, verdict accuracy, unsupported-claim rate and schema validity against the model remain unmeasured. The harness supports it with `--ai-sample N` and a key; see `docs/SETUP.md`.
5. **Rule precision varies.** All 450 false positives at 100k come from two rules: R-007 "Unusual vendor payment" (19 true of 379 flagged, 5% precision) and R-004 "Missing mandatory purchase order" (289 of 379). R-008 "Benford first-digit deviation" flagged nothing, because the generator does not plant a Benford pattern large enough to trigger it.
6. **Synthetic data only.** Recall and precision measure how well the rules find the patterns the generator plants. They say nothing about fraud schemes the generator does not produce, or about real ledgers.
7. **Latency was probed in-process.** API p95 uses Django's test client on the same host, so it excludes network, TLS and browser time. The dashboard p95 rose from 55 ms at 10k to 262 ms at 100k; it is still under target but is the endpoint to watch.
8. **Single run per size.** We ran each size once with one seed, so there are no confidence intervals.

## Reproduce

```bash
cd Backend
DJANGO_DEBUG=false DJANGO_SECRET_KEY=<any long value> GEMINI_API_KEY= \
  uv run python manage.py benchmark_detection --rows 100000 --seed 7 --out ../docs/benchmarks/phase11-100k.json
```

The command creates a throwaway organization inside one transaction and rolls it back at the end, so your demo data is untouched (pass `--keep` to keep it). It prints a warning listing any missed target. For the 100k run it printed `Missed targets: detectionUnder60s`. The `environment` and `profile` blocks in `phase11-100k.json` were added from a stage-timing wrapper around the same command.
