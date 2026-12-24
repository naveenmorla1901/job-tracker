"""app/workday_lane.py: one Workday board at a time, all day."""
import json
import subprocess
import sys

import pytest

from app import workday_lane as lane

BOARDS = ["abbott", "accenture", "aep"]
QUERIES = ["Data Scientist", "Machine Learning Engineer", "AI Engineer", "AI Researcher",
           "Generative AI", "LLM Engineer", "MLOps Engineer"]


def test_next_visit_rotates_boards_and_searches():
    state = {}
    seen = [lane.next_visit(BOARDS, QUERIES, state, per_visit=2) for _ in range(6)]
    assert [b for b, _ in seen] == ["abbott", "accenture", "aep", "abbott", "accenture", "aep"]
    assert seen[0][1] == ["Data Scientist", "Machine Learning Engineer"]
    assert seen[3][1] == ["AI Engineer", "AI Researcher"]
    # after 4 visits a board has had every search (7 searches, 2 per visit, wrapping)
    state = {}
    covered = set()
    for _ in range(4 * len(BOARDS)):
        board, picked = lane.next_visit(BOARDS, QUERIES, state, per_visit=2)
        if board == "aep":
            covered.update(picked)
    assert covered == set(QUERIES)


def test_next_visit_survives_a_changed_board_list():
    state = {"board_index": 7, "query_offset": {"abbott": 9}}
    board, picked = lane.next_visit(BOARDS, QUERIES, state, per_visit=2)
    assert board == "accenture" and picked == QUERIES[:2]
    with pytest.raises(ValueError):
        lane.next_visit([], QUERIES, {})


def test_rest_doubles_after_refusals_and_resets_after_a_clean_visit():
    state = {}
    assert lane.rest_after(state, True, 1000, base=600, cap=3600) == 600
    assert lane.rest_after(state, True, 1000, base=600, cap=3600) == 1200
    assert lane.rest_after(state, True, 1000, base=600, cap=3600) == 2400
    assert lane.rest_after(state, True, 1000, base=600, cap=3600) == 3600
    assert state["rest_until"] == 1000 + 3600
    assert lane.rest_after(state, False, 2000) == 0
    assert state["strikes"] == 0 and state["rest_until"] == 0


def test_step_visits_rests_and_records():
    clock = [10_000.0]
    calls = []

    def visit(board, picked):
        calls.append((board, picked))
        clock[0] += 90
        return {"status": "success", "jobs": 3, "rate_limited": board == "accenture"}

    state = {}
    assert lane.step(state, BOARDS, QUERIES, visit=visit, now=lambda: clock[0]) == lane.BOARD_PAUSE_SECONDS
    delay = lane.step(state, BOARDS, QUERIES, visit=visit, now=lambda: clock[0])
    assert state["strikes"] == 1 and delay == 60.0
    # while resting nothing is sent
    before = len(calls)
    assert lane.step(state, BOARDS, QUERIES, visit=visit, now=lambda: clock[0]) == 60.0
    assert len(calls) == before
    clock[0] = state["rest_until"] + 1
    lane.step(state, BOARDS, QUERIES, visit=visit, now=lambda: clock[0])
    assert calls[-1][0] == "aep" and state["strikes"] == 0
    assert [v["refused"] for v in state["recent"]] == [False, True, False]
    assert state["recent"][0]["seconds"] == 90


def test_state_file_and_lane_is_active(tmp_path, monkeypatch):
    path = tmp_path / "lane.json"
    assert not lane.lane_is_active(path)
    lane.save_state({"board_index": 2}, path, now=1000)
    assert lane.load_state(path)["board_index"] == 2
    assert lane.lane_is_active(path, now=1000 + 60)
    assert not lane.lane_is_active(path, now=1000 + lane.LANE_STALE_SECONDS + 1)
    monkeypatch.setenv("WORKDAY_LANE_ENABLED", "0")
    assert not lane.lane_is_active(path, now=1000 + 60)
    path.write_text("not json")
    assert lane.load_state(path) == {}


def test_run_visit_builds_the_command_and_reads_the_summary():
    seen = {}

    def runner(cmd, cwd, env, capture_output, text, timeout):
        seen.update(cmd=cmd, env=env)
        summary = {"scraper": "aep", "status": "success", "jobs": 4, "errors": 0, "rate_limited": False}
        return subprocess.CompletedProcess(cmd, 0, stdout="aep: jobs=4\n" + json.dumps(summary) + "\n", stderr="")

    result = lane.run_visit("aep", ["Data Scientist", "AI Engineer"], runner=runner, gap=30)
    assert result["jobs"] == 4 and result["board"] == "aep" and not result["rate_limited"]
    cmd = seen["cmd"]
    assert cmd[0] == sys.executable and cmd[2] == "aep"
    assert cmd[cmd.index("--roles") + 1] == "Data Scientist|AI Engineer"
    assert "--json" in cmd and "--dry-run" not in cmd
    env = seen["env"]
    assert env["WORKDAY_DIRECT_GAP_SECONDS"] == "30"
    assert env["WORKDAY_PROXY_URLS"] == "" and env["WORKDAY_MAX_CONCURRENCY"] == "1"
    assert env["WORKDAY_TRANSPORT"] == lane.TRANSPORT == "curl"


def test_run_visit_reports_crashes_and_timeouts():
    def crashed(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Traceback\nImportError: boom")

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    assert lane.run_visit("x", ["a"], runner=crashed)["status"] == "crashed"
    assert lane.run_visit("x", ["a"], runner=slow)["status"] == "timeout"


def test_status_text():
    state = {"board_index": 3, "updated_at": 100, "strikes": 1, "rest_until": 700,
             "recent": [{"board": "aep", "status": "success", "jobs": 2, "refused": False},
                        {"board": "abbott", "status": "partial", "jobs": 0, "refused": True}]}
    text = lane.status_text(state, 280, now=160)
    assert "boards 280" in text and "resting 540s" in text
    assert "1 clean, 1 refused, 2 jobs seen" in text and "REFUSED" in text
