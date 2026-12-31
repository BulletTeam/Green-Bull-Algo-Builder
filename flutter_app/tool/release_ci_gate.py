"""Fail-closed exact-source CI admission for signed Android release candidates."""
import json
import re
import sys
from pathlib import Path

WORKFLOW_ID = 437240936
EXPECTED_JOBS = {
    "offline-tests (3.11)": "success",
    "offline-tests (3.13)": "success",
    "pg-runtime-integration": "success",
    "pg-paper-recovery": "success",
    "record-tested-build": "skipped",  # main must never write generated commits
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def positive_int(value):
    return type(value) is int and value > 0


def paginated_rows(payload, key):
    # gh api --paginate --slurp emits one JSON array containing the pages.
    check(isinstance(payload, list) and payload, "missing API pages")
    rows = []
    totals = set()
    for page in payload:
        check(isinstance(page, dict), "invalid API page")
        check(type(page.get("total_count")) is int and page["total_count"] >= 0,
              "missing API total_count")
        check(isinstance(page.get(key), list), "missing API rows")
        totals.add(page["total_count"])
        rows.extend(page[key])
    check(totals == {len(rows)}, "incomplete or changing API pagination")
    ids = [row.get("id") if isinstance(row, dict) else None for row in rows]
    check(all(positive_int(i) for i in ids) and len(ids) == len(set(ids)),
          "invalid or duplicate API row identity")
    return rows


def latest_success(payload, sha):
    check(re.fullmatch(r"[0-9a-f]{40}", sha), "invalid source commit")
    rows = paginated_rows(payload, "workflow_runs")
    check(rows, "no integrated main push run for the exact commit")
    for row in rows:
        check((row.get("head_sha"), row.get("head_branch"), row.get("event"),
               row.get("workflow_id")) == (sha, "main", "push", WORKFLOW_ID),
              "integrated workflow run is outside the exact main push scope")
        check(positive_int(row.get("run_number")) and positive_int(row.get("run_attempt")),
              "invalid integrated workflow run order")
    run = max(rows, key=lambda r: (r["run_number"], r["run_attempt"]))
    check(sum(r["run_number"] == run["run_number"] for r in rows) == 1,
          "ambiguous latest integrated run")
    check((run.get("status"), run.get("conclusion")) == ("completed", "success"),
          "latest integrated main push run is not successful")
    return run["id"], run["run_attempt"]


def verify_jobs(payload, sha, run_id, attempt):
    check(re.fullmatch(r"[0-9a-f]{40}", sha), "invalid source commit")
    check(positive_int(run_id) and positive_int(attempt), "invalid run identity")
    rows = paginated_rows(payload, "jobs")
    check(len(rows) == len(EXPECTED_JOBS), "unexpected integrated job count")
    names = {}
    for row in rows:
        check(row.get("run_id") == run_id and row.get("head_sha") == sha,
              "integrated job belongs to another source or run")
        # The URL already selects the exact attempt; if the API reports it,
        # additionally require the field to match.
        check(row.get("run_attempt", attempt) == attempt, "wrong integrated job attempt")
        check(row.get("status") == "completed", "unfinished integrated job")
        name = row.get("name")
        check(isinstance(name, str) and name not in names, "duplicate/invalid integrated job")
        names[name] = row.get("conclusion")
    check(names == EXPECTED_JOBS, "integrated job set/conclusions do not match")


def verify_run(payload, sha, run_id, attempt):
    # Re-read the selected run after fetching attempt-bound jobs: fail if a
    # rerun has displaced that exact earned success.
    check(isinstance(payload, dict), "invalid integrated run")
    check((payload.get("id"), payload.get("run_attempt")) == (run_id, attempt),
          "integrated run attempt changed during verification")
    check((payload.get("head_sha"), payload.get("head_branch"), payload.get("event"),
           payload.get("workflow_id"), payload.get("status"), payload.get("conclusion")) ==
          (sha, "main", "push", WORKFLOW_ID, "completed", "success"),
          "integrated run no longer successful")


def main(argv):
    command, file, sha, *ids = argv
    payload = json.loads(Path(file).read_text())
    if command == "pick" and not ids:
        print(*latest_success(payload, sha))
    elif command == "same-latest" and len(ids) == 2:
        check(latest_success(payload, sha) == tuple(map(int, ids)),
              "latest integrated workflow changed during verification")
    elif command in ("jobs", "run") and len(ids) == 2:
        (verify_jobs if command == "jobs" else verify_run)(payload, sha, *map(int, ids))
    else:
        raise ValueError("invalid release CI gate invocation")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, KeyError, TypeError, OSError) as error:
        print("RELEASE CI ADMISSION REJECTED:", error, file=sys.stderr)
        sys.exit(2)
