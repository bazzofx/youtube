"""Videos and shorts made from files uploaded on the review page.

Each job has its own folder webUploads\\<id>\\ (never dropOff\\, which the skills and scheduled runs use):
  the uploaded files, job.json, log.txt, and run\\ (the copy handed to the builder, which moves its inputs away).
One job runs at a time, with the same builders the skills use:
  short -> .claude/skills/short-create/scripts/make_short.py --dropoff webUploads/<id>/run
  video -> .claude/skills/video-create/scripts/run.ps1 -DropOff webUploads/<id>/run [-Loop]
Both queue the mp4 in to-upload\\ and add its tracker row as ready-for-review. The folder is removed when that worked.
"""
import atexit
import json
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

import uploadDataTracking as tracking

ROOT = tracking.PROJECT_ROOT
UPLOADS = ROOT / "webUploads"
STILL = {".png", ".jpg", ".jpeg", ".webp"}
MOVING = {".gif", ".mp4"}
AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
MAX_BYTES = 4 * 1024 ** 3
CROSSFADE, HOUR = 3, 3600
JOB_ID = re.compile(r"^[a-f0-9]{12}$")
QUIET = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
BUILD = QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0      # the PC stays usable

_jobs, _lock, _queue = {}, threading.RLock(), queue.Queue()


class Refused(Exception):
    """Something the user can fix; the text is shown on the page."""


def folder(job_id):
    if not JOB_ID.match(str(job_id)):
        raise Refused("That upload is not valid. Reload the page and try again.")
    return UPLOADS / job_id


def plain(text):
    """ASCII without the characters that PowerShell or a .bat file would change ([ ] % ! & ...)."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 _.,()'-]", " ", text)).strip(" .")


def clean_name(name):
    p = Path(str(name).replace("\\", "/").split("/")[-1])
    ext = p.suffix.lower()
    if ext not in STILL | MOVING | AUDIO:
        raise Refused(f"{p.name}: this file type can't be used. Use PNG, JPG, WEBP, GIF or MP4 for the picture, "
                      "and MP3, WAV, M4A, AAC, OGG or FLAC for music.")
    return (plain(p.stem)[:80].strip(" .") or "file") + ext


def files_in(d):
    fs = sorted((p for p in d.iterdir() if p.is_file()), key=lambda p: p.name.lower()) if d.is_dir() else []
    return [p for p in fs if p.suffix in STILL | MOVING], [p for p in fs if p.suffix in AUDIO]


def receive(job_id, name, size, stream):
    """Save one uploaded file. Returns the name it was given."""
    d = folder(job_id)
    if job_id in _jobs:
        raise Refused("This upload is already being made.")
    name = clean_name(name)
    if not 0 < size <= MAX_BYTES:
        raise Refused(f"{name} is empty or larger than 4 GB.")
    if shutil.disk_usage(ROOT).free < size * 3 + 5 * 1024 ** 3:
        raise Refused("There isn't enough free space on this drive.")
    d.mkdir(parents=True, exist_ok=True)
    dest, n = d / name, 2
    while dest.exists():
        dest, n = d / f"{Path(name).stem} {n}{Path(name).suffix}", n + 1
    part = dest.with_name(dest.name + ".part")
    left = size
    try:
        with open(part, "wb") as fh:
            while left:
                data = stream.read(min(left, 1024 * 1024))
                if not data:
                    raise ConnectionError("upload stopped")
                fh.write(data)
                left -= len(data)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
    return dest.name


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json",
                        str(path)], capture_output=True, text=True, creationflags=QUIET, timeout=60)
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        d = {}
    try:
        seconds = float(d.get("format", {}).get("duration") or 0)
    except ValueError:
        seconds = 0.0
    return {s.get("codec_type") for s in d.get("streams", [])}, seconds


def readable(path, stream):
    """True when ffmpeg can decode the first frames. (ffprobe trusts the file name, and a builder would
    loop an unreadable picture forever.)"""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{stream}:0", "-frames", "1", "-f", "null", "-"],
                       capture_output=True, stdin=subprocess.DEVNULL, creationflags=QUIET, timeout=60)
    return r.returncode == 0


def check(d, kind, title, length):
    """Refuse what the builders can't finish, before anything is queued. Returns the planned seconds."""
    pictures, songs = files_in(d)
    if len(pictures) != 1:
        raise Refused("Add one picture." if not pictures else "Use one picture at a time.")
    pic = pictures[0]
    if not readable(pic, "v"):
        raise Refused(f"{pic.name} can't be read as a picture. Export it again and retry.")
    lengths = []
    for s in songs:
        kinds, seconds = probe(s)
        if "audio" not in kinds or seconds <= 0 or not readable(s, "a"):
            raise Refused(f"{s.name} can't be read as music. Export it again and retry.")
        lengths.append(seconds)
    if kind == "short":
        if pic.suffix not in STILL:
            raise Refused("A short needs a still picture (PNG, JPG or WEBP).")
        if len(songs) > 1:
            raise Refused("A short uses one song. Remove the others.")
        return 55
    if not songs:
        raise Refused("A long video needs at least one song.")
    if not re.search(r"[A-Za-z0-9]", plain(title)):
        raise Refused("Give the video a title with letters or numbers.")
    natural = sum(lengths) - CROSSFADE * (len(songs) - 1)
    if min(lengths) <= 2 * CROSSFADE:
        raise Refused(f"Songs need to be longer than {2 * CROSSFADE} seconds.")
    # The builder starts ffmpeg from a .bat file, and Windows allows 8191 characters on one line.
    plays, total, chars = 0, 0.0, 1200
    while total < HOUR if length == "hour" else plays < len(songs):
        s = songs[plays % len(songs)]
        total += lengths[plays % len(songs)] - (CROSSFADE if plays else 0)
        chars += len(str(ROOT)) + len(s.name) + 140
        plays += 1
        if chars > 8000:
            raise Refused(f"These songs would have to play {'more than ' + str(plays)} times to fill the video, "
                          "which is more than the builder can join. Add longer songs, or more of them." if length == "hour"
                          else "That is more songs than the builder can join. Use fewer.")
    return HOUR if length == "hour" else natural


