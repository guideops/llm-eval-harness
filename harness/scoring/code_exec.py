from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

try:
    import resource  # Unix only; sandbox falls back to timeout-only limits elsewhere
except ImportError:
    resource = None

from harness.scoring.programmatic import ScoreResult


def extract_python(text: str) -> str:
    fence = "```"
    if fence not in text:
        return text
    parts = text.split(fence)
    for part in parts[1::2]:
        if part.lstrip().startswith("python"):
            return part.lstrip()[6:].strip()
    return parts[1].strip()


def _limits() -> None:
    if resource is None:
        return
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))


def score_code(text: str, tests: list[str], timeout_s: float = 5.0) -> ScoreResult:
    code = extract_python(text)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "solution.py").write_text(code, encoding="utf-8")
        test_lines = "\n".join(tests)
        runner = textwrap.dedent(
            f"""
            from solution import *

            total = {len(tests)}
            passed = 0
            failures = []
            tests = {tests!r}
            for index, statement in enumerate(tests, start=1):
                try:
                    exec(statement, globals(), globals())
                    passed += 1
                except Exception as exc:
                    failures.append({{"index": index, "statement": statement, "error": repr(exc)}})
            print({{"passed": passed, "total": total, "failures": failures}})
            if failures:
                raise SystemExit(1)
            """
        )
        (root / "test_runner.py").write_text(runner, encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": str(root)}
        try:
            proc = subprocess.run(
                [sys.executable, str(root / "test_runner.py")],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                timeout=timeout_s,
                preexec_fn=_limits if resource is not None and hasattr(resource, "RLIMIT_AS") else None,
            )
        except subprocess.TimeoutExpired as exc:
            return ScoreResult(
                0.0,
                False,
                {
                    "stdout": exc.stdout or "",
                    "stderr": exc.stderr or "",
                    "tests": test_lines,
                    "code": code,
                    "error": f"timeout after {timeout_s:.1f}s",
                },
            )
    passed = proc.returncode == 0
    score = 1.0 if passed else 0.0
    return ScoreResult(
        score,
        passed,
        {"stdout": proc.stdout, "stderr": proc.stderr, "tests": test_lines, "code": code},
    )
