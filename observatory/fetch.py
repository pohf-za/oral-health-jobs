"""Polite HTTP fetching with retries, robots.txt compliance, archiving and PDF text extraction."""
from __future__ import annotations

import hashlib
import io
import time
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlparse

import requests
import ssl
import tempfile

from .core import SETTINGS, path_for, today

_session = requests.Session()
_session.headers["User-Agent"] = SETTINGS["observatory"]["user_agent"]
_last_hit: dict[str, float] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser] = {}


class FetchBlocked(Exception):
    """Raised when robots.txt, a login wall or a bot challenge prevents access. Never bypassed."""


def _allowed(url: str) -> bool:
    if not SETTINGS["fetch"]["respect_robots_txt"]:
        return True
    host = urlparse(url)
    base = f"{host.scheme}://{host.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = _session.get(base + "/robots.txt", timeout=15)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        _robots[base] = rp
    return _robots[base].can_fetch(_session.headers["User-Agent"], url)


_aia_bundles: dict[str, str] = {}


def _aia_bundle(host: str) -> str | None:
    """Some SA government servers send an incomplete certificate chain (browsers repair this by
    fetching the missing intermediate from the certificate's AIA 'CA Issuers' URL). Do the same, then
    verify normally against certifi + that intermediate. Verification is never switched off."""
    if host in _aia_bundles:
        return _aia_bundles[host]
    try:
        import certifi
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding
        from cryptography.x509.oid import AuthorityInformationAccessOID, ExtensionOID
        leaf = x509.load_pem_x509_certificate(ssl.get_server_certificate((host, 443), timeout=20).encode())
        aia = leaf.extensions.get_extension_for_oid(ExtensionOID.AUTHORITY_INFORMATION_ACCESS).value
        urls = [d.access_location.value for d in aia if d.access_method == AuthorityInformationAccessOID.CA_ISSUERS]
        pems = []
        for u in urls[:2]:
            raw = requests.get(u, timeout=20).content
            try:
                c = x509.load_der_x509_certificate(raw)
            except ValueError:
                c = x509.load_pem_x509_certificate(raw)
            pems.append(c.public_bytes(Encoding.PEM).decode())
        if not pems:
            return None
        f = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
        f.write(open(certifi.where()).read() + "\n" + "\n".join(pems))
        f.close()
        _aia_bundles[host] = f.name
        return f.name
    except Exception:
        return None


def get(url: str, binary: bool = False):
    if not _allowed(url):
        raise FetchBlocked(f"robots.txt disallows {url}")
    host = urlparse(url).netloc
    wait = SETTINGS["fetch"]["delay_between_requests_seconds"] - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    err = None
    for attempt in range(SETTINGS["fetch"]["retries"]):
        try:
            try:
                r = _session.get(url, timeout=SETTINGS["fetch"]["timeout_seconds"])
            except requests.exceptions.SSLError:
                bundle = _aia_bundle(host)
                if not bundle:
                    raise
                r = _session.get(url, timeout=SETTINGS["fetch"]["timeout_seconds"], verify=bundle)
            _last_hit[host] = time.time()
            if r.status_code in (401, 403) or "checking your browser" in r.text[:3000].lower():
                raise FetchBlocked(f"HTTP {r.status_code} / access challenge at {url}")
            r.raise_for_status()
            return r.content if binary else r.text
        except FetchBlocked:
            raise
        except requests.RequestException as e:  # transient: retry with backoff
            err = e
            time.sleep(3 * (attempt + 1))
    raise err


def post_form(url: str, data: dict) -> str:
    """POST an ASP.NET postback (e.g. GridView paging). Same politeness delay and robots rules as get()."""
    if not _allowed(url):
        raise FetchBlocked(f"robots.txt disallows {url}")
    host = urlparse(url).netloc
    wait = SETTINGS["fetch"]["delay_between_requests_seconds"] - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    r = _session.post(url, data=data, timeout=SETTINGS["fetch"]["timeout_seconds"])
    _last_hit[host] = time.time()
    r.raise_for_status()
    return r.text


def archive(content: bytes, source_id: str, name: str, scope: str = "Provincial") -> Path:
    """Keep an audit copy of every original circular (POHF digital office folder 03)."""
    d = path_for("archive_dir") / scope / str(today().year) / source_id
    d.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(content).hexdigest()[:10]
    p = d / f"{today().isoformat()}_{digest}_{name}"
    if not p.exists():
        p.write_bytes(content)
    return p


def pdf_text(content: bytes) -> tuple[str, str]:
    """Return (text, method). Uses the PDF text layer; falls back to OCR for scanned circulars."""
    import pdfplumber
    text = ""
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    except Exception:
        text = ""
    if len(text.strip()) > 200:
        return text, "pdf_text"
    try:  # OCR fallback (requires tesseract installed on the runner)
        import pypdfium2 as pdfium
        import pytesseract
        doc = pdfium.PdfDocument(content)
        pages = [pytesseract.image_to_string(doc[i].render(scale=2).to_pil()) for i in range(len(doc))]
        return "\n".join(pages), "ocr"
    except Exception:
        return text, "pdf_text_empty"
