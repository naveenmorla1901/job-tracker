"""Offline tests for scripts/workday_fetch_lab.py (local HTTP server, no Workday)."""
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("wdlab", ROOT / "scripts" / "workday_fetch_lab.py")
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)

BOARD = {"board": "acme", "host": "acme.wd5.myworkdayjobs.com", "tenant": "acme", "site": "Careers",
         "api": "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs",
         "page": "https://acme.wd5.myworkdayjobs.com/en-US/Careers"}


class Handler(BaseHTTPRequestHandler):
    seen = []
    refuse_detail = False

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", cookie=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        Handler.seen.append(("GET", self.path, dict(self.headers)))
        if "/job/" in self.path:
            if Handler.refuse_detail:
                return self._send(429, "Too Many Requests", "text/plain")
            if self.path.startswith("/wday/cxs/"):
                return self._send(200, json.dumps({"jobPostingInfo": {"title": "DS", "startDate": "2026-12-20"}}))
            return self._send(200, '<html><script type="application/ld+json">{"datePosted":"2026-12-20"}</script></html>',
                              "text/html")
        return self._send(200, "<html>board</html>", "text/html", cookie="CALYPSO_CSRF_TOKEN=tok123; Path=/")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode()
        Handler.seen.append(("POST", self.path, dict(self.headers), body))
        if "python-requests" in (self.headers.get("User-Agent") or ""):
            return self._send(429, "no")
        postings = [{"title": f"Job {i}", "externalPath": f"/job/Columbus-OH/Job-{i}_R{i}"} for i in range(3)]
        return self._send(200, json.dumps({"total": 3, "jobPostings": postings}))


@pytest.fixture
def server():
    Handler.seen = []
    Handler.refuse_detail = False
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


class NoSleepPacer(lab.Pacer):
    def __init__(self):
        super().__init__(0, 0)
        self.rests = []

    def done(self, outcome):
        self.rests.append(outcome)


def test_board_from_source_both_hosts():
    b = lab.board_from_source("x", 'u = "https://aep.wd1.myworkdayjobs.com/wday/cxs/aep/AEPCareerSite/jobs"')
    assert b["page"] == "https://aep.wd1.myworkdayjobs.com/en-US/AEPCareerSite"
    s = lab.board_from_source("y", 'u="https://wd1.myworkdaysite.com/wday/cxs/ten/Site_1/jobs"')
    assert s["page"] == "https://wd1.myworkdaysite.com/en-US/recruiting/ten/Site_1"
    assert lab.board_from_source("z", "no workday here") is None


def test_find_and_sample_spread_zones(tmp_path):
    for i, zone in enumerate(["wd1"] * 6 + ["wd5"] * 3 + ["wd3"]):
        (tmp_path / f"b{i}.py").write_text(f'u="https://t{i}.{zone}.myworkdayjobs.com/wday/cxs/t{i}/S/jobs"')
    (tmp_path / "__init__.py").write_text("")
    boards = lab.find_boards(tmp_path)
    assert len(boards) == 10
    picked = lab.sample_boards(boards, 4, seed=1)
    assert len(picked) == 4 and len({b["api"] for b in picked}) == 4
    assert picked == lab.sample_boards(boards, 4, seed=1)


@pytest.mark.parametrize("status,ctype,body,want,expected", [
    (429, "text/plain", "x", True, "refused"),
    (403, "text/html", "x", True, "blocked"),
    (200, "text/html", "<title>Security Check</title>", True, "blocked"),
    (200, "text/html", "<html>job</html>", True, "blocked"),
    (200, "application/json", '{"jobPostings": []}', True, "ok"),
    (200, "text/html", "<html>job</html>", False, "ok"),
    (500, "text/plain", "x", True, "error"),
])
def test_classify(status, ctype, body, want, expected):
    assert lab.classify(status, ctype, body, want) == expected


def test_pacer_rests_after_refusal():
    clock = [100.0]
    slept = []
    p = lab.Pacer(20, 300, sleep=lambda s: (slept.append(s), clock.__setitem__(0, clock[0] + s)),
                  clock=lambda: clock[0])
    p.wait()
    p.done("refused")
    p.wait()
    p.done("ok")
    p.wait()
    assert slept == [300, 20]


def test_lane_variant_sends_lane_headers_and_html_details(server):
    rec = lab.visit(BOARD, "requests_lane", "Data Scientist", 2, NoSleepPacer(), rewrite=server)
    # the mock refuses the python-requests UA; the lane sets a Chrome UA, so it passes
    assert rec["result"] == "clean", rec
    kinds = [q["kind"] for q in rec["requests"]]
    assert kinds == ["search", "detail", "detail"]
    post = [s for s in Handler.seen if s[0] == "POST"][0]
    assert json.loads(post[3])["searchText"] == "Data Scientist"
    assert post[2]["Origin"] == "https://acme.wd5.myworkdayjobs.com"
    gets = [s for s in Handler.seen if s[0] == "GET"]
    assert all(g[1].startswith("/en-US/Careers/job/") for g in gets)


def test_warm_variant_opens_board_and_uses_csrf_and_json(server):
    rec = lab.visit(BOARD, "requests_warm", "Data Scientist", 1, NoSleepPacer(), rewrite=server)
    assert rec["result"] == "clean", rec
    assert [q["kind"] for q in rec["requests"]] == ["page", "search", "detail"]
    post = [s for s in Handler.seen if s[0] == "POST"][0]
    assert post[2].get("X-CALYPSO-CSRF-TOKEN") == "tok123"
    assert "tok123" in post[2].get("Cookie", "")
    detail = [s for s in Handler.seen if s[0] == "GET" and "/job/" in s[1]][0]
    assert detail[1].startswith("/wday/cxs/acme/Careers/job/")


def test_refused_detail_marks_visit_refused_and_stops(server):
    Handler.refuse_detail = True
    pacer = NoSleepPacer()
    rec = lab.visit(BOARD, "requests_lane", "Data Scientist", 3, pacer, rewrite=server)
    assert rec["result"] == "refused"
    assert [q["outcome"] for q in rec["requests"]] == ["ok", "refused"]
    assert pacer.rests[-1] == "refused"


@pytest.mark.skipif(not lab.shutil.which("curl"), reason="no curl")
def test_curl_variant(server):
    rec = lab.visit(BOARD, "curl_lane", "Machine Learning Engineer", 1, NoSleepPacer(), rewrite=server)
    assert rec["result"] == "clean", rec
    assert rec["postings"] == 3


def test_cffi_variants(server):
    pytest.importorskip("curl_cffi")
    for v in ("cffi_lane", "cffi_warm"):
        rec = lab.visit(BOARD, v, "Data Scientist", 1, NoSleepPacer(), rewrite=server)
        assert rec["result"] == "clean", (v, rec)


def test_run_and_report(server, tmp_path):
    out = tmp_path / "r.jsonl"
    variants, _ = lab.available_variants(["requests_lane", "requests_warm", "curl_lane"])
    n = lab.run([BOARD], variants, 1, 1, 0, 0, str(out), seed=1, rewrite=server, log=lambda s: None)
    assert n == len(variants)
    text = lab.report([str(out)])
    assert "requests_lane" in text and "100.0%" in text
    assert "clean by data center: wd5" in text
