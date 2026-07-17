from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    sidecar_directory = Path(__file__).resolve().parents[1]
    fixture = (sidecar_directory / "tests" / "fixtures" / "generate_plan.request.json").read_text(
        encoding="utf-8"
    )
    completed = subprocess.run(
        [sys.executable, "-m", "travel_planner_agent"],
        cwd=sidecar_directory,
        input=(fixture + "\n").encode("utf-8"),
        capture_output=True,
        timeout=30,
        check=False,
    )
    stdout = completed.stdout.decode("utf-8")
    stderr = completed.stderr.decode("utf-8", errors="replace")
    lines = [line for line in stdout.splitlines() if line.strip()]
    events = [json.loads(line) for line in lines]
    if completed.returncode != 0:
        raise RuntimeError(f"sidecar exited with {completed.returncode}: {stderr}")
    if not events or events[-1].get("type") != "result":
        raise RuntimeError("sidecar stdout did not end with a result event")
    print(f"protocol smoke passed: {len(events)} JSON events; final=result")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
