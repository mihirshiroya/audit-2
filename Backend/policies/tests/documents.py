"""Build small TXT, DOCX and PDF policies in memory for tests."""

import io

import docx

POLICY_LINES = [
    "Test Procurement Policy",
    "3. Purchasing",
    "3.1 Purchase orders. Every purchase above INR 50,000 must be covered by an approved purchase order.",
    "3.4 Approval limits. Approvers may approve only up to their limit in the approval matrix.",
    "6. Payments",
    "6.2 Duplicate payments. Each invoice may be paid only once.",
    "Accounts payable must check the invoice number before paying.",
]


def txt_policy(lines=POLICY_LINES) -> bytes:
    return "\n".join(lines).encode()


def docx_policy(lines=POLICY_LINES) -> bytes:
    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_policy(pages=(POLICY_LINES[:4], POLICY_LINES[4:])) -> bytes:
    """A minimal valid PDF with one text line per row, so pypdf extracts real lines and page numbers."""
    objects: list[bytes] = []
    page_ids = [3 + index * 2 for index in range(len(pages))]
    font_id = 3 + len(pages) * 2
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for index, lines in enumerate(pages):
        stream = "BT /F1 10 Tf 14 TL 40 800 Td " + " ".join(f"({_escape(line)}) Tj T*" for line in lines) + " ET"
        content_id = page_ids[index] + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()
