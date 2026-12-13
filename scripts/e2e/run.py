"""Start backend + built frontend as children, run the browser test, then stop exactly those children."""
import os, shutil, subprocess, sys, tempfile, time, urllib.request

"""Browser test of the dashboard. Starts the backend (throwaway SQLite, all mocks, no alerts sent) and the built
frontend (run `pnpm build` first), drives them with Playwright, then stops only its own child processes.
    python scripts/e2e/run.py            # screenshots land in data/e2e/
"""
root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
scratch = os.path.join(root, "data", "e2e")
shots = os.path.join(scratch, "shots")
os.makedirs(shots, exist_ok=True)

db = os.path.join(tempfile.mkdtemp(), "e2e.db").replace("\\", "/")
env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}", "MOCK_VOICE": "1", "MOCK_LLM": "1", "MOCK_NOTIFY": "1",
       "CORS_ORIGINS": "http://localhost:3000", "PYTHONIOENCODING": "utf-8"}
procs = []


def start(cmd, cwd):
    log = open(os.path.join(scratch, f"server{len(procs)}.log"), "wb")  # files, not pipes: a full pipe blocks the server
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)
    procs.append(p)
    return p


def wait(url, tries=60):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except Exception:
            time.sleep(0.5)
    return False


def stop():
    for p in procs:  # kill each child's own process tree only
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)


# The retrain step really trains and may promote a model: snapshot the ML state and put it back afterwards.
ml_backup = os.path.join(scratch, "ml_backup")
shutil.rmtree(ml_backup, ignore_errors=True)
for name in ("models", "results"):
    if os.path.isdir(os.path.join(root, "ml", name)):
        shutil.copytree(os.path.join(root, "ml", name), os.path.join(ml_backup, name))
corr = os.path.join(root, "ml", "data", "corrections.jsonl")
corr_existed = os.path.exists(corr)
if corr_existed:
    shutil.copy(corr, os.path.join(ml_backup, "corrections.jsonl"))


def restore_ml():
    for name in ("models", "results"):
        if os.path.isdir(os.path.join(ml_backup, name)):
            shutil.rmtree(os.path.join(root, "ml", name), ignore_errors=True)
            shutil.copytree(os.path.join(ml_backup, name), os.path.join(root, "ml", name))
    if corr_existed:
        shutil.copy(os.path.join(ml_backup, "corrections.jsonl"), corr)
    elif os.path.exists(corr):
        os.remove(corr)


try:
    start([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", "8000"], root)
    start(["node", "node_modules/next/dist/bin/next", "start", "-p", "3000"], root)
    assert wait("http://127.0.0.1:8000/health"), "backend did not start"
    assert wait("http://localhost:3000/dashboard"), "frontend did not start"
    r = subprocess.run(["node", os.path.join(root, "scripts", "e2e", "dashboard.mjs"), shots], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", timeout=1200)
    print(r.stdout[-4000:], r.stderr[-1500:])
finally:
    stop()
    restore_ml()
