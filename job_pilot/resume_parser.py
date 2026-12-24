"""Multi-format resume text extraction and 256-token-safe semantic micro-chunker."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ResumeChunk:
    """A <=165-token semantic slice of a resume tailored for Needle 2's 256-token window."""

    index: int
    section: str  # header | summary | skills | experience | education | projects | general
    text: str


_SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("summary", re.compile(r"^(?:professional\s+)?(?:summary|profile|objective|about\s+me)\b[:\s]*$", re.I)),
    ("skills", re.compile(r"^(?:technical\s+|core\s+|key\s+)?(?:skills|technologies|tech\s+stack|competencies)\b[:\s]*$", re.I)),
    ("experience", re.compile(r"^(?:work\s+|professional\s+|relevant\s+)?(?:experience|employment|work\s+history|career)\b[:\s]*$", re.I)),
    ("projects", re.compile(r"^(?:key\s+|personal\s+|academic\s+|selected\s+)?projects\b[:\s]*$", re.I)),
    ("education", re.compile(r"^(?:education|academic\s+background|qualifications|certifications)\b[:\s]*$", re.I)),
]

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3,4}\)?[\s.-]?)?(?:\d{5}[\s.-]\d{5}|\d{10}|\d{3,4}[\s.-]?\d{4})"
)
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]+/?", re.I)
_PORTFOLIO_RE = re.compile(
    r"(?<![A-Za-z0-9_@.-])(?:https?://)?(?:www\.)?(?:github\.com/[A-Za-z0-9_.-]+|gitlab\.com/[A-Za-z0-9_.-]+|[A-Za-z0-9-]+\.(?:dev|io|me|tech|app)(?:/[^\s)]*)?)",
    re.I,
)


