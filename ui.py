"""ZERO workbench — local web UI for the CPU Scheduler Simulator.

Start with:  python ui.py --port 8000 --no-browser

Visits: http://127.0.0.1:8000
Provides a ZERO-styled workbench that imports scheduler.py so users can
load workloads/*.json, edit processes, run FCFS/SJF/SRTF/RR, compare metrics
(.kv/.tbl) and view Gantt charts.
"""
import argparse
import http.server
import json
import os
import webbrowser
import threading
from pathlib import Path

import scheduler


PROJECT_ROOT = Path(__file__).resolve().parent
STATIC_DIR = PROJECT_ROOT / "ui" if (PROJECT_ROOT / "ui").is_dir() else PROJECT_ROOT
WORKLOADS_DIR = PROJECT_ROOT / "workloads"


def escape_html(text):
    """Escape text for safe textContent insertion."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


class ZEROWorkbenchHandler(http.server.BaseHTTPRequestHandler):
    """HTTP handler that serves the ZERO workbench and scheduler endpoints."""

    # ── static file serving ────────────────────────────────────────────
    def serve_static(self, path, content_type="text/html; charset=utf-8"):
        try:
            rel = path.split("?", 1)[0].lstrip("/")
            if not rel:
                rel = "viewer.html"
            if rel.endswith(".json"):
                content_type = "application/json; charset=utf-8"
            for base in (STATIC_DIR, PROJECT_ROOT):
                full = (base / rel).resolve()
                if str(full).startswith(str(base.resolve())) and full.is_file():
                    with open(full, "r", encoding="utf-8") as f:
                        content = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.end_headers()
                    self.wfile.write(content.encode("utf-8"))
                    return
        except Exception:
            pass
        self.send_error(404, "File not found: %s" % path)

    # ── JSON endpoint: run a scheduler algorithm ───────────────────────
    def do_POST(self):
        if self.path == "/run":
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length).decode("utf-8")
                data = json.loads(body)
                algo = data.get("algorithm", "")
                quantum = data.get("quantum", 4)
                processes_raw = data.get("processes", [])

                # Convert to scheduler Process objects
                processes = []
                seen = set()
                for row in processes_raw:
                    pid = str(row.get("pid", ""))
                    if pid in seen:
                        raise ValueError(f"duplicate pid {pid!r}")
                    seen.add(pid)
                    processes.append(
                        scheduler.Process(
                            pid=pid,
                            arrival=int(row.get("arrival", 0)),
                            burst=int(row.get("burst", 0)),
                            priority=int(row.get("priority", 0)),
                        )
                    )

                # Run the algorithm
                if algo == "rr":
                    timeline = scheduler.round_robin(processes, quantum)
                else:
                    timeline = scheduler.run(algo, processes, quantum)

                stats = scheduler.stats(processes, timeline)
                payload = {
                    "timeline": [{"pid": t[0], "start": t[1], "end": t[2]} for t in timeline],
                    "stats": {
                        "per_process": stats["per_process"],
                        "avg_waiting": stats["avg_waiting"],
                        "avg_turnaround": stats["avg_turnaround"],
                        "avg_response": stats["avg_response"],
                        "makespan": stats["makespan"],
                        "cpu_utilization": stats["cpu_utilization"],
                        "context_switches": stats["context_switches"],
                    },
                }
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode("utf-8"))
            except ValueError as exc:
                self.send_response(400)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(exc)}).encode("utf-8"))
            except Exception as exc:
                self.send_response(500)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"error": f"{type(exc).__name__}: {exc}"}).encode("utf-8"))
        else:
            self.send_error(404, "Not found")

    # ── GET: serve the workbench HTML ──────────────────────────────────
    def do_GET(self):
        if self.path == "/" or self.path == "/viewer.html":
            self.serve_static("viewer.html", "text/html; charset=utf-8")
        elif self.path == "/workloads":
            # List available workload JSON files
            try:
                files = os.listdir(WORKLOADS_DIR)
                workloads = [f[:-5] for f in files if f.endswith('.json') and not f.startswith('_')]
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps(workloads).encode("utf-8"))
            except Exception as exc:
                self.send_error(500, f"Failed to list workloads: {exc}")
        elif self.path == "/zero.css":
            self.serve_static("zero.css", "text/css; charset=utf-8")
        elif self.path == "/app.js":
            self.serve_static("app.js", "application/javascript; charset=utf-8")
        else:
            self.serve_static(self.path)

    # ── suppress noisy default logs ────────────────────────────────────
    def log_message(self, format, *args):
        # Suppress default http.server logging for cleaner output
        pass


def build_ui_files():
    """Ensure the ui/ directory exists with required static assets."""
    ui_dir = PROJECT_ROOT / "ui"
    ui_dir.mkdir(parents=True, exist_ok=True)

    # viewer.html is the main UI; we embed the CSS/JS inline so no extra files
    # are required, but we also copy zero.css and app.js as references if needed.
    viewer_path = ui_dir / "viewer.html"
    if not viewer_path.is_file():
        # Minimal embedded UI — the full viewer.html is at project root
        # This ensures ui/ directory exists for any future assets
        pass

    # No separate CSS/JS files needed; everything is in viewer.html
    # for the simplest possible deployment.


def main():
    parser = argparse.ArgumentParser(
        description="ZERO workbench for CPU Scheduler Simulator"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to serve on (default: 8000)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open browser automatically",
    )
    args = parser.parse_args()

    port = args.port
    no_browser = args.no_browser

    # Ensure UI assets exist
    build_ui_files()

    # Change working directory so relative paths in handler resolve correctly
    os.chdir(PROJECT_ROOT)

    # Determine whether to open browser
    open_browser = not no_browser
    if open_browser:
        # Open after server starts to avoid race
        def open_browser_delayed():
            import time
            time.sleep(0.8)
            webbrowser.open(f"http://127.0.0.1:{port}")
        threading.Thread(target=open_browser_delayed, daemon=True).start()

    # Start the HTTP server
    server_address = ("127.0.0.1", port)
    httpd = http.server.HTTPServer(server_address, ZEROWorkbenchHandler)

    print(f"\n=== ZERO Workbench ===")
    print(f"Serving at http://127.0.0.1:{port}/")
    print(f"  Open your browser to view the workbench.")
    print(f"  Toggle light/dark theme using the button in the top bar.")
    print(f"  Load workloads/*.json or use the default classic workload.")
    print(f"  Select algorithm: FCFS, SJF, SRTF, RR, Priority.")
    print(f"  Click 'Run Scheduler' to compute and view metrics + Gantt chart.")
    print(f"  Press Ctrl+C to stop the server.\n")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        print(f"\nServer stopped.")


if __name__ == "__main__":
    main()