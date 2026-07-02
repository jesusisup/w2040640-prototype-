"""Application launcher: starts a fresh back-end (unless told not to) and
opens the desktop GUI.

By default this always stops any process already listening on port 8000
and starts a new back-end, so the API can never keep stale code or data in
memory after an edit (uvicorn runs with reload=False, so a leftover process
would otherwise keep serving outdated routing logic indefinitely).

Run with `--gui` to attach to a separately managed back-end instead of
starting one, e.g. one started by run_backend.py.
"""

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PORT = 8000


def _pids_on_port(port: int) -> List[int]:
    """Return the PIDs of processes listening on the given port. Best
    effort: any failure is treated as "nothing found"."""
    try:
        if sys.platform == "win32":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, timeout=5).stdout
            pids = set()
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[0] == "TCP" and parts[3] == "LISTENING" and parts[-1].isdigit():
                    if parts[1].endswith(f":{port}"):
                        pids.add(int(parts[-1]))
            return list(pids)
        out = subprocess.run(["lsof", "-ti", f":{port}"], capture_output=True, text=True, timeout=5).stdout
        return [int(p) for p in out.split() if p.isdigit()]
    except Exception:
        return []


def _kill_port(port: int) -> None:
    """Terminate any process listening on the given port."""
    pids = _pids_on_port(port)
    if not pids:
        return
    print(f"Stopping leftover back-end on port {port} so the latest code loads...")
    for pid in pids:
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=5)
            else:
                os.kill(pid, 9)
        except Exception:
            pass
    time.sleep(0.5)


def _backend_health() -> Optional[dict]:
    """Query the back-end's health endpoint, or return None if unreachable."""
    from api_client import ApiClient
    return ApiClient().get_health()


def main() -> None:
    """Start a fresh back-end (unless --gui is passed) and launch the GUI."""
    gui_only = "--gui" in sys.argv
    backend_proc = None

    if gui_only:
        info = _backend_health()
        if info is None:
            print(
                "Error: Back-end is not running.\n"
                "Use:  python run.py           (starts everything)\n"
                "Or:   python run_backend.py   then  python run.py --gui",
                file=sys.stderr,
            )
            sys.exit(1)
        from backend.mall_layout import LAYOUT_VERSION

        if info.get("layout_version") != LAYOUT_VERSION:
            print(
                "Error: the running back-end has an outdated layout in memory.\n"
                "Stop it and run:  python run.py   (or restart run_backend.py)",
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        _kill_port(PORT)
        print("Starting back-end...")
        backend_proc = subprocess.Popen([sys.executable, str(ROOT / "run_backend.py")], cwd=ROOT)
        for _ in range(40):
            if _backend_health() is not None:
                print("Back-end ready.")
                break
            time.sleep(0.25)
        else:
            print("Error: Back-end did not start. Run: pip install -r requirements.txt", file=sys.stderr)
            backend_proc.terminate()
            sys.exit(1)

    from api_client import ApiClient
    from gui import run_gui

    run_gui(ApiClient())

    if backend_proc:
        backend_proc.terminate()


if __name__ == "__main__":
    main()
