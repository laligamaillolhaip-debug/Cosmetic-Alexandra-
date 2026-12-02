"""Run mutmut in a disposable copy with the same package names used by FastAPI."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP_EXCLUDES = shutil.ignore_patterns("__pycache__", "*.db", "*.sqlite", "http_cache")


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Directory for mutation logs and results")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if os.name == "nt":
        parser.error("Use a Python environment inside WSL or Linux.")
    if args.workers < 1:
        parser.error("--workers must be positive")

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="yadro-mutmut-") as directory:
        stage = Path(directory)
        shutil.copytree(ROOT / "backend/app", stage / "app", ignore=APP_EXCLUDES)
        shutil.copytree(ROOT / "frontend", stage / "frontend")
        shutil.copytree(ROOT / "tests/backend", stage / "tests/backend", ignore=APP_EXCLUDES)
        shutil.copy2(ROOT / "tests/conftest.py", stage / "tests")
        shutil.copy2(ROOT / "backend/pyproject.toml", stage / "pyproject.toml")
        (stage / "pytest.ini").write_text("[pytest]\npythonpath = .\n", encoding="utf-8")
        command = [sys.executable, "-m", "mutmut"]
        with (out / "mutation-run.txt").open("w", encoding="utf-8") as log:
            subprocess.run(
                [*command, "run", "--max-children", str(args.workers)],
                cwd=stage, stdout=log, stderr=subprocess.STDOUT, check=True,
            )
        with (out / "mutation-results.txt").open("w", encoding="utf-8") as log:
            subprocess.run([*command, "results", "--all", "true"], cwd=stage, stdout=log, check=True)
        subprocess.run([*command, "export-cicd-stats"], cwd=stage, check=True)
        shutil.copy2(stage / "mutants/mutmut-cicd-stats.json", out / "mutation-stats.json")


if __name__ == "__main__":
    run()