def save(job):
    keep = {k: job[k] for k in ("id", "kind", "title", "length", "seconds", "state", "error", "created")}
    (folder(job["id"]) / "job.json").write_text(json.dumps(keep, ensure_ascii=False, indent=2), encoding="utf-8")


def create(job_id, kind, title, length):
    d = folder(job_id)
    title = re.sub(r"\s+", " ", str(title)).strip()[:200]
    if kind not in ("short", "video") or length not in ("hour", "songs"):
        raise Refused("That request is not valid. Reload the page and try again.")
    if not title:
        raise Refused("Add a title first.")
    if job_id in _jobs:
        raise Refused("This is already being made.")
    try:
        seconds = check(d, kind, title, length)      # outside the lock: it takes a few seconds
    except Refused:
        shutil.rmtree(d, ignore_errors=True)      # the page sends the files again with the next try
        raise
    with _lock:
        if job_id in _jobs:
            raise Refused("This is already being made.")
        job = {"id": job_id, "kind": kind, "title": title, "length": length, "seconds": seconds,
               "state": "waiting", "error": "", "created": time.time()}
        save(job)
        _jobs[job_id] = job
    _queue.put(job_id)
    return job


def picture(job_id):
    d = folder(job_id)
    return next(iter(files_in(d)[0]), None)


def listing():
    with _lock:
        jobs = sorted(_jobs.values(), key=lambda j: j["created"])
    out = []
    for j in jobs:
        item = {k: j.get(k) for k in ("id", "kind", "title", "state", "error", "file", "warning")}
        item["percent"] = percent(j) if j["state"] == "working" else None
        if item["percent"] and item["percent"] >= 3:
            gone = time.time() - j["render_started"]
            item["left"] = gone * (100 - item["percent"]) / item["percent"]
        out.append(item)
    return out


def percent(job):
    """How far ffmpeg is, from the builder's own log. None until it writes one (shorts don't)."""
    try:
        with open(job["ffmpeg_log"], "rb") as fh:
            fh.seek(max(0, os.fstat(fh.fileno()).st_size - 2000))
            t = re.findall(rb"time=(\d+):(\d+):(\d+)", fh.read())
        h, m, s = map(int, t[-1])
    except (KeyError, OSError, IndexError):
        return None
    job.setdefault("render_started", time.time())
    return min(99, int(100 * (h * 3600 + m * 60 + s) / max(1, job["seconds"])))


