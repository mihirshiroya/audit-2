"""Turn an uploaded policy document into clauses.

Text is extracted page by page (TXT has one page, DOCX has no reliable page numbers), then split on numbered
clause headings such as "3.1" or "4.2.1". Documents without numbering fall back to overlapping chunks of
roughly 300–400 tokens so retrieval still has something to cite.
"""

import io
import re
import zipfile
from dataclasses import dataclass, field

MAX_PAGES = 300
MAX_CLAUSES = 2000
MAX_CLAUSE_CHARS = 8000
# A word is about 1.3 tokens for English policy prose, so 280 words lands inside the 300–400 token target.
CHUNK_WORDS = 280
CHUNK_OVERLAP_WORDS = 40

_CLAUSE_HEADING = re.compile(r"^\s*(?:clause\s+|section\s+)?(\d{1,3}(?:\.\d{1,3}){1,3})[.):]?\s+(\S.*)$", re.I)
_SECTION_HEADING = re.compile(r"^\s*(\d{1,3})[.)]\s+([A-Z][^.]{0,120})$")
_WHITESPACE = re.compile(r"\s+")


class ParseError(Exception):
    pass


@dataclass
class ParsedClause:
    clause_id: str
    text: str
    title: str = ""
    section: str = ""
    page: int | None = None


@dataclass
class ParsedDocument:
    pages: list[tuple[int | None, str]]
    clauses: list[ParsedClause] = field(default_factory=list)
    chunking: str = "clauses"

    @property
    def page_count(self) -> int | None:
        numbered = [page for page, _ in self.pages if page is not None]
        return max(numbered) if numbered else None


def normalize(text: str) -> str:
    """Collapse whitespace and straighten quotes so quotes can be compared to stored clause text."""
    text = (text or "").replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return _WHITESPACE.sub(" ", text).strip()


# Extraction. ---------------------------------------------------------------------------------------------------
def _extract_txt(raw: bytes) -> list[tuple[int | None, str]]:
    if b"\x00" in raw:
        raise ParseError("Binary content is not allowed in a text policy.")
    try:
        return [(1, raw.decode("utf-8-sig"))]
    except UnicodeDecodeError:
        raise ParseError("Text policies must be UTF-8 encoded.") from None


def _extract_pdf(raw: bytes) -> list[tuple[int | None, str]]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if not raw.startswith(b"%PDF-"):
        raise ParseError("File is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise ParseError("Encrypted PDFs are not supported.")
        if len(reader.pages) > MAX_PAGES:
            raise ParseError(f"PDFs may have at most {MAX_PAGES} pages.")
        return [(number, page.extract_text() or "") for number, page in enumerate(reader.pages, start=1)]
    except (PdfReadError, ValueError, KeyError) as error:
        raise ParseError(f"Could not read the PDF: {error}") from None


def _extract_docx(raw: bytes) -> list[tuple[int | None, str]]:
    import docx

    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise ParseError("File is not a Word document.")
    try:
        document = docx.Document(io.BytesIO(raw))
    except (KeyError, ValueError, zipfile.BadZipFile) as error:
        raise ParseError(f"Could not read the Word document: {error}") from None
    return [(None, "\n".join(paragraph.text for paragraph in document.paragraphs))]


EXTRACTORS = {"txt": _extract_txt, "pdf": _extract_pdf, "docx": _extract_docx}


# Splitting. ----------------------------------------------------------------------------------------------------
def _title_from(body: str) -> str:
    first = body.split(". ", 1)[0].strip().rstrip(".")
    return first if 0 < len(first) <= 80 and len(first.split()) <= 8 else ""


def split_clauses(pages: list[tuple[int | None, str]]) -> list[ParsedClause]:
    clauses: list[ParsedClause] = []
    section = ""
    current: ParsedClause | None = None
    lines: list[str] = []

    def close():
        if current is None:
            return
        current.text = normalize(" ".join(lines))[:MAX_CLAUSE_CHARS]
        current.title = _title_from(current.text)
        clauses.append(current)

    for page, text in pages:
        for line in text.splitlines():
            if not line.strip():
                continue
            heading = _CLAUSE_HEADING.match(line)
            if heading:
                close()
                current, lines = ParsedClause(clause_id=heading.group(1), text="", section=section, page=page), []
                lines.append(heading.group(2))
                continue
            section_heading = _SECTION_HEADING.match(line)
            if section_heading:
                close()
                current, lines = None, []
                section = normalize(section_heading.group(2))[:200]
                continue
            if current is not None:
                lines.append(line)
    close()

    seen: set[str] = set()
    unique = []
    for clause in clauses:
        if clause.clause_id in seen or not clause.text:
            continue
        seen.add(clause.clause_id)
        unique.append(clause)
    return unique


def chunk_tokens(pages: list[tuple[int | None, str]]) -> list[ParsedClause]:
    words: list[tuple[str, int | None]] = [(word, page) for page, text in pages for word in text.split()]
    chunks, start, step = [], 0, CHUNK_WORDS - CHUNK_OVERLAP_WORDS
    while start < len(words):
        window = words[start : start + CHUNK_WORDS]
        chunks.append(
            ParsedClause(
                clause_id=f"chunk-{len(chunks) + 1:03d}",
                text=normalize(" ".join(word for word, _ in window))[:MAX_CLAUSE_CHARS],
                page=window[0][1],
            )
        )
        if start + CHUNK_WORDS >= len(words):
            break
        start += step
    return chunks


def parse_document(raw: bytes, source_type: str) -> ParsedDocument:
    extractor = EXTRACTORS.get(source_type)
    if extractor is None:
        raise ParseError("Unsupported policy format.")
    pages = extractor(raw)
    if not any(text.strip() for _, text in pages):
        raise ParseError("No text could be extracted. Scanned PDFs need OCR first.")
    document = ParsedDocument(pages=pages)
    document.clauses = split_clauses(pages)
    # A document with one or two stray numbers is not a numbered policy, so chunk it instead.
    if len(document.clauses) < 3:
        document.clauses, document.chunking = chunk_tokens(pages), "tokens"
    if len(document.clauses) > MAX_CLAUSES:
        raise ParseError(f"Policies may have at most {MAX_CLAUSES} clauses.")
    return document
