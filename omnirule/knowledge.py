"""Private document extraction, simple local search, and optional local-model Q&A."""
import html
from html.parser import HTMLParser
import ipaddress
import json
from pathlib import Path
import re
import socket
import urllib.parse
import urllib.request

SUPPORTED_TEXT = {".txt", ".md", ".csv", ".json", ".xml", ".html"}


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def _html_text(value: str) -> str:
    parser = _VisibleText()
    parser.feed(value)
    return html.unescape(" ".join(parser.parts))


def extract_local(path: str | Path, video_model_path: str | None = None) -> str:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Source must be a regular local file, not a symlink")
    if path.stat().st_size > 20_000_000:
        raise ValueError("Knowledge source is over 20 MB")
    ext = path.suffix.lower()
    if ext in SUPPORTED_TEXT:
        value = path.read_text(encoding="utf-8-sig")
        return _html_text(value) if ext == ".html" else value
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("PDF needs: pip install pypdf") from exc
        return "\n".join(f"[Page {i}] {page.extract_text() or ''}" for i, page in enumerate(PdfReader(str(path)).pages, 1))
    if ext == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise RuntimeError("Word needs: pip install python-docx") from exc
        return "\n".join(p.text for p in Document(path).paragraphs)
    if ext == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise RuntimeError("Excel needs: pip install openpyxl") from exc
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            return "\n".join(f"[{sheet.title}] " + " | ".join(str(v or "") for v in row)
                             for sheet in book for row in sheet.iter_rows(values_only=True))
        finally:
            book.close()
    if ext in {".png", ".jpg", ".jpeg"}:
        try:
            import pytesseract
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("Image OCR needs: pip install pillow pytesseract; also install Tesseract OCR") from exc
        return pytesseract.image_to_string(Image.open(path))
    if ext in {".mp4", ".mov", ".mp3", ".wav"}:
        if not video_model_path or not Path(video_model_path).is_dir():
            raise RuntimeError("Audio/video needs a pre-downloaded local Whisper model directory: --video-model-path PATH")
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("Audio/video needs: pip install faster-whisper, plus FFmpeg") from exc
        model = WhisperModel(video_model_path, device="cpu", compute_type="int8", local_files_only=True)
        segments, _ = model.transcribe(str(path), beam_size=3)
        return "\n".join(f"[{s.start:.1f}s] {s.text.strip()}" for s in segments)
    raise ValueError(f"Unsupported knowledge file: {ext}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Redirects are not allowed for URL ingestion")


def check_public_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.port not in {None, 443}:
        raise ValueError("Only public HTTPS URLs on port 443 are accepted")
    host = parts.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("Private/internal hosts cannot be ingested")
    # Defense in depth, not a complete SSRF barrier (DNS can change later).
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise ValueError("Domain could not be resolved")
    for item in addresses:
        if not ipaddress.ip_address(item[4][0]).is_global:
            raise ValueError("Private or reserved IP addresses cannot be ingested")
    return url


def extract_public_url(url: str) -> str:
    check_public_url(url)
    opener = urllib.request.build_opener(_NoRedirect())
    req = urllib.request.Request(url, headers={"User-Agent": "OmniRuleDemo/0.1"})
    with opener.open(req, timeout=8) as response:
        content_type = response.headers.get_content_type()
        if content_type not in {"text/html", "text/plain"}:
            raise ValueError("Only HTML and plain-text pages are supported")
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("Webpage exceeds the 1 MB limit")
        content = raw.decode("utf-8", errors="replace")
        return _html_text(content) if content_type == "text/html" else content


def add_source(store: Path | str, source: str, content: str) -> int:
    text = re.sub(r"\s+", " ", content).strip()
    if not text:
        raise ValueError("Nothing readable was extracted from this source")
    if len(text) > 200_000:
        text = text[:200_000]
    path = Path(store)
    path.parent.mkdir(parents=True, exist_ok=True)
    chunks = [text[i:i + 950] for i in range(0, len(text), 850)]
    with path.open("a", encoding="utf-8") as output:
        for i, chunk in enumerate(chunks, 1):
            output.write(json.dumps({"source": source, "part": i, "text": chunk}) + "\n")
    return len(chunks)


def retrieve(store: str | Path, question: str, limit: int = 3) -> list[dict]:
    path = Path(store)
    if not path.exists():
        return []
    terms = set(re.findall(r"[a-z0-9]+", question.lower())) - {"how", "what", "the", "and", "does", "can", "when", "is", "are", "my", "for", "of", "to", "a", "in"}
    if not terms:
        return []
    ranked = []
    for line in path.read_text(encoding="utf-8").splitlines():
        obj = json.loads(line)
        text_terms = re.findall(r"[a-z0-9]+", obj["text"].lower())
        score = sum(text_terms.count(term) for term in terms)
        if score:
            ranked.append((score, obj))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in ranked[:limit]]


def summarize(text: str, count: int = 4) -> str:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)) if s.strip()]
    return "\n".join(f"- {part[:350]}" for part in sentences[:count]) or "No readable text found."


def answer(question: str, matches: list[dict], model: str | None = None) -> str:
    if not matches:
        return "I could not find supporting text in the knowledge files. Add a relevant source first."
    evidence = "\n".join(f"[{i}] {m['source']} (part {m['part']}): {m['text']}" for i, m in enumerate(matches, 1))
    if not model:
        return "Found these passages (local search, not a generated answer):\n" + evidence
    # This connection is deliberately limited to a LOCAL Ollama server.
    import http.client
    payload = json.dumps({
        "model": model, "stream": False,
        "prompt": "Answer ONLY using the evidence. If there is not enough evidence, say so. Cite source and part.\n"
                  + f"Question: {question}\nEvidence:\n{evidence}\nAnswer:"
    })
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        conn.request("POST", "/api/generate", body=payload, headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read(1_000_000)
        if response.status != 200:
            raise RuntimeError(f"Local Ollama returned HTTP {response.status}")
        result = json.loads(raw)
        return result.get("response", "No answer returned.") + "\n\nSources checked:\n" + evidence
    finally:
        conn.close()
