#!/usr/bin/env python3
"""Serve the local audit trace viewer and its sample runs."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentware.runner import AuditRunner
from agentware.source import SourceMode
from agentware.store import AuditStore


def demo_traces() -> dict:
    fixtures = ROOT / "fixtures"
    with TemporaryDirectory(prefix="agentware-viewer-") as workspace:
        services = Path(workspace) / "services"
        shutil.copytree(fixtures / "services", services)
        store = AuditStore(Path(workspace) / "demo.db")
        try:
            runner = AuditRunner(fixtures / "catalog.json", services, store)
            baseline = runner.run("demo-baseline")
            control = runner.run("demo-control")
            shutil.copyfile(fixtures / "scenarios" / "admissions-revised.html", services / "admissions-portal.html")
            shutil.copyfile(fixtures / "scenarios" / "library-injection.json", services / "library-hours.json")
            mixed = AuditRunner(
                fixtures / "catalog.json", services, store,
                mode_overrides={"it-status": SourceMode.MISSING},
            ).run("demo-mixed")
        finally:
            store.close()

        rota = fixtures / "holiday-rota"
        holiday_store = AuditStore(Path(workspace) / "holiday.db")
        try:
            AuditRunner(rota / "catalog.json", rota / "baseline", holiday_store).run("holiday-baseline")
            holiday = AuditRunner(rota / "catalog.json", rota / "observed", holiday_store).run("holiday-review")
        finally:
            holiday_store.close()
        holiday["scenario_note"] = (
            "Historical Christmas 2023 examples with simulated updates. Use this to rehearse a review."
        )
    return {"baseline": baseline, "control": control, "mixed": mixed, "holiday": holiday}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    port = parser.parse_args().port

    ui = ROOT / "viewer"
    routes = {
        "/": ("text/html; charset=utf-8", (ui / "index.html").read_bytes()),
        "/styles.css": ("text/css; charset=utf-8", (ui / "styles.css").read_bytes()),
        "/viewer.js": ("text/javascript; charset=utf-8", (ui / "viewer.js").read_bytes()),
        "/demo.json": ("application/json", json.dumps(demo_traces()).encode("utf-8")),
    }

    class ViewerHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            response = routes.get(path)
            if response is None:
                self.send_error(404)
                return
            content_type, body = response
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", port), ViewerHandler) as server:
        print(f"Agentware Audit Console: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
