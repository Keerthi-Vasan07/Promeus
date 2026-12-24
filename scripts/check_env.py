"""Environment / dependency checker with actionable messages.   python scripts/check_env.py [--quick]"""
import importlib
import json
import os
import shutil
import socket
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
results = []


def rec(level, name, msg, fix=""):
    results.append((level, name, msg, fix))
    print(f"[{level:<4}] {name:<26} {msg}" + (f"\n         -> {fix}" if fix and level != "OK" else ""))


def port_free(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) != 0


def main() -> int:
    quick = "--quick" in sys.argv
    v = sys.version_info
    rec("OK" if v >= (3, 10) else "FAIL", "Python", f"{v.major}.{v.minor}.{v.micro}", "Install Python 3.10+ from https://www.python.org/downloads/ (tick 'Add to PATH').")
    for mod, req in [("fastapi", 1), ("uvicorn", 1), ("sqlalchemy", 1), ("alembic", 1), ("pydantic", 1), ("numpy", 1), ("scipy", 1), ("httpx", 1), ("websockets", 1),
                     ("faiss", 0), ("sentence_transformers", 0)]:
        try:
            m = importlib.import_module(mod)
            rec("OK", f"python:{mod}", getattr(m, "__version__", "installed"))
        except Exception:
            lvl = "FAIL" if req else "WARN"
            fix = "pip install -r requirements.txt" if req else ("pip install -r requirements-ml.txt  (semantic embeddings; the lexical fallback is used otherwise)" if mod == "sentence_transformers" else "pip install faiss-cpu  (NumPy search is used otherwise)")
            rec(lvl, f"python:{mod}", "missing", fix)
    node, npm = shutil.which("node"), shutil.which("npm")
    rec("OK" if node else "FAIL", "Node.js", node or "not found", "Install Node.js 18+ LTS from https://nodejs.org/")
    rec("OK" if npm else "FAIL", "npm", npm or "not found")
    rec("OK" if (ROOT / "frontend" / "node_modules").exists() else "WARN", "frontend dependencies", "installed" if (ROOT / "frontend" / "node_modules").exists() else "not installed", "run setup (npm install in frontend/)")
    rec("OK" if (ROOT / "ml/exported_models/edge_model_int8.npz").exists() else "WARN", "edge model artifact", "present" if (ROOT / "ml/exported_models/edge_model_int8.npz").exists() else "missing (will be trained on first start)", "python -m ml.training.train_numpy")
    try:
        from backend.config import get_settings
        st = get_settings()
        from backend.database.session import Database
        Database(st.database_url).ping()
        rec("OK", "database", st.database_url.split("@")[-1])
    except ModuleNotFoundError as exc:
        rec("FAIL", "database", f"driver missing: {exc}", "pip install -r requirements-postgres.txt")
    except Exception as exc:
        hint = "Start PostgreSQL: set POSTGRES_PASSWORD in .env, then `docker compose up -d postgres` - or use the default SQLite URL." if "postgres" in str(os.getenv("DATABASE_URL", "")) else "Check DATABASE_URL in .env"
        rec("FAIL", "database", f"{type(exc).__name__}: {str(exc)[:80]}", hint)
    if not quick:
        for p in (8000, 5173):
            rec("OK" if port_free(p) else "WARN", f"port {p}", "free" if port_free(p) else "in use", "stop the other process or run stop.bat")
    try:
        from backend.config import get_settings
        st = get_settings()
        if st.feedback_backend == "offline_demo":
            rec("WARN", "feedback analysis", "offline_demo analyzer (keyword rules, not an LLM)", "set FEEDBACK_BACKEND=ollama for real analysis")
        else:
            with urllib.request.urlopen(st.ollama_base_url.rstrip("/") + "/api/tags", timeout=2) as r:
                names = [m["name"] for m in json.load(r).get("models", [])]
            ok = st.feedback_model in names
            rec("OK" if ok else "WARN", "Ollama", f"running; model {st.feedback_model} {'present' if ok else 'NOT pulled'}", f"ollama pull {st.feedback_model}")
    except Exception:
        rec("WARN", "Ollama", "not reachable (feedback analysis will stay pending; everything else works)", "Install from https://ollama.com/download, start it, then: ollama pull qwen3:4b")
    fails = sum(1 for r in results if r[0] == "FAIL")
    print(f"\n{len(results) - fails} checks ok/warn, {fails} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
