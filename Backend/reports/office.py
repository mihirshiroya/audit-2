from io import BytesIO

from docx import Document
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font

from detection.models import Finding


def render_docx(context: dict) -> bytes:
    document = Document()
    engagement = context["engagement"]
    document.add_heading(context["title"], 0)
    document.add_paragraph(
        f"{context['organization'].name} · Version {context['version']} · Prepared by {context['prepared_by']}"
    )
    document.add_heading("Executive summary", 1)
    document.add_paragraph(
        f"{context['audited_count']:,} transactions totalling {context['audited_amount']} were in scope. "
        f"The audit raised {context['findings_total']} findings, with {context['approved_exception_count']} approved "
        f"exceptions or escalations and {context['pending_count']} awaiting a decision."
    )
    document.add_paragraph(
        f"Potential exposure: {context['potential_exposure']}. "
        f"Approved exposure: {context['approved_exposure']}. Confirmed loss was not independently measured."
    )
    document.add_heading("Scope and methodology", 1)
    document.add_paragraph(
        f"{engagement.name} covered {engagement.process} from {engagement.period_start} to {engagement.period_end}. "
        f"Run {context['run'].number} used {context['dataset_version']}."
    )
    if engagement.objectives:
        document.add_paragraph(engagement.objectives)
    document.add_paragraph(
        "Deterministic rules identified exceptions. A human reviewer approved the outcomes and evidence."
    )
    for item in context["executions"]:
        document.add_paragraph(
            f"{item.rule.code} v{item.rule.version} · {item.rule.name} · "
            f"{item.get_status_display()} ({item.hits} hits)",
            style="List Bullet",
        )
    card = context.get("model_card")
    if card:
        document.add_heading(f"Model risk card ({card['version']})", 2)
        weights = card["weights"]
        document.add_paragraph(
            "Findings come only from the rules. An ML risk score orders them for review, blending XGBoost "
            f"({weights.get('xgb')}), Isolation Forest ({weights.get('isolation')}) and the rule score "
            f"({weights.get('rule')}), and never lowers a finding below its rule score."
        )
        for name, key in (("Rules only", "rules"), ("XGBoost only", "xgboost"), ("Blended", "blended")):
            result = card[key]
            document.add_paragraph(
                f"{name}: average precision {result['averagePrecision']}, precision {result['precision']}, "
                f"recall {result['recall']}, {result['confusion']['fp']} false positives on the test split",
                style="List Bullet",
            )
        drift = "; ".join(f"{item['label']} (PSI {item['psi']})" for item in card["drift"]) or "none above PSI 0.1"
        document.add_paragraph(
            f"Trained {card['trained_on']} on {card['rows']} synthetic rows, split {card['split_method']}. "
            f"Drift in this run: {drift}."
        )
        for item in card["limitations"]:
            document.add_paragraph(item, style="List Bullet")
    document.add_heading("Reviewed findings", 1)
    if not context["reviewed"] and not context["false_positives"]:
        document.add_paragraph("No reviewed findings with an approval snapshot.")
    for section in context["reviewed"] + context["false_positives"]:
        finding = section["finding"]
        document.add_heading(f"{finding.rule_code} · {finding.title}", 2)
        document.add_paragraph(
            f"{section['outcome']} · {section['severity']} severity · Exposure {section['exposure']}. "
            f"{section['approved'].comment}"
        )
        citation = section["citation"]
        if citation:
            document.add_paragraph(
                f"{citation.get('policyTitle', '')} {citation.get('versionLabel', '')} · Clause "
                f"{citation.get('clauseCode', '')}. {citation.get('quote') or ''}"
            )
        for row in section["evidence"]:
            document.add_paragraph(
                f"{row.get('entityCode', '')} · {row.get('label', '')} · {row['amount']}", style="List Bullet"
            )
        if section["evidence_more"]:
            document.add_paragraph(
                f"{section['evidence_more']} additional evidence records are available in Audit Copilot."
            )
    document.add_heading("Limitations", 1)
    document.add_paragraph(
        "Coverage depends on the uploaded ledger and enabled rules. Evidence shows the approvals recorded when "
        "the report was generated. Draft findings remain subject to review."
    )
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _append_text_safe(sheet, values, *, headings=False):
    row = []
    for value in values:
        cell = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            cell.data_type = "s"
        if headings:
            cell.font = Font(bold=True)
        row.append(cell)
    sheet.append(row)


def render_xlsx(context: dict) -> bytes:
    book = Workbook(write_only=True)
    register = book.create_sheet("Finding register")
    register.freeze_panes = "D2"
    for column, width in {"A": 39, "B": 13, "C": 58, "D": 25, "I": 18, "J": 56, "K": 45}.items():
        register.column_dimensions[column].width = width
    _append_text_safe(
        register,
        [
            "Finding ID",
            "Rule",
            "Title",
            "Status",
            "Severity",
            "Risk score",
            "Amount",
            "Exposure",
            "Currency",
            "Policy citation",
            "Review comment",
            "Occurred on",
        ],
        headings=True,
    )
    approved = {section["finding"].pk: section for section in context["reviewed"] + context["false_positives"]}
    evidence = book.create_sheet("Reviewed evidence")
    evidence.freeze_panes = "B2"
    _append_text_safe(evidence, ["Finding ID", "Evidence ID", "Role", "Description", "Amount"], headings=True)
    findings = (
        Finding.objects.filter(engagement=context["engagement"], dataset_version=context["dataset_version"])
        .select_related("primary_transaction")
        .order_by("-risk_score", "pk")
    )
    for finding in findings.iterator():
        review = approved.get(finding.pk)
        citation = (review["citation"] or {}) if review else {}
        _append_text_safe(
            register,
            [
                str(finding.pk),
                finding.rule_code,
                finding.title,
                finding.get_status_display(),
                finding.get_severity_display(),
                finding.risk_score,
                finding.amount,
                finding.exposure,
                finding.primary_transaction.currency
                if finding.primary_transaction_id
                else context["organization"].base_currency,
                " · ".join(
                    filter(
                        None, (citation.get("policyTitle"), citation.get("versionLabel"), citation.get("clauseCode"))
                    )
                ),
                review["approved"].comment if review else "",
                finding.occurred_on,
            ],
        )
        if review:
            for row in review["approved"].evidence_snapshot.get("evidence", []):
                _append_text_safe(
                    evidence,
                    [str(finding.pk), row.get("entityCode"), row.get("role"), row.get("label"), row.get("amount")],
                )
    output = BytesIO()
    book.save(output)
    return output.getvalue()
