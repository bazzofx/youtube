"""ZenWarriorSounds review board: one column per tracker status. Watch, approve, and update uploadDataTracking.xlsx.

Start it with reviewVideos.bat in the project root, or:  python _tools/reviewUI/server.py [--port 8790] [--no-browser]
That one only listens on this PC (127.0.0.1). For the whole home network, docker/ runs it under gunicorn (wsgi.py)
with a password. Approve = Status ready-to-upload, Move back = ready-for-review.
Uploaded (Done) cards are read-only: only the uploader sets Done and Failed.
New shorts and videos can be made from uploaded pictures and songs (jobs.py); they arrive as ready-for-review.
"""
import argparse
import base64
import hmac
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "_tools"))
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "youtube-upload" / "scripts"))
import uploadDataTracking as tracking  # noqa: E402
import upload  # noqa: E402  (title rules, so the page shows the title YouTube will get)
import jobs  # noqa: E402

THUMBS = Path(tempfile.gettempdir()) / "zenwarrior-review"
CHUNK = 2 * 1024 * 1024
SHEET_LOCK, THUMB_LOCK = threading.Lock(), threading.Lock()
NAME = re.compile(r"^\d+(video|short)\.mp4$", re.I)
ACTIONS = {"approve": (tracking.READY_REVIEW, tracking.READY_UPLOAD),
           "unapprove": (tracking.READY_UPLOAD, tracking.READY_REVIEW),
           "retry": ("failed", tracking.READY_REVIEW)}
_seconds, _archived = {}, {}
PASSWORD = ""                    # set by wsgi.py; empty = no sign-in (only for a page that listens on 127.0.0.1)
NETWORK = False                  # True = also answer on this machine's network address
HOSTS = {"127.0.0.1", "localhost", *filter(None, re.split(r"[,\s]+", os.environ.get("REVIEW_HOSTS", "").lower()))}


def queued_file(name):
    """to-upload path of a queue file name, or None. The name pattern allows no folders."""
    m = NAME.match(name)
    if not m:
        return None
    p = tracking.QUEUE[m.group(1).lower()] / name
    return p if p.is_file() else None


def archived_file(name):
    """Uploaded mp4 of a tracker row (for its thumbnail), or None. Never anything outside the archive folder."""
    p = _archived.get(name)
    if not p or p.suffix.lower() != ".mp4" or not p.is_file():
        return None
    return p if p.resolve().is_relative_to(tracking.ARCHIVE_DIR.resolve()) else None


def seconds_of(path):
    key = (str(path), path.stat().st_mtime)
    if key not in _seconds:
        _seconds[key] = upload.probe(path)[0]
    return _seconds[key]


def youtube_title(path):
    spec = tracking.short_spec(path) if tracking.is_short(path) else None
    if spec:
        return upload.short_title(spec["quote"])
    original = tracking.read_info(path).get("source_name")
    return upload.title_from_filename(Path(original) if original else path, seconds_of(path),
                                      tracking.is_short(path))[0]


def list_items():
    with SHEET_LOCK:
        rows = tracking.rows()
    items, known = [], set()
    for r in rows:
        name = str(r.get(tracking.KEY) or "")
        known.add(name.lower())
        status = tracking.norm_status(r.get("Status"))
        if status not in (tracking.READY_REVIEW, tracking.READY_UPLOAD, "done", "failed"):
            continue
        done = status == "done"
        if done:
            _archived[name] = tracking.PROJECT_ROOT / tracking.from_sheet(r.get("File Path"))
        path = None if done else queued_file(name)
        title = r.get("YouTube Title") or ""
        if path:
            try:
                title = youtube_title(path)
            except OSError:      # the uploader moved it just now
                path = None
        items.append({
            "file": name, "status": status, "format": r.get("Format") or "",
            "kind": "short" if (r.get("Format") or "").lower() == "short" else "video",
            "number": int(tracking.video_number(name) or 0), "created": str(r.get("Created") or ""),
            "quote": r.get("Quote") or "", "music": r.get("Music Titles") or "",
            "source": r.get("Source") or "", "title": title, "missing": path is None and not done,
            "url": r.get("YouTube URL") or "", "privacy": r.get("Privacy") or "",
            "uploaded": str(r.get("Uploaded At") or ""), "error": str(r.get("Error") or ""),
        })
    items.sort(key=lambda i: (i["kind"], i["number"]))
    untracked = [m.name for q in tracking.QUEUE.values() if q.is_dir() for m in q.glob("*.mp4")
                 if m.name.lower() not in known]
    return {"items": items, "untracked": sorted(untracked)}


