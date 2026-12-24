"""Send one Workday request with the system curl instead of python requests.

Why: in the Dec 24 2026 fetch lab on the Oracle server (scripts/workday_fetch_lab.py),
the same board searches and job pages were refused less often when sent with
curl (its own TLS handshake and HTTP/2) than with python requests. Workday sits
behind Cloudflare, which scores clients partly by how their connection looks.

Turned on by WORKDAY_TRANSPORT=curl (the Workday lane sets it for its visits).
Only direct Workday requests use it; proxied ones keep python requests.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import requests
from requests.structures import CaseInsensitiveDict
from requests.utils import get_encoding_from_headers

# Headers curl sets itself, or that would stop it from decoding the body.
_SKIP = {"host", "content-length", "accept-encoding", "connection", "transfer-encoding"}


def transport():
    return os.getenv("WORKDAY_TRANSPORT", "requests").strip().lower()


def curl_available():
    return shutil.which(os.getenv("WORKDAY_CURL_BINARY", "curl")) is not None


def _timeout_seconds(timeout):
    if isinstance(timeout, (tuple, list)):
        connect, read = (float(t) if t is not None else 30.0 for t in timeout)
        return connect, connect + read
    total = float(timeout) if timeout is not None else 30.0
    return min(total, 10.0), total


def _last_header_block(text):
    """Status line and headers of the final response (curl -L writes one block per hop)."""
    blocks = [b for b in text.replace("\r\n", "\n").split("\n\n") if b.strip().startswith("HTTP/")]
    if not blocks:
        return "", CaseInsensitiveDict()
    lines = blocks[-1].strip().split("\n")
    headers = CaseInsensitiveDict()
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            k, v = k.strip(), v.strip()
            headers[k] = f"{headers[k]}, {v}" if k in headers else v
    return lines[0], headers


def curl_send(request, timeout=None, runner=subprocess.run):
    """Send a prepared requests.PreparedRequest with curl; returns a requests.Response."""
    connect, total = _timeout_seconds(timeout)
    work = tempfile.mkdtemp(prefix="wdcurl-")
    try:
        head_path, body_path = os.path.join(work, "h"), os.path.join(work, "b")
        cmd = [os.getenv("WORKDAY_CURL_BINARY", "curl"), "-sS", "--compressed", "-L", "--max-redirs", "5",
               "--connect-timeout", str(connect), "--max-time", str(total),
               "-D", head_path, "-o", body_path, "-w", "%{http_code}",
               "-X", request.method, request.url]
        if request.url.startswith("https://"):
            cmd.insert(1, "--http2")
        for k, v in request.headers.items():
            if k.lower() not in _SKIP:
                cmd += ["-H", f"{k}: {v}"]
        body = request.body
        if isinstance(body, str):
            body = body.encode("utf-8")
        if body:
            cmd += ["--data-binary", "@-"]
        try:
            done = runner(cmd, input=body or b"", capture_output=True, timeout=total + 15)
        except subprocess.TimeoutExpired as exc:
            raise requests.exceptions.ReadTimeout(f"curl timed out: {request.url}", request=request) from exc
        err = (done.stderr or b"").decode("utf-8", "ignore").strip()[:300]
        if done.returncode == 28:
            raise requests.exceptions.ReadTimeout(f"curl timed out: {err}", request=request)
        if done.returncode in (35, 51, 58, 59, 60, 77, 83, 90, 91):
            raise requests.exceptions.SSLError(f"curl TLS error {done.returncode}: {err}", request=request)
        code_text = (done.stdout or b"").decode("ascii", "ignore").strip()[-3:]
        if done.returncode != 0 or not code_text.isdigit() or code_text == "000":
            raise requests.exceptions.ConnectionError(
                f"curl failed ({done.returncode}): {err}", request=request)
        status_line, headers = _last_header_block(Path(head_path).read_text("latin-1", "ignore")
                                                  if os.path.exists(head_path) else "")
        response = requests.Response()
        response.status_code = int(code_text)
        response.reason = status_line.split(" ", 2)[2] if status_line.count(" ") >= 2 else ""
        response.headers = headers
        # curl already decoded gzip/br; don't let requests think it is still encoded
        response.headers.pop("Content-Encoding", None)
        response._content = Path(body_path).read_bytes() if os.path.exists(body_path) else b""
        response.encoding = get_encoding_from_headers(headers)
        response.url = request.url
        response.request = request
        return response
    finally:
        shutil.rmtree(work, ignore_errors=True)