def extract_resume_text(file_path: str | Path) -> str:
    """Extract normalized plain text from PDF, DOCX, TXT, or Markdown resumes."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Resume file not found: {path}")

    suffix = path.suffix.lower()
    raw_text = ""

    if suffix == ".pdf":
        raw_text = _read_pdf(path)
    elif suffix == ".docx":
        raw_text = _read_docx(path)
    elif suffix == ".doc":
        raise ValueError(
            "Legacy .doc files aren't supported. Please re-save the resume as .docx or PDF and upload again."
        )
    elif suffix in (".txt", ".md", ".rtf"):
        raw_text = path.read_text(encoding="utf-8", errors="replace")
    else:
        raise ValueError(f"Unsupported resume format '{suffix}'. Please upload PDF, DOCX, or TXT.")

    cleaned = _normalize_text(raw_text)
    if len(cleaned.strip()) < 30 and suffix == ".pdf":
        ocr_text = _ocr_pdf_if_available(path)
        if ocr_text:
            cleaned = _normalize_text(ocr_text)
    if len(cleaned.strip()) < 30:
        raise ValueError(
            "Could not extract readable text from the uploaded resume (is it a scanned image PDF?). "
            "Export your resume as a text-based PDF or .docx, or install Tesseract OCR."
        )
    return cleaned


def _ocr_pdf_if_available(path: Path) -> str:
    """Best-effort local OCR for scanned image PDFs when pytesseract + Pillow are installed."""
    try:
        import io

        import pymupdf
        import pytesseract
        from PIL import Image

        pages_text: list[str] = []
        with pymupdf.open(str(path)) as doc:
            for page in doc[:5]:  # cap at 5 pages for snappy local UX
                pix = page.get_pixmap(dpi=200)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                txt = pytesseract.image_to_string(img)
                if txt and txt.strip():
                    pages_text.append(txt.strip())
        return "\n".join(pages_text)
    except Exception:
        return ""


def _read_pdf(path: Path) -> str:
    # Try PyMuPDF (pymupdf) first for fastest, cleanest layout text
    try:
        import pymupdf

        parts: list[str] = []
        with pymupdf.open(str(path)) as doc:
            for page in doc:
                parts.append(page.get_text("text"))
        joined = "\n".join(parts).strip()
        if len(joined) >= 40:
            return joined
    except Exception:
        pass

    # Fallback: pure-Python pypdf
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _read_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    lines: list[str] = []
    for para in doc.paragraphs:
        if para.text.strip():
            lines.append(para.text.strip())
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                lines.append(" | ".join(dict.fromkeys(cells)))
    return "\n".join(lines)


def _normalize_text(text: str) -> str:
    replacements = {
        "\ufb01": "fi",
        "\ufb02": "fl",
        "\u2013": "-",
        "\u2014": "-",
        "\u2022": "•",
        "\u00a0": " ",
        "\r\n": "\n",
        "\r": "\n",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    # Collapse runs of >2 blank lines
    compact: list[str] = []
    blank_count = 0
    for ln in lines:
        if not ln:
            blank_count += 1
            if blank_count <= 1:
                compact.append("")
        else:
            blank_count = 0
            compact.append(ln)
    return "\n".join(compact).strip()


def chunk_resume_for_needle2(
    text: str,
    max_chars: int = 540,
    overlap_chars: int = 90,
) -> list[ResumeChunk]:
    """Split resume text into <=max_chars overlapping semantic chunks (80-100 char overlap) for Needle 2."""
    lines = [ln for ln in text.split("\n") if ln.strip()]
    if not lines:
        return []

    overlap = max(0, min(overlap_chars, max_chars // 3))

    # Group lines by detected sections; top lines before any header belong to 'header'
    sections: list[tuple[str, list[str]]] = []
    current_section = "header"
    current_lines: list[str] = []

    for idx, line in enumerate(lines):
        matched_section: str | None = None
        if len(line) <= 45:
            stripped = line.strip(" :-•|#*")
            for sec_name, pattern in _SECTION_PATTERNS:
                if pattern.match(stripped):
                    matched_section = sec_name
                    break

        # Auto-transition out of 'header' after first 8 lines if no explicit header matched yet
        if current_section == "header" and idx >= 8 and matched_section is None:
            sections.append((current_section, current_lines))
            current_section = "general"
            current_lines = [line]
            continue

        if matched_section:
            if current_lines:
                sections.append((current_section, current_lines))
            current_section = matched_section
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        sections.append((current_section, current_lines))

    def _tail_overlap(chunk_text: str) -> str:
        if overlap <= 0 or len(chunk_text) <= overlap:
            return chunk_text if overlap > 0 else ""
        tail = chunk_text[-overlap:]
        # Align to word boundary so we never cut a word in half
        if " " in tail:
            tail = tail.split(" ", 1)[1]
        return tail.strip()

    chunks: list[ResumeChunk] = []
    chunk_idx = 0
    for sec_name, sec_lines in sections:
        sec_text = "\n".join(sec_lines).strip()
        if not sec_text:
            continue
        if len(sec_text) <= max_chars:
            chunks.append(ResumeChunk(index=chunk_idx, section=sec_name, text=sec_text))
            chunk_idx += 1
            continue

        buffer = ""
        for ln in sec_lines:
            if len(ln) > max_chars:
                if buffer:
                    chunks.append(ResumeChunk(index=chunk_idx, section=sec_name, text=buffer.strip()))
                    chunk_idx += 1
                    buffer = ""
                step = max(120, max_chars - overlap)
                for start in range(0, len(ln), step):
                    end = start + max_chars
                    slice_text = ln[start:end].strip()
                    if end < len(ln) and slice_text:
                        # Avoid ending a chunk mid-word: back up to the last whitespace boundary
                        trimmed = slice_text.rsplit(" ", 1)[0].rstrip()
                        if len(trimmed) >= 40:
                            slice_text = trimmed
                    if slice_text:
                        chunks.append(ResumeChunk(index=chunk_idx, section=sec_name, text=slice_text))
                        chunk_idx += 1
                    if start + max_chars >= len(ln):
                        break
                continue

            candidate = f"{buffer}\n{ln}".strip() if buffer else ln
            if len(candidate) <= max_chars:
                buffer = candidate
            else:
                emitted = buffer.strip()
                chunks.append(ResumeChunk(index=chunk_idx, section=sec_name, text=emitted))
                chunk_idx += 1
                prefix = _tail_overlap(emitted)
                combined_next = f"{prefix}\n{ln}".strip() if prefix else ln
                buffer = combined_next[:max_chars] if len(combined_next) > max_chars else combined_next
        if buffer.strip():
            chunks.append(ResumeChunk(index=chunk_idx, section=sec_name, text=buffer.strip()))
            chunk_idx += 1

    # Cap at 16 chunks max so even multi-page CVs parse quickly locally
    return chunks[:16]


def extract_deterministic_anchors(text: str) -> dict[str, str]:
    """Fast regex extraction for structured literals (email, phone, URLs) to ground-check spans."""
    header_window = text[:1500]
    email_match = _EMAIL_RE.search(header_window) or _EMAIL_RE.search(text)
    phone_match = _PHONE_RE.search(header_window)
    linkedin_match = _LINKEDIN_RE.search(text)
    portfolio_match = None
    for m in _PORTFOLIO_RE.finditer(text):
        val = m.group(0)
        if "linkedin.com" not in val.lower():
            portfolio_match = val
            break

    def _ensure_url(raw: str | None) -> str:
        if not raw:
            return ""
        raw = raw.strip().rstrip(".,;)")
        return raw if raw.startswith("http") else f"https://{raw}"

    return {
        "email": email_match.group(0) if email_match else "",
        "phone": phone_match.group(0).strip() if phone_match else "",
        "linkedin_url": _ensure_url(linkedin_match.group(0)) if linkedin_match else "",
        "portfolio_url": _ensure_url(portfolio_match),
    }
