"""Create PROMEUS_COMPLETE.zip (root folder PROMEUS/) without caches, node_modules, virtualenvs, build output, databases or secrets.
    python scripts/package_zip.py [output_dir]"""
import os
import stat
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent) / "PROMEUS_COMPLETE.zip"
EXCLUDE_DIRS = {".venv", "venv", "node_modules", "dist", "__pycache__", ".pytest_cache", ".git", ".idea", ".vscode", ".mypy_cache"}
EXCLUDE_SUFFIX = (".pyc", ".pyo", ".log", ".pid", ".db", ".db-shm", ".db-wal", ".sqlite")
EXCLUDE_NAMES = {".env", ".DS_Store", "Thumbs.db"}
EXECUTABLE = (".sh",)


def included(rel: Path) -> bool:
    if any(p in EXCLUDE_DIRS for p in rel.parts) or rel.name in EXCLUDE_NAMES or rel.name.endswith(EXCLUDE_SUFFIX):
        return False
    return not (rel.parts[:1] == ("data",) and rel.name != ".gitkeep")


def main() -> None:
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and included(p.relative_to(ROOT)))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            info = zipfile.ZipInfo.from_file(p, f"PROMEUS/{rel}")
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if rel.endswith(EXECUTABLE) else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            z.writestr(info, p.read_bytes())
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB, {len(files)} files)")


if __name__ == "__main__":
    main()
