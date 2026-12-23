"""scripts/changedetection_diagnose.py: picking, grouping and reading replies."""
import importlib.util
import os
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "cd_diag", os.path.join(ROOT, "scripts", "changedetection_diagnose.py"))
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)

WD3 = "https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/Careers/jobs"
WD5 = "https://globex.wd5.myworkdayjobs.com/wday/cxs/globex/Jobs/jobs"
WD5B = "https://initech.wd5.myworkdayjobs.com/wday/cxs/initech/Ext/jobs"


def test_cluster_and_board_page():
    assert diag.cluster_of(WD3) == "wd3"
    assert diag.cluster_of("https://example.com/") == "other"
    assert diag.board_page(WD5) == "https://globex.wd5.myworkdayjobs.com/en-US/Jobs"


def test_classify_reply():
    assert diag.classify_reply(200, '{"total":1,"jobPostings":[]}') == "jobs"
    assert diag.classify_reply(429, "Security Check  Support ID: x") == "block page"
    assert diag.classify_reply(429, "") == "429"
    assert diag.classify_reply(400, "{}") == "other"


class FakeApi:
    def watches(self):
        return {
            "1": {"title": "acme", "url": WD3, "last_error": "429"},
            "2": {"title": "globex", "url": WD5, "last_error": "429"},
            "3": {"title": "initech", "url": WD5B, "last_error": "429"},
            "4": {"title": "ok", "url": WD5, "last_error": False},
            "5": {"title": "zz", "url": WD3, "last_error": "429", "paused": True},
        }


def _args(**kw):
    base = dict(count=2, all=False, titles=None, browser_only=False)
    base.update(kw)
    return SimpleNamespace(**base)


def test_pick_failing_spreads_over_clusters_first():
    picked = [w["title"] for _, w in diag._pick_failing(FakeApi(), _args())]
    assert picked == ["acme", "globex"]
    assert [w["title"] for _, w in diag._pick_failing(FakeApi(), _args(all=True))] == \
        ["acme", "globex", "initech"]
    assert [w["title"] for _, w in diag._pick_failing(FakeApi(), _args(titles="initech"))] == ["initech"]


def test_merged_headers_sets_browser_headers_and_keeps_others():
    existing = {"user-agent": "old", "X-Custom": "1", "content-type": "text/plain"}
    new = diag.merged_headers(existing, WD5)
    assert new["User-Agent"] == diag.BROWSER_UA
    assert new["Content-Type"] == "application/json"
    assert new["X-Custom"] == "1"
    assert "user-agent" not in new and "content-type" not in new
    assert new["Referer"] == "https://globex.wd5.myworkdayjobs.com/en-US/Jobs"
    assert new["Origin"] == "https://globex.wd5.myworkdayjobs.com"
    assert diag.merged_headers(new, WD5) == new
