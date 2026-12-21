"""Run a two-hour, sample-only RTI preview behind a Cloudflare Quick Tunnel."""
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent
STATUS = ROOT / "data" / "sharing.log"


def share():
    exe = shutil.which("cloudflared")
    if not exe:
        raise SystemExit("Install cloudflared before sharing.")
    STATUS.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rti-demo-") as folder:
        os.environ.update(GEMINI_API_KEY="", FLASK_DEBUG="0", SECRET_KEY=secrets.token_hex(32),
                          DATABASE_PATH=str(Path(folder) / "demo.db"), RATELIMIT_STORAGE_URI="memory://")
        from app import app
        from werkzeug.serving import make_server
        from config import Config

        if Config.is_gemini_configured() or app.debug or app.config["DATABASE_PATH"] != os.environ["DATABASE_PATH"]:
            raise SystemExit("Demo isolation failed. No link created.")
        with make_server("127.0.0.1", 0, app, threaded=True) as server:
            local = f"http://127.0.0.1:{server.server_port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            log = Path(folder) / "tunnel.log"
            with log.open("wb") as output:
                proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--protocol", "http2",
                                         "--url", local], stdout=output, stderr=subprocess.STDOUT)
            status = str(proc.pid)
            deadline = time.monotonic() + 7200
            try:
                STATUS.write_text(status)
                print("Starting Cloudflare. Keep this process running.", flush=True)
                link = None
                while time.monotonic() < deadline and STATUS.exists() and STATUS.read_text() == status:
                    if proc.poll() is not None:
                        print(log.read_text(errors="replace")[-1000:], flush=True)
                        raise SystemExit("Tunnel disconnected.")
                    if not link:
                        match = re.search(r"https://[a-z0-9-]+[.]trycloudflare[.]com", log.read_text(errors="replace"))
                        if match:
                            link = match.group()
                            status += "\n" + link
                            STATUS.write_text(status)
                            print("Share this link for up to two hours", link, flush=True)
                            print("Run Stop Sharing.bat or press Ctrl+C here to end sharing.", flush=True)
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=10)
                server.shutdown()
                if STATUS.exists() and STATUS.read_text() == status:
                    STATUS.write_text("Stopped")


if __name__ == "__main__":
    if "--stop" in sys.argv:
        if STATUS.exists():
            STATUS.write_text("Stopped")
    else:
        share()