def track_missing():
    """Add queue files that the tracker doesn't have yet (Excel had it open), as ready-for-review."""
    names = list_items()["untracked"]
    with SHEET_LOCK:
        for name in names:
            path = queued_file(name)
            if path:
                tracking.log_created(path)
    return names


def thumb(path, name=None, seek=("-ss", "3")):
    out = THUMBS / f"{name or path.stem}_{int(path.stat().st_mtime)}_540.jpg"
    with THUMB_LOCK:     # one ffmpeg at a time
        if not out.is_file():
            THUMBS.mkdir(parents=True, exist_ok=True)
            ff = ROOT / "ffmpeg" / "bin" / "ffmpeg.exe"
            tmp = out.with_suffix(".tmp.jpg")
            subprocess.run([str(ff) if ff.is_file() else "ffmpeg", "-v", "error", "-y", *seek, "-i", str(path),
                            "-frames:v", "1", "-vf", "scale=540:-2", str(tmp)], check=True, timeout=30)
            tmp.replace(out)
    return out.read_bytes()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", cache="no-store"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if code == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="Zen Warrior Sounds", charset="UTF-8"')
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Refuse other websites: approving can lead to a public upload. A website can point its own name at this
        machine, so a name must be listed in REVIEW_HOSTS; a plain IP address can't be faked that way."""
        host = self.headers.get("Host") or ""
        try:
            name = urlparse("//" + host).hostname or ""
        except ValueError:
            return False
        if name not in HOSTS:
            try:
                ipaddress.ip_address(name)
            except ValueError:
                return False
            if not NETWORK:
                return False
        origin = self.headers.get("Origin")
        return not origin or urlparse(origin).netloc == host

    def signed_in(self):
        if not PASSWORD:
            return True
        kind, _, value = (self.headers.get("Authorization") or "").partition(" ")
        try:
            given = base64.b64decode(value).decode("utf-8").partition(":")[2] if kind.lower() == "basic" else ""
        except ValueError:
            given = ""
        if hmac.compare_digest(given.encode(), PASSWORD.encode()):
            return True
        if given:
            time.sleep(1)      # makes guessing slow
        return False

    def do_GET(self):
        self.guard(self.get)

    def do_POST(self):
        self.guard(self.post)

    def guard(self, fn):
        try:
            if not self.local():
                self.close_connection = True
                return self.send(403, {"error": "This address is not allowed. Open the page by its IP address, or add the name to REVIEW_HOSTS."})
            if not self.signed_in():
                self.close_connection = True
                return self.send(401, {"error": "Sign in to use this page."})
            fn()
        except (ConnectionError, TimeoutError):
            self.close_connection = True      # the browser seeked or closed the tab
        except Exception as e:
            print(f"{self.path}: {type(e).__name__}: {e}", file=sys.stderr)
            self.close_connection = True
            try:
                self.send(500, {"error": str(e)})
            except OSError:
                pass

    def get(self):
        path = unquote(urlparse(self.path).path)
        if path == "/":
            return self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/items":
            return self.send(200, list_items())
        if path == "/api/jobs":
            return self.send(200, {"jobs": jobs.listing()})
        if m := re.match(r"^/jobthumb/([a-f0-9]{12})$", path):
            pic = jobs.picture(m.group(1))
            return self.send(200, thumb(pic, m.group(1), ()), "image/jpeg") if pic else self.send(404, {"error": "Not found"})
        m = re.match(r"^/(media|thumb)/([^/\\]+)$", path)
        f = queued_file(m.group(2)) if m else None
        if m and not f and m.group(1) == "thumb":
            f = archived_file(m.group(2))
        if not f:
            return self.send(404, {"error": "Not found"})
        if m.group(1) == "thumb":
            return self.send(200, thumb(f), "image/jpeg", "max-age=3600")
        self.media(f)

    def media(self, f):
        """Answer with short ranges and close the file at once, so the uploader can move it while it is on screen."""
        size = f.stat().st_size
        m = re.match(r"^bytes=(\d*)-(\d*)$", self.headers.get("Range") or "bytes=0-")
        if not m or not (m.group(1) or m.group(2)):
            start, end = 0, size - 1
        elif m.group(1):
            start, end = int(m.group(1)), int(m.group(2) or size - 1)
        else:
            start, end = max(0, size - int(m.group(2))), size - 1
        end = min(end, size - 1, start + CHUNK - 1)
        if start >= size or end < start:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        with open(f, "rb") as fh:
            fh.seek(start)
            data = fh.read(end - start + 1)
        self.send_response(206)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{start + len(data) - 1}/{size}")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def post(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/upload":
                return self.upload()
            if path in ("/api/create", "/api/job", "/api/track"):
                return self.make(path)
        except jobs.Refused as e:
            self.close_connection = True      # part of an upload may still be unread
            return self.send(409, {"error": str(e)})
        except RuntimeError as e:
            return self.send(423, {"error": str(e)})
        self.status()

    def upload(self):
        q = parse_qs(urlparse(self.path).query)
        name = jobs.receive(q.get("job", [""])[0], q.get("name", [""])[0],
                            int(self.headers.get("Content-Length") or 0), self.rfile)
        self.send(200, {"name": name})

    def make(self, path):
        body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000))
        try:
            req = json.loads(body) if (self.headers.get("Content-Type") or "").startswith("application/json") else None
        except ValueError:
            req = None
        if not isinstance(req, dict):
            return self.send(400, {"error": "Bad request"})
        if path == "/api/track":
            return self.send(200, {"added": track_missing()})
        if path == "/api/create":
            jobs.create(str(req.get("id")), req.get("kind"), req.get("title") or "", req.get("length"))
        elif req.get("action") in ("retry", "remove"):
            jobs.act(str(req.get("id")), req["action"])
        else:
            return self.send(400, {"error": "Bad request"})
        self.send(200, {"jobs": jobs.listing()})

    def status(self):
        body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000))
        if self.path != "/api/status" or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send(400, {"error": "Bad request"})
        try:
            req = json.loads(body)
            name, (expect, new) = str(req["file"]), ACTIONS[req["action"]]
        except (ValueError, KeyError, TypeError):
            return self.send(400, {"error": "Bad request"})
        if new == tracking.READY_UPLOAD and not queued_file(name):
            return self.send(409, {"error": f"{name} is no longer in the to-upload folder."})
        try:
            with SHEET_LOCK:
                tracking.set_status(name, new, expect)
        except tracking.StatusConflict as e:
            return self.send(409, {"error": str(e)})
        except RuntimeError as e:
            return self.send(423, {"error": str(e)})
        print(f"{name}: {expect} -> {new}")
        self.send(200, {"file": name, "status": new})


class Server(ThreadingHTTPServer):
    allow_reuse_address = False      # on Windows, reuse would let two copies share the port
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser(description="Review page for the to-upload queue")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    try:
        server = Server(("127.0.0.1", args.port), Handler)
    except OSError:
        try:
            ours = b"Zen Warrior Sounds review" in urllib.request.urlopen(url, timeout=3).read()
        except OSError:
            ours = False
        if not ours:
            sys.exit(f"Port {args.port} is used by another program. Try: python _tools/reviewUI/server.py --port 8792")
        print(f"The review page is already running: {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return
    try:
        jobs.claim()
    except RuntimeError as e:
        sys.exit(str(e))
    jobs.start()
    print(f"Review page: {url}\nKeep this window open while you review or while a video is being made. Close it to stop.", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
