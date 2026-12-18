"""End-to-end console interaction tests using small controlled and real data."""

import io
import re
import subprocess
import sys
from pathlib import Path

import pytest

from planner import NationalPark, ParkDatabase, Trail
from planner.cli import main, run_cli
from test_models import park_record, trail_record


@pytest.fixture
def db():
    park = NationalPark.from_dict(park_record(name="Alpha National Park", states="CA,NV"))
    rows = [
        dict(trail_id="a", trail_group_id="a", name="Lake Loop", distance_miles=1.5,
             difficulty="easy", duration_average_min=25, duration_pessimistic_min=55,
             access_status="unknown"),
        dict(trail_id="b", trail_group_id="b", name="Summit Trail", distance_miles=2,
             difficulty="easy", duration_average_min=30, duration_pessimistic_min=60,
             access_status="open"),
        dict(trail_id="c", trail_group_id="c", name="Closed Lake", distance_miles=1,
             difficulty="easy", duration_average_min=10, duration_pessimistic_min=20,
             access_status="closed"),
        dict(trail_id="d", trail_group_id="d", name="Forest Trail", distance_miles=1,
             difficulty="normal", duration_average_min=20, duration_pessimistic_min=40,
             access_status="unknown"),
    ]
    for row in rows:
        park.add_trail(Trail.from_dict(trail_record(**row)))
    empty = NationalPark.from_dict(park_record(
        park_code="empty", name="Beta National Park", states="NY"))
    return ParkDatabase([empty, park])


def session(db, monkeypatch, capsys, *answers):
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(answers) + "\n"))
    run_cli(db)
    return capsys.readouterr().out


def test_main_menu_rejects_bad_choices_and_exits(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "", "12", "9", "0")
    assert out.count("Invalid choice.") == 3
    assert "1. Explore National Parks" in out
    assert "2. Browse Hiking Trails" in out
    assert "3. Plan a Hike" in out
    assert out.endswith("Goodbye!\n")


def test_list_parks_includes_empty_and_sorts(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "1", "1", "0", "0")
    assert "Parks found: 2" in out
    assert out.index("[test] Alpha") < out.index("[empty] Beta")
    assert "[empty] Beta National Park | NY | No trail data collected" in out


def test_park_name_search_and_no_match(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "1", "2", "", "ALpHa", "2", "nonexistent", "0", "0")
    assert "Enter a nonempty search keyword." in out
    assert "Parks found: 1" in out
    assert "[test] Alpha" in out
    assert "[empty] Beta" not in out
    assert "Parks found: 0" in out


def test_state_search_matches_exact_multistate_token(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "1", "3", "C", "nv", "3", "NA", "0", "0")
    assert "Enter a two-letter abbreviation" in out
    assert "[test] Alpha" in out
    assert "[empty] Beta" not in out
    assert "Parks found: 1" in out and "Parks found: 0" in out


def test_park_details_and_unknown_park_retry(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "1", "4", "wrong", "EMPTY", "0", "0")
    assert "Unknown park code." in out
    assert "Beta National Park [empty]" in out
    assert "Collected trails: 0" in out
    assert "No trail data collected for this park" in out


def test_trail_list_includes_closed_and_unknown(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "2", "TEST", "1", "0", "0")
    assert "Trails found: 4" in out
    assert "[c] Closed Lake" in out and "| closed" in out
    assert "[a] Lake Loop" in out and "| unknown" in out
    assert "Unknown does not mean open." in out


def test_trail_name_search(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "2", "test", "2", "LaKe", "0", "0")
    assert "Trails found: 2" in out
    assert "[a] Lake Loop" in out and "[c] Closed Lake" in out
    assert "[b] Summit Trail" not in out


@pytest.mark.parametrize("duration_mode, expected", [("1", True), ("2", False)])
def test_combined_filters_respect_duration_mode(db, monkeypatch, capsys, duration_mode, expected):
    out = session(db, monkeypatch, capsys, "2", "test", "3",
                  "easy", "1.5", "30", duration_mode, "unknown", "0", "0")
    assert ("[a] Lake Loop" in out) is expected
    assert "Trails found: " + str(int(expected)) in out
    assert "[b] Summit Trail" not in out
    assert "[c] Closed Lake" not in out
    assert "[d] Forest Trail" not in out


