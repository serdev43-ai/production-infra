"""Numbers about containers for Prometheus, straight from the Docker API.

cAdvisor does not recognise containers when Docker keeps images in containerd, the default of new installations.
Besides, it does not know health checks, and they are the first thing to look at.
"""

import http.client
import json
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROJECT = re.compile(r"(?P<app>.+)-(?P<part>blue|green|jobs|data)")
PLATFORM = {"platform", "production-infra"}
HELP = {
    "container_running": "gauge",
    "container_healthy": "gauge",
    "container_restarts": "gauge",
    "container_out_of_memory": "gauge",
    "container_started_seconds": "gauge",
    "container_memory_bytes": "gauge",
    "container_memory_limit_bytes": "gauge",
    "container_cpu_seconds_total": "counter",
}


class Docker(http.client.HTTPConnection):
    def __init__(self):
        super().__init__("docker", timeout=10)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect("/var/run/docker.sock")


def ask(path):
    connection = Docker()
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        body = response.read()
        return json.loads(body) if response.status == 200 else None
    finally:
        connection.close()


def labels(container):
    """Only containers of this infrastructure. One-off runs of "ops" and one-shot services are not interesting."""
    own = container.get("Labels") or {}
    project = own.get("com.docker.compose.project", "")
    if own.get("com.docker.compose.oneoff") == "True":
        return None
    match = PROJECT.fullmatch(project)
    if match:
        app, part = match["app"], match["part"]
    elif project in PLATFORM:
        app, part = "platform", "platform"
    else:
        return None
    return {"app": app, "part": part, "service": own.get("com.docker.compose.service", ""), "container": container["Names"][0].lstrip("/")}


def measure(container):
    label = labels(container)
    details = label and ask(f"/containers/{container['Id']}/json")
    if not details or details["HostConfig"]["RestartPolicy"]["Name"] in ("", "no"):
        return label, {}
    state = details["State"]
    values = {
        "container_running": int(state["Running"] and not state["Restarting"]),
        "container_restarts": details["RestartCount"],
        "container_out_of_memory": int(state["OOMKilled"]),
    }
    if "Health" in state:
        values["container_healthy"] = int(state["Health"]["Status"] != "unhealthy")
    if state["Running"]:
        values["container_started_seconds"] = datetime.fromisoformat(state["StartedAt"]).timestamp()
        stats = ask(f"/containers/{container['Id']}/stats?stream=false&one-shot=true") or {}
        memory = stats.get("memory_stats", {})
        if "usage" in memory:
            # The same number as in "docker stats": the file cache can be freed at any moment.
            values["container_memory_bytes"] = memory["usage"] - memory.get("stats", {}).get("inactive_file", 0)
            values["container_memory_limit_bytes"] = memory["limit"]
            values["container_cpu_seconds_total"] = stats["cpu_stats"]["cpu_usage"]["total_usage"] / 1e9
    return label, values


def render(measured):
    lines = []
    for name, kind in HELP.items():
        lines.append(f"# TYPE {name} {kind}")
        for label, values in measured:
            if name in values:
                text = ",".join(f'{key}="{value}"' for key, value in label.items())
                lines.append(f"{name}{{{text}}} {values[name]:.3f}")
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            return self.send_error(404)
        with ThreadPoolExecutor(8) as pool:
            body = render(list(pool.map(measure, ask("/containers/json?all=true") or []))).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("", 8000), Handler).serve_forever()
