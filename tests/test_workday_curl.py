"""WORKDAY_TRANSPORT=curl: Workday requests go through the system curl."""
import gzip
import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

import app.scrapers as scrapers
from app.scrapers import workday_curl

needs_curl = pytest.mark.skipif(shutil.which("curl") is None, reason="curl not installed")


class Handler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def _send(self, code, body, headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        Handler.seen.append(("GET", self.path, dict(self.headers), b""))
        if self.path == "/moved":
            return self._send(302, b"", [("Location", "/en-US/Site/job/x_R1")])
        if self.path == "/gz":
            return self._send(200, gzip.compress(b'{"ok": true}'),
                              [("Content-Type", "application/json"), ("Content-Encoding", "gzip")])
        if self.path == "/slow":
            import time
            time.sleep(3)
        if self.path == "/busy":
            return self._send(429, b"Too Many Requests", [("Retry-After", "120"), ("Server", "cloudflare")])
        return self._send(200, "<html>caf\u00e9</html>".encode(), [("Content-Type", "text/html; charset=utf-8")])

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        Handler.seen.append(("POST", self.path, dict(self.headers), body))
        return self._send(200, json.dumps({"jobPostings": [{"title": "DS"}]}).encode(),
                          [("Content-Type", "application/json")])


@pytest.fixture
def server():
    Handler.seen = []
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def prepared(method, url, **kw):
    return requests.Request(method, url, **kw).prepare()


@needs_curl
def test_post_json_with_headers(server):
    req = prepared("POST", server + "/wday/cxs/t/S/jobs", json={"searchText": "Data Scientist"},
                   headers={"User-Agent": "UA-test", "Origin": "https://t.wd5.myworkdayjobs.com"})
    r = workday_curl.curl_send(req, timeout=(5, 20))
    assert r.status_code == 200 and r.json()["jobPostings"][0]["title"] == "DS"
    method, path, headers, body = Handler.seen[-1]
    assert method == "POST" and json.loads(body) == {"searchText": "Data Scientist"}
    assert headers["User-Agent"] == "UA-test" and headers["Origin"].endswith("myworkdayjobs.com")
    assert headers["Content-Type"] == "application/json"


@needs_curl
def test_get_text_encoding_redirect_and_gzip(server):
    r = workday_curl.curl_send(prepared("GET", server + "/moved"), timeout=10)
    assert r.status_code == 200 and "caf\u00e9" in r.text
    assert r.url.endswith("/moved")
    g = workday_curl.curl_send(prepared("GET", server + "/gz"), timeout=10)
    assert g.json() == {"ok": True} and "Content-Encoding" not in g.headers


@needs_curl
def test_429_is_returned_with_headers(server):
    r = workday_curl.curl_send(prepared("GET", server + "/busy"), timeout=10)
    assert r.status_code == 429 and r.headers["Retry-After"] == "120"
    assert "cloudflare" in r.headers["server"]
    with pytest.raises(requests.HTTPError):
        r.raise_for_status()


@needs_curl
def test_timeout_and_connection_errors(server):
    with pytest.raises(requests.exceptions.Timeout):
        workday_curl.curl_send(prepared("GET", server + "/slow"), timeout=(1, 1))
    with pytest.raises(requests.exceptions.ConnectionError):
        workday_curl.curl_send(prepared("GET", "http://127.0.0.1:9/nothing"), timeout=(2, 2))


def test_header_block_takes_the_last_hop():
    text = "HTTP/2 302\r\nlocation: /x\r\n\r\nHTTP/2 200 \r\ncontent-type: text/html\r\nset-cookie: a=1\r\nset-cookie: b=2\r\n\r\n"
    line, headers = workday_curl._last_header_block(text)
    assert line.startswith("HTTP/2 200") and headers["content-type"] == "text/html"
    assert "location" not in headers and headers["set-cookie"] == "a=1, b=2"


@pytest.fixture
def fake_curl(monkeypatch):
    calls = []

    def fake(request, timeout=None):
        calls.append(request)
        r = requests.Response()
        r.status_code = 200
        r._content = b'{"jobPostings": []}'
        r.headers["Content-Type"] = "application/json"
        r.url, r.request = request.url, request
        return r

    monkeypatch.setattr(workday_curl, "curl_send", fake)
    monkeypatch.setattr(workday_curl, "curl_available", lambda: True)
    monkeypatch.setattr(scrapers, "_WORKDAY_DIRECT_GAP", 0.0)
    return calls


def test_adapter_sends_workday_through_curl_when_asked(monkeypatch, fake_curl):
    monkeypatch.setenv("WORKDAY_TRANSPORT", "curl")
    r = requests.post("https://curltest1.wd5.myworkdayjobs.com/wday/cxs/curltest1/Site/jobs",
                      json={"searchText": "AI Engineer"}, timeout=10)
    assert r.status_code == 200 and len(fake_curl) == 1
    sent = fake_curl[0]
    # the adapter's browser headers are on the request curl gets
    assert sent.headers["Origin"] == "https://curltest1.wd5.myworkdayjobs.com"
    assert "Chrome/" in sent.headers["User-Agent"]


def test_adapter_keeps_requests_by_default(monkeypatch, fake_curl):
    monkeypatch.delenv("WORKDAY_TRANSPORT", raising=False)
    sent = []

    def fake_send(self, request, **kw):
        sent.append(request)
        r = requests.Response()
        r.status_code = 200
        r._content = b"{}"
        r.url, r.request = request.url, request
        return r

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    requests.post("https://curltest2.wd5.myworkdayjobs.com/wday/cxs/curltest2/Site/jobs", json={}, timeout=10)
    assert len(sent) == 1 and fake_curl == []


def test_curl_missing_falls_back(monkeypatch, fake_curl):
    monkeypatch.setenv("WORKDAY_TRANSPORT", "curl")
    monkeypatch.setattr(workday_curl, "curl_available", lambda: False)
    assert scrapers._workday_use_curl() is False
