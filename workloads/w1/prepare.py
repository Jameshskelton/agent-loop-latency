"""Build a task's starting repo (fixture repo + the task's breaking edits) and its hidden test."""
from __future__ import annotations

import io
import shutil
import tarfile
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixture_repo"
VERIFY_DIR = "tests_hidden"          # uploaded only after the agent finishes
VERIFY_FILE = f"{VERIFY_DIR}/test_verify.py"


class OpError(RuntimeError):
    pass


def apply_ops(root: Path, ops) -> None:
    for rel, old, new in ops:
        p = root / rel
        text = p.read_text()
        n = text.count(old)
        if n != 1:
            raise OpError(f"{rel}: expected exactly 1 match, found {n}: {old[:60]!r}")
        p.write_text(text.replace(old, new))


def build_repo(dest: Path, ops) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(FIXTURE, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    apply_ops(dest, ops)
    return dest


def tar_bytes(root: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for p in sorted(root.rglob("*")):
            if "__pycache__" in p.parts:
                continue
            info = tf.gettarinfo(str(p), arcname=str(p.relative_to(root)))
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            if p.is_file():
                with p.open("rb") as f:
                    tf.addfile(info, f)
            else:
                tf.addfile(info)
    return buf.getvalue()