def stop(p):
    """End a builder and the ffmpeg it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=QUIET)
    else:
        os.killpg(p.pid, signal.SIGKILL)
    p.wait()


def build(job):
    d = folder(job["id"])
    run = d / "run"
    if run.is_dir():
        shutil.rmtree(run)
    run.mkdir()
    pictures, songs = files_in(d)
    pic = pictures[0]
    if job["kind"] == "short":
        shutil.copy2(pic, run / f"picture{pic.suffix}")
        cmd = [sys.executable, "-u", str(ROOT / ".claude/skills/short-create/scripts/make_short.py"),
               "--dropoff", str(run), "--quote-for", f"picture={job['title']}"]
        if songs:
            cmd += ["--song", str(songs[0])]
    else:
        # The builder takes the title from the picture's name, and plays the songs in name order.
        name = re.sub(r"[^A-Za-z0-9]+", "_", plain(job["title"]).replace("'", "")).strip("_")[:70].strip("_")
        shutil.copy2(pic, run / f"{name}{pic.suffix}")
        for s in songs:
            shutil.copy2(s, run / s.name)
        cmd = ["powershell" if os.name == "nt" else "pwsh", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / ".claude/skills/video-create/scripts/run.ps1"), "-DropOff", str(run.relative_to(ROOT))]
        if job["length"] == "hour":
            cmd.append("-Loop")
    if os.name != "nt":
        cmd = ["nice", "-n", "10", *cmd]
    made, lines = None, []
    with open(d / "log.txt", "w", encoding="utf-8") as log:
        p = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", creationflags=BUILD, start_new_session=os.name != "nt",
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        for line in p.stdout:
            log.write(line)
            log.flush()
            lines.append(line.strip())
            if len(lines) > 5000:      # a builder prints about 60 lines; this one is stuck repeating an error
                stop(p)
                raise RuntimeError("The builder kept failing, so it was stopped: " + line.strip()[:200])
            if m := re.search(r"Next video number: (video\d+)", line):
                job["ffmpeg_log"] = ROOT / m.group(1) / "work" / "ffmpeg_stage1.log"
            if m := re.search(r"queued (to-upload[\\/]\S+\.mp4)", line, re.I):
                made = ROOT / tracking.from_sheet(m.group(1))
            if "WARNING" in line and "Excel" in line:
                job["warning"] = "The tracker is open in Excel, so this one isn't in it yet."
        code = p.wait()
    if not made or not made.is_file():
        reason = next((ln for ln in reversed(lines) if ln[:1] != "+" and re.search(r"error|failed|not found|invalid", ln, re.I)), "")
        raise RuntimeError(reason[:300] or f"The builder stopped without making a video (code {code}).")
    if job["kind"] == "short" and songs:
        keep_song(made, songs[0])
    return made.name


def keep_song(mp4, song):
    """An uploaded song stays with the short it was made for."""
    home = tracking.short_folder(mp4)
    dest = home / song.name
    shutil.move(str(song), str(dest))
    for f in home.glob("*.json"):
        spec = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(spec, dict) and spec.get("song_file"):
            spec["song_file"] = str(dest)
            f.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def work():
    while True:
        job = _jobs.get(_queue.get())
        if not job:
            continue
        job["state"] = "working"
        for k in ("ffmpeg_log", "render_started", "warning"):
            job.pop(k, None)
        try:
            save(job)
            job["file"] = build(job)
            job["state"] = "done"
            print(f"made {job['file']}", flush=True)
        except Exception as e:      # the worker must survive any one job
            job["error"], job["state"] = str(e), "failed"
            print(f"job {job['id']} failed: {e}", file=sys.stderr, flush=True)
        try:
            if job["state"] == "done":
                shutil.rmtree(folder(job["id"]))
            else:
                save(job)
        except OSError as e:
            print(f"job {job['id']}: {e}", file=sys.stderr, flush=True)


def act(job_id, action):
    """Try a failed job again, or remove it with its uploaded files. A waiting job can be removed too."""
    d = folder(job_id)
    with _lock:
        job = _jobs.get(job_id)
        if not job or job["state"] not in (("failed",) if action == "retry" else ("failed", "waiting")):
            raise Refused("That one has already changed. The board is up to date now.")
        if action == "retry":
            check(d, job["kind"], job["title"], job["length"])
            job.update(state="waiting", error="")
            save(job)
            _queue.put(job_id)
        else:
            del _jobs[job_id]
            shutil.rmtree(d, ignore_errors=True)


def claim(wait=0):
    """Only one review page may work on this project (the .bat window on a PC, or the container). Its owner file is
    refreshed every 15 s; one older than a minute was left by a page that is gone."""
    owner = UPLOADS / "owner.json"
    me = f"{socket.gethostname()}:{os.getpid()}:{int(time.time())}"
    UPLOADS.mkdir(exist_ok=True)
    end = time.monotonic() + wait
    while True:
        try:
            old = json.loads(owner.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            break
        if time.time() - old.get("time", 0) > 60:
            break
        if time.monotonic() >= end:
            raise RuntimeError(f"The review page is already running on {str(old.get('owner')).split(':')[0]}. "
                               "Use that one, or stop it and wait a minute.")
        time.sleep(3)

    def write():
        owner.write_text(json.dumps({"owner": me, "time": time.time()}), encoding="utf-8")

    def keep():
        while True:
            time.sleep(15)
            try:
                write()
            except OSError as e:
                print(f"owner file: {e}", file=sys.stderr, flush=True)

    def release():
        try:
            if json.loads(owner.read_text(encoding="utf-8")).get("owner") == me:
                owner.unlink()
        except (OSError, ValueError):
            pass
    write()
    atexit.register(release)
    threading.Thread(target=keep, daemon=True).start()


def start():
    """Load jobs left from last time, then start the worker. Call once, after claim()."""
    for d in sorted(UPLOADS.iterdir()) if UPLOADS.is_dir() else []:
        if not JOB_ID.match(d.name):
            continue
        try:
            job = json.loads((d / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):      # an upload that never became a job
            if time.time() - d.stat().st_mtime > 86400:
                shutil.rmtree(d, ignore_errors=True)
            continue
        if job["state"] == "working":
            job.update(state="failed", error="The review page was closed while this was being made.")
        _jobs[job["id"]] = job
        if job["state"] == "waiting":
            _queue.put(job["id"])
    threading.Thread(target=work, daemon=True).start()
