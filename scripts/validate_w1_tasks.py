"""Check the W1 suite: each issue's hidden test passes on the fixture repo and fails once the
issue is injected; each task's edits apply cleanly and its full hidden test fails before the fix.
Run from the repo root: python3 -m scripts.validate_w1_tasks"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from workloads.w1 import tasks as T
from workloads.w1.prepare import VERIFY_FILE, build_repo


def run_verify(repo: Path, code: str) -> tuple[bool, str]:
    f = repo / VERIFY_FILE
    f.parent.mkdir(exist_ok=True)
    f.write_text(code)
    p = subprocess.run([sys.executable, "-m", "unittest", "tests_hidden.test_verify"], cwd=repo,
                       capture_output=True, text=True, timeout=60)
    return p.returncode == 0, p.stderr[-400:]


def issue_verify(u: str) -> str:
    return T.VERIFY_HEADER + "\n\n" + T.ISSUES[u]["verify"]


def main() -> int:
    bad = []
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for u in T.ISSUES:
            ok_clean, out_c = run_verify(build_repo(d / "clean", []), issue_verify(u))
            try:
                ok_broken, _ = run_verify(build_repo(d / "broken", T.ISSUES[u]["ops"]), issue_verify(u))
            except Exception as e:
                ok_broken = None; out_c = str(e)
            status = "ok" if ok_clean and ok_broken is False else "FAIL"
            if status == "FAIL":
                bad.append(u)
            print(f"{u}: clean_pass={ok_clean} broken_pass={ok_broken} {status}" + ("" if status == "ok" else f"\n   {out_c}"))
        for t in T.all_tasks():
            try:
                repo = build_repo(d / "task", t["ops"])
                ok_broken, _ = run_verify(repo, t["verify"])
                vis = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=repo,
                                     capture_output=True, text=True).returncode == 0
                ok_clean, _ = run_verify(build_repo(d / "clean", []), t["verify"])
            except Exception as e:
                print(f"{t['task_id']}: ERROR {e}"); bad.append(t["task_id"]); continue
            status = "ok" if ok_clean and not ok_broken else "FAIL"
            if status == "FAIL":
                bad.append(t["task_id"])
            print(f"{t['task_id']} {'+'.join(t['issues']):12} clean_pass={ok_clean} broken_pass={ok_broken} visible_tests_pass_before_fix={vis} {status}")
    print("ALL OK" if not bad else f"FAILED: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
