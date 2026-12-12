"""Request the existing bilateral gate when its automated delivery is overdue."""
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone

GATE = "live-engine-federation-gate.yml"
CLOCK_TITLE = "Canonical federation clock fallback"
BOT_ID = 41898282
REFRESH_AFTER = timedelta(hours=4)


def gate_needs_refresh(runs, repo, now):
    for run in runs:
        if run.get("head_branch") != "main" or (run.get("head_repository") or {}).get("full_name") != repo:
            continue
        if run["status"] != "completed":
            return False
        automatic = run["event"] == "schedule" or (
            run["event"] == "workflow_dispatch" and run.get("display_title") == CLOCK_TITLE
            and (run.get("actor") or {}).get("id") == BOT_ID
        )
        if not automatic or run.get("conclusion") != "success":
            continue
        try:
            raw = run["updated_at"]
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if stamp.utcoffset() is None or stamp > now:
                raise ValueError
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError("successful gate run has an invalid completion time") from exc
        if now - stamp < REFRESH_AFTER:
            return False
    return True


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    runs_url = f"repos/{repo}/actions/workflows/{GATE}/runs?branch=main&per_page=50"
    rows = json.loads(subprocess.check_output(["gh", "api", runs_url], timeout=30))["workflow_runs"]
    if gate_needs_refresh(rows, repo, datetime.now(timezone.utc)):
        dispatch = ["gh", "workflow", "run", GATE, "--repo", repo, "--ref", "main",
                    "-f", "origin=gate-clock"]
        parent_run_id = os.environ.get("GITHUB_RUN_ID", "")
        parent_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
        if parent_run_id.isdecimal() and parent_attempt.isdecimal():
            dispatch.extend(["-f", f"clock_parent_run_id={parent_run_id}",
                             "-f", f"clock_parent_run_attempt={parent_attempt}"])
        subprocess.run(dispatch, check=True, timeout=30)
        print("Requested the canonical federation gate after a delivery gap.")
    else:
        print("The canonical gate is active or has a recent automatic success.")


if __name__ == "__main__":
    main()
