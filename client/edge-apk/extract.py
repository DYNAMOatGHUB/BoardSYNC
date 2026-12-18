"""
Turns a reference resource (book, paper, syllabus, slides...) into plain text the AI can compare a
lecture against.

Handled here, with no AI and no GPU:
    text, markdown, csv, json, html, rtf          read directly
    docx, pptx, xlsx                              unzipped and read (standard library only)
    pdf                                           pypdf, else the `pdftotext` command, else pdfminer

Handled by server/orchestrator/run_reference.py (needs the AI models, so it runs in the background):
    images, audio, video, and scanned PDFs with no text layer
"""

import os
import re
import html
import json
import shutil
import zipfile
import subprocess
import xml.etree.ElementTree as ET

MAX_CHARS = 3_000_000          # a very large book is cut here (about 1,500 pages)

TEXT_EXTS = {".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm", ".rtf", ".tex", ".rst"}
OFFICE_EXTS = {".docx", ".pptx", ".xlsx"}
PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}

ACCEPTED_EXTS = TEXT_EXTS | OFFICE_EXTS | PDF_EXTS | IMAGE_EXTS | AUDIO_EXTS | VIDEO_EXTS


class NeedsModels(Exception):
    """This file needs the AI models (OCR / speech) to be read; run_reference.py does it."""


def kind_of(filename: str) -> str:
    """A short word for the kind of resource: 'document', 'slides', 'sheet', 'image', 'audio', 'video'."""
    e = os.path.splitext(filename)[1].lower()
    if e == ".pptx":
        return "slides"
    if e in (".xlsx", ".csv"):
        return "sheet"
    if e in IMAGE_EXTS:
        return "image"
    if e in AUDIO_EXTS:
        return "audio"
    if e in VIDEO_EXTS:
        return "video"
    return "document"


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_CHARS]


def _read_text_file(path: str) -> str:
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", "replace")


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", s)
    return html.unescape(re.sub(r"<[^>]+>", " ", s))


def _strip_rtf(s: str) -> str:
    s = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m.group(1)).decode("cp1252", "replace"), s)
    s = re.sub(r"\\par[d]?", "\n", s)
    s = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", s)
    return re.sub(r"[{}]", "", s)


def _xml_text(data: bytes, para_tags: tuple, text_tag: str) -> str:
    """Joins the text runs of an Office XML part, one line per paragraph."""
    out, line = [], []
    for _, el in ET.iterparse(__import__("io").BytesIO(data), events=("end",)):
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == text_tag and el.text:
            line.append(el.text)
        elif tag in para_tags:
            out.append("".join(line))
            line = []
        el.clear()
    if line:
        out.append("".join(line))
    return "\n".join(x for x in out if x.strip())


def _docx(path: str) -> str:
    with zipfile.ZipFile(path) as z:
        return _xml_text(z.read("word/document.xml"), ("p",), "t")


def _pptx(path: str) -> str:
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.findall(r"\d+", n)[-1]))
        parts = []
        for i, n in enumerate(slides, 1):
            body = _xml_text(z.read(n), ("p",), "t")
            if body:
                parts.append(f"[Slide {i}]\n{body}")
        for n in sorted(x for x in z.namelist() if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", x)):
            body = _xml_text(z.read(n), ("p",), "t")
            if body:
                parts.append(f"[Notes]\n{body}")
        return "\n\n".join(parts)


def _xlsx(path: str) -> str:
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = _xml_text(z.read("xl/sharedStrings.xml"), ("si",), "t").split("\n")
        parts = []
        for n in sorted(x for x in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", x)):
            rows, row = [], []
            for _, el in ET.iterparse(__import__("io").BytesIO(z.read(n)), events=("end",)):
                tag = el.tag.rsplit("}", 1)[-1]
                if tag == "c":
                    v = next((c.text for c in el if c.tag.rsplit("}", 1)[-1] == "v"), None)
                    if v is not None:
                        if el.get("t") == "s":
                            try:
                                v = shared[int(v)]
                            except (ValueError, IndexError):
                                pass
                        row.append(v)
                elif tag == "row":
                    rows.append(" | ".join(row))
                    row = []
                el.clear()
            parts.append("\n".join(r for r in rows if r.strip()))
        return "\n\n".join(parts)


def _pdf(path: str) -> str:
    try:
        from pypdf import PdfReader
        r = PdfReader(path)
        return "\n\n".join((p.extract_text() or "") for p in r.pages)
    except ImportError:
        pass
    except Exception:
        pass
    if shutil.which("pdftotext"):
        try:
            return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, timeout=600).stdout.decode(
                "utf-8", "replace")
        except Exception:
            pass
    try:
        from pdfminer.high_level import extract_text
        return extract_text(path)
    except Exception:
        return ""


def extract_text(path: str) -> str:
    """Plain text of a file. Raises NeedsModels for pictures, sound, video and scanned PDFs."""
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_EXTS or ext in AUDIO_EXTS or ext in VIDEO_EXTS:
        raise NeedsModels(ext)
    if ext in PDF_EXTS:
        text = clean(_pdf(path))
        if len(re.sub(r"\s", "", text)) < 40:
            raise NeedsModels("scanned pdf")
        return text
    if ext == ".docx":
        return clean(_docx(path))
    if ext == ".pptx":
        return clean(_pptx(path))
    if ext == ".xlsx":
        return clean(_xlsx(path))
    raw = _read_text_file(path)
    if ext in (".html", ".htm"):
        raw = _strip_html(raw)
    elif ext == ".rtf":
        raw = _strip_rtf(raw)
    elif ext == ".json":
        try:
            raw = json.dumps(json.loads(raw), indent=1, ensure_ascii=False)
        except ValueError:
            pass
    return clean(raw)