def test_filter_blank_means_no_constraint(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "2", "test", "3", "", "", "", "", "0", "0")
    assert "Trails found: 4" in out


def test_filter_zero_is_not_unset_and_invalid_value_retries(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "2", "test", "3", "medium", "", "nan", "0",
                  "", "", "0", "0")
    assert "Choose one of:" in out and "Enter a finite number" in out
    assert "Trails found: 0" in out


def test_trail_details(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "2", "test", "4", "missing", "a", "0", "0")
    assert "Unknown trail ID in this park." in out
    assert "Lake Loop [a]" in out
    assert "Average duration: 25 min (budgeted: 30 min)" in out
    assert "Pessimistic duration: 55 min (budgeted: 60 min)" in out
    assert "Source: https://www.nps.gov/test" in out


@pytest.mark.parametrize("choice,algorithm", [("", "dp"), ("2", "greedy"), ("3", "brute_force")])
def test_plan_dispatch_and_budgeted_costs(db, monkeypatch, capsys, choice, algorithm):
    out = session(db, monkeypatch, capsys, "3", "test", "30", "2", "1", "2", choice, "0")
    assert f"Algorithm: {algorithm}" in out
    assert "Total distance: 2 mi" in out
    assert "Trail count: 1" in out
    assert "Budgeted time: 30 / 30 min" in out
    assert "Budgeted exertion: 2 / 2 points" in out
    assert "- Summit Trail [b]" in out
    assert "- Closed Lake [c]" not in out
    assert ("approximate heuristic" in out) == (algorithm == "greedy")
    assert re.search(r"Recommendation runtime: \d+\.\d{3} ms", out)


def test_planning_invalid_inputs_retry_and_pessimistic_mode(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "3", "bad", "test",
                  "-1", "nan", "1441", "60", "inf", "-0.5", "1.5",
                  "12", "2", "1", "1", "0")
    assert out.count("Enter a finite number") == 5
    assert "Invalid choice." in out
    assert "Duration mode: pessimistic" in out
    assert "- Lake Loop [a]" in out
    assert "Modeled hiking time: 55 min" in out
    assert "Budgeted time: 60 / 60 min" in out
    assert "Warning: 1 selected trail(s) have unknown access." in out


@pytest.mark.parametrize("mode", ["2", "3"])
def test_empty_park_distinguished_from_no_plan(db, monkeypatch, capsys, mode):
    out = session(db, monkeypatch, capsys, mode, "empty", "3", "test",
                  "0", "0", "1", "1", "1", "0")
    assert "No trail data collected for this park" in out
    assert "No feasible nonempty trail combination" in out
    assert "Trail count: 0" in out


def test_exhaustive_timeout_does_not_display_solution(db, monkeypatch, capsys):
    def timeout(*args, **kwargs):
        assert kwargs["algorithm"] == "brute_force"
        raise TimeoutError
    monkeypatch.setattr("planner.cli.HikingPlanner.recommend", timeout)
    out = session(db, monkeypatch, capsys, "3", "test", "60", "10", "1", "1", "3", "0")
    assert "TIMEOUT" in out and "No exact result is available" in out
    assert "=== Hiking Plan ===" not in out
    assert "Goodbye!" in out


def test_cancel_and_eof(db, monkeypatch, capsys):
    out = session(db, monkeypatch, capsys, "1", "2", "back", "0", "2", "back",
                  "3", "test", "back")
    assert out.endswith("Goodbye!\n")
    assert "=== Hiking Plan ===" not in out


def test_main_handles_load_failure(monkeypatch, capsys):
    def missing():
        raise FileNotFoundError("missing.json")
    monkeypatch.setattr("planner.cli.ParkDatabase.load", missing)
    assert main() == 1
    assert "Could not load the hiking database" in capsys.readouterr().out


def test_real_cli_entry_point():
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run([sys.executable, str(root / "main.py")], cwd=root,
                               input="3\nyell\n360\n10\n1\n1\n1\n0\n",
                               text=True, capture_output=True, timeout=10)
    assert completed.returncode == 0, completed.stderr
    assert "Trail count: 5" in completed.stdout
    assert "Total distance: 7.9 mi" in completed.stdout
    assert "Budgeted time: 360 / 360 min" in completed.stdout
    assert "Budgeted exertion: 9 / 10 points" in completed.stdout
