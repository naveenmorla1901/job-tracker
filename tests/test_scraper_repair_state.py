import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import scraper_repair_state as repair  # noqa: E402


def problem(name, status="partial", cluster="parse", error="KeyError: jobs"):
    return {
        "scraper_name": name,
        "company": name.title(),
        "status": status,
        "cluster": cluster,
        "error_head": error,
    }


def test_sync_adds_pending_entries(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    result = repair.sync(state, {"problems": [problem("abbott")]})

    assert result["added"] == 1
    entry = state["scrapers"]["abbott"]
    assert entry["status"] == "pending"
    assert entry["severity"] == "partial"
    assert entry["cluster"] == "parse"
    assert entry["attempts"] == 0


def test_sync_updates_error_without_resetting_attempts(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    repair.sync(state, {"problems": [problem("abbott")]})
    state["scrapers"]["abbott"]["attempts"] = 2

    repair.sync(
        state,
        {"problems": [problem("abbott", status="failure", cluster="timeout", error="ReadTimeout")]},
    )

    entry = state["scrapers"]["abbott"]
    assert entry["attempts"] == 2
    assert entry["severity"] == "failure"
    assert entry["cluster"] == "timeout"
    assert entry["error"] == "ReadTimeout"


def test_sync_reopens_a_fixed_scraper_that_regressed(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    repair.sync(state, {"problems": [problem("abbott")]})
    repair.claim(state, "abbott")
    repair.finish(
        state, "abbott", "fixed", commit="abc1234", deployed=True, verified="success"
    )

    result = repair.sync(state, {"problems": [problem("abbott")]})

    entry = state["scrapers"]["abbott"]
    assert result["regressed"] == 1
    assert entry["status"] == "pending"
    assert entry["regressions"] == 1
    assert entry["deployed"] is False


def test_next_prefers_in_progress_then_failures_alphabetically(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    repair.sync(
        state,
        {
            "problems": [
                problem("zeta", status="partial"),
                problem("alpha", status="failure"),
                problem("mike", status="failure"),
            ]
        },
    )

    assert repair.next_entry(state)["scraper"] == "alpha"
    repair.claim(state, "mike")
    assert repair.next_entry(state)["scraper"] == "mike"


def test_claim_counts_attempts_and_blocks_after_three(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    repair.sync(state, {"problems": [problem("abbott")]})

    for _ in range(3):
        repair.claim(state, "abbott")
        state["scrapers"]["abbott"]["status"] = "pending"

    try:
        repair.claim(state, "abbott")
    except ValueError as exc:
        assert "attempts" in str(exc)
    else:  # pragma: no cover - the assertion above must fail first
        raise AssertionError("claim should refuse a fourth attempt")


def test_claim_is_idempotent_while_in_progress(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    repair.sync(state, {"problems": [problem("abbott")]})

    repair.claim(state, "abbott")
    repair.claim(state, "abbott")

    assert state["scrapers"]["abbott"]["attempts"] == 1


def test_finish_fixed_requires_commit_and_deployment(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    repair.sync(state, {"problems": [problem("abbott")]})
    repair.claim(state, "abbott")

    try:
        repair.finish(state, "abbott", "fixed", deployed=True)
    except ValueError as exc:
        assert "commit" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("fixed should require a commit")

    try:
        repair.finish(state, "abbott", "fixed", commit="abc1234")
    except ValueError as exc:
        assert "deployed" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("fixed should require deployment")

    entry = repair.finish(
        state, "abbott", "fixed", commit="abc1234", deployed=True, verified="success"
    )
    assert entry["status"] == "fixed"
    assert entry["deployed"] is True


def test_reopen_puts_a_blocked_scraper_back_in_the_queue(tmp_path):
    state = repair.load(tmp_path / "ledger.json")
    repair.sync(state, {"problems": [problem("abbott")]})
    repair.finish(state, "abbott", "blocked", note="needs login")

    repair.reopen(state, "abbott", note="user supplied a board URL")

    assert state["scrapers"]["abbott"]["status"] == "pending"
    assert state["scrapers"]["abbott"]["note"] == "user supplied a board URL"


def test_save_and_load_roundtrip(tmp_path):
    path = tmp_path / "nested" / "ledger.json"
    state = repair.load(path)
    repair.sync(state, {"problems": [problem("abbott")]})
    repair.save(path, state)

    loaded = repair.load(path)
    assert loaded["scrapers"]["abbott"]["status"] == "pending"
    assert loaded["updated_at"] >= loaded["created_at"]


def test_cli_sync_next_and_show(tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    audit = tmp_path / "audit.json"
    audit.write_text(
        json.dumps({"problems": [problem("abbott"), problem("zeta", status="failure")]}),
        encoding="utf-8",
    )

    assert repair.main(["--ledger", str(ledger), "sync", "--audit", str(audit)]) == 0
    capsys.readouterr()
    assert repair.main(["--ledger", str(ledger), "next"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["scraper"] == "zeta"

    assert repair.main(["--ledger", str(ledger), "show"]) == 0
    assert "pending" in capsys.readouterr().out
