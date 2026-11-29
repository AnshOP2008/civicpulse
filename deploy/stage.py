"""Stage a clean snapshot of the committed code (git HEAD) for the Hugging Face Space.

    python deploy/stage.py <out_dir>

Only committed files are used (never .env, .secret, app.db, uploads or the git-ignored router weights).
Tests, local tooling and notes are left out; deploy/Dockerfile and deploy/README.space.md become the Space's
Dockerfile and README.md.
"""
import io
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DROP = ("services/api/tests/", ".claude/", "docs/", "scripts/", "RUNNING.md", "EXISTING_WORK/", "MASTER_PROMPT.md")
FORBIDDEN = re.compile(r"\.env$|\.secret$|app\.db|\.sqlite3$|/uploads/|model\.safetensors$")
# Leftover old product name in two download file names; the deployed build uses the placeholder brand.
RENAMES = {}   # old names were removed from the source itself


def main(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    tar = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        members = [m for m in t.getmembers() if not (m.name.startswith(DROP) or f"{m.name}/".startswith(DROP))]
        bad = [m.name for m in members if FORBIDDEN.search(m.name)]
        if bad:
            sys.exit(f"refusing to stage: {bad}")
        t.extractall(out, members=members, filter="data")
    for rel, (a, b) in RENAMES.items():
        p = out / rel
        p.write_text(p.read_text(encoding="utf-8").replace(a, b), encoding="utf-8")
    (out / "deploy").mkdir(exist_ok=True)
    for f in ("serve.py", "start.sh"):
        shutil.copy2(ROOT / "deploy" / f, out / "deploy" / f)
    shutil.copy2(ROOT / "deploy" / "Dockerfile", out / "Dockerfile")
    shutil.copy2(ROOT / "deploy" / "README.space.md", out / "README.md")
    (out / ".dockerignore").write_text("node_modules\n**/node_modules\napps/web/dist\n**/__pycache__\n", encoding="utf-8")
    print(f"staged {sum(1 for _ in out.rglob('*') if _.is_file())} files in {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
