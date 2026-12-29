"""The review page under gunicorn, for the container in docker/. Same code as server.py; only the plumbing differs.

Must run as ONE worker with threads: the list of videos being made lives in memory.
REVIEW_PASSWORD is required. "off" means no sign-in: then anyone on the network can approve public uploads.
"""
import http.client
import io
import os
import sys

import server
from server import jobs


def halt(why):
    """Exit code 3 stops gunicorn; with any other code it would start the worker again and again."""
    print("REVIEW PAGE NOT STARTED: " + why, file=sys.stderr, flush=True)
    sys.exit(3)


server.PASSWORD = os.environ.get("REVIEW_PASSWORD", "").strip()
server.NETWORK = True
if not server.PASSWORD:
    halt("Set REVIEW_PASSWORD (docker/.env) before starting the review page on the network.")
if server.PASSWORD.lower() == "off":
    server.PASSWORD = ""
elif len(server.PASSWORD) < 10:
    halt("REVIEW_PASSWORD is too short. Use at least 10 characters.")
if not server.tracking.SHEET_FILE.is_file():
    halt(f"{server.tracking.SHEET_FILE} not found. The project folder is not mounted; check docker/.env.")


class Request(server.Handler):
    """Handler fed from a WSGI request instead of a socket. Every answer is small (video comes in 2 MB pieces)."""

    def __init__(self, env):      # deliberately not calling the base class, which would read a socket
        self.headers = http.client.HTTPMessage()
        for k, v in env.items():
            if k.startswith("HTTP_"):
                self.headers[k[5:].replace("_", "-").title()] = v
        for k in ("CONTENT_TYPE", "CONTENT_LENGTH"):
            if env.get(k):
                self.headers[k.replace("_", "-").title()] = env[k]
        self.command = env["REQUEST_METHOD"]
        self.path = env.get("RAW_URI") or env["PATH_INFO"]
        self.rfile, self.wfile = env["wsgi.input"], io.BytesIO()
        self.close_connection, self.code, self.out = False, 500, []

    def send_response(self, code, message=None):
        self.code, self.out, self.wfile = code, [], io.BytesIO()

    def send_header(self, name, value):
        self.out.append((name, str(value)))

    def end_headers(self):
        pass


def app(env, start_response):
    if env["REQUEST_METHOD"] == "GET" and env["PATH_INFO"] == "/health":
        start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", "2")])
        return [b"ok"]
    r = Request(env)
    if r.command == "GET":
        r.do_GET()
    elif r.command == "POST":
        r.do_POST()
    else:
        r.send(405, {"error": "Not supported"})
    if r.close_connection:
        r.out.append(("Connection", "close"))
    start_response(f"{r.code} {http.client.responses.get(r.code, '')}", r.out)
    return [r.wfile.getvalue()]


try:
    jobs.claim(wait=75)      # a container that was killed leaves its claim for up to a minute
except (RuntimeError, OSError) as e:
    halt(str(e))
jobs.start()
