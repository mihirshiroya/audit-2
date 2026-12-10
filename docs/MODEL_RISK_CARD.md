# Model risk card: `ml-v1` transaction risk score

| | |
|-|-|
| Model | `ml-v1`, trained 10 December 2026 |
| Owner | Audit analytics (Admin configures, Risk Manager reviews) |
| Purpose | Rank transactions for review so auditors look at the riskiest items first |
| Not for | Deciding that fraud happened, hiding findings, or scoring people |
| Code | `Backend/ml/` (features, training, scoring, SHAP, PSI, group flag rates) |
| Evidence | [`benchmarks/phase11-model.json`](benchmarks/phase11-model.json), [`benchmarks/phase11-10k.json`](benchmarks/phase11-10k.json), [`benchmarks/RESULTS.md`](benchmarks/RESULTS.md) |

## 1. How the score is used

Detection rules create every finding. The model only orders them and points at unusual transactions that no rule caught.

The risk score is a 0 to 100 blend:

$$\text{risk} = 100 \times (0.5 \cdot \text{rule} + 0.2 \cdot \text{XGBoost} + 0.3 \cdot \text{Isolation Forest})$$

with three safeguards in `Backend/ml/scoring.py`:

- ML never hides a finding: findings come only from rules, and the model can raise their priority.
- A transaction hit by a rule marked "requires human review" keeps at least its rule score, whatever the model says.
- If scoring fails, the run still completes on rules alone, and the run summary records the failure.

Bands: high, medium and low, with a review threshold of 33. Admins can change the weights and bands, or switch ML off, in `/settings`. Each change creates a new configuration version that later runs record.

## 2. Training data

| | |
|-|-|
| Source | `data/generator/generate.py`, 10,000 synthetic transactions, seed 11 |
| Labels | The anomaly patterns the generator plants (2.3%) |
| Split | Chronological 60 / 20 / 20 by posting order, grouped by invoice or PO so a pair never crosses splits |
| Train | 6,082 transactions, 132 anomalies, 24 Apr 2025 to 6 Mar 2026 |
| Validation | 1,962 transactions, 42 anomalies, 5 Jan to 18 May 2026 |
| Test | 1,956 transactions, 56 anomalies, 18 Mar to 20 Jul 2026 |
| Features | 15 PRD §10 features, for example log amount, missing PO, amount against approval limit, vendor age, GL z-score, Benford deviation, bank-change recency |
| Excluded | Names, addresses, bank account numbers and department are not model inputs |
| Imbalance | XGBoost `scale_pos_weight` 45.1; threshold tuned for a missed anomaly costing 20 reviews |

## 3. Test performance (held-out chronological split, threshold 33)

| Model | PR-AUC | ROC-AUC | Precision | Recall | F1 | FP | FN |
|-|-|-|-|-|-|-|-|
| Rules only | 0.855 | 0.996 | 64.4% | 100% | 0.783 | 31 | 0 |
| Logistic regression (baseline) | 0.502 | 0.869 | 15.7% | 73.2% | 0.259 | 220 | 15 |
| Isolation Forest | 0.096 | 0.696 | 6.1% | 48.2% | 0.109 | 413 | 29 |
| XGBoost | 0.627 | 0.898 | 60.4% | 57.1% | 0.587 | 21 | 24 |
| **Blended (shipped)** | **0.890** | **0.997** | **71.8%** | **100%** | **0.836** | **22** | **0** |

The blend keeps the rules' 100% recall and cuts false positives from 31 to 22. The models on their own are clearly weaker than the rules, which is why they never create or remove findings.

Top features by mean absolute SHAP: log amount (1.39), missing PO (1.23), amount against approval limit (0.83), vendor age (0.66), vendor prior payments (0.49).

## 4. Monitoring on a scored run (10k benchmark, seed 7)

| Check | Result |
|-|-|
| Rows scored | 10,000: 100 high, 176 medium, 9,724 low |
| Above threshold | 308, of which 27 had no rule hit (reported in the run summary as `aboveThresholdWithoutRuleHit`) |
| Population stability (PSI) | 14 of 15 features below 0.1. **Vendor age is 0.113 (moderate drift)**, because the scored data is a different period from training, so vendors are older |
| Group flag rates by department | 2.2% (Finance) to 4.3% (Sales), overall 3.1%. A department is flagged when its rate is more than 2× the overall rate with at least 20 transactions; none was |

PSI above 0.1 counts as moderate drift and above 0.25 as significant, and the flags are stored in the run summary. The weekly monitoring check notifies Risk Managers when the latest completed run has any drift flag, so this run would have triggered a notification for vendor age.

## 5. Explainability

Each scored transaction stores its top three exact TreeSHAP contributions for the XGBoost component, signed and in log-odds, plus the baseline. The finding page shows them under "Top factors (SHAP, log-odds)" next to the XGBoost, Isolation Forest and rule components, and states the review threshold. SHAP explains only the XGBoost part of the blend, not the Isolation Forest or rule parts.

## 6. Known risks and limitations

| Risk | Impact | Mitigation in place | Still open |
|-|-|-|-|
| Synthetic training data | Real ledgers will have different distributions and fraud schemes | Rules create findings; ML is advisory; ML can be switched off | Retrain and re-validate on the client's labelled history before relying on the ranking |
| Labels are planted patterns | The model learns the generator, not fraud in general | Model-only scores never become findings by themselves | Feedback loop from confirmed and dismissed findings |
| Drift | Scores lose meaning when data shifts | PSI per feature, per run; weekly drift notification | Scheduled retraining and champion-challenger comparison |
| Unfair targeting of a department | Extra scrutiny on one team | Department is not an input; group flag rates checked per run | Rates are compared but not yet corrected for genuine risk differences |
| Over-reliance | Auditors may skip low-score items | Rules with mandatory review keep their score; every finding still needs a human decision | Periodic sampling of low-band items is a process control, not built in |
| Memory at scale | 100k runs peak at 3.1 GB RAM | Scoring failure does not fail the run | Chunked scoring (see [future features](USER_STORIES.md#future-features)) |
| Single seed, single training run | Metrics may vary | Chronological split avoids look-ahead | Repeat with several seeds and report intervals |

## 7. Sign-off

Approved for **demo and evaluation use on synthetic data only**. Before production use on real data, a Risk Manager must review retrained metrics on that organization's data and record the decision in the audit log.
