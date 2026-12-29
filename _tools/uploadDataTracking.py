r"""ZenWarriorSounds - video tracking sheet (uploadDataTracking.xlsx) and the to-upload queue.

Every finished video or short is moved into the upload queue under a numbered name:
  to-upload\videos\<n>video.mp4     (+ <n>video.info.json: original name, source, format)
  to-upload\shorts\<n>short.mp4     (+ <n>short.info.json)
Numbers count up per kind and are never reused (to-upload\, archive\ and the sheet are scanned).
The short's poster, spec and scene stay in finalVideos\Shorts\Short<N>_<slug>\.
After a successful upload the mp4 + its .info.json/.youtube.json move to archive\Videos\Video<N>\ or
archive\Shorts\Short<N>_<slug>\ (the short's whole folder moves there too).

One sheet row per mp4 (key: the "Video File" name, e.g. 3short.mp4), with its "File Path".
  Status   ready-for-review  -> made by a skill; the user reviews it
           ready-to-upload   -> set BY THE USER (Approve in reviewVideos.bat, or in Excel); upload.py next-video / next-short picks these
           Done              -> uploaded successfully
           Failed            -> the upload failed (see the Error column)

Usage (from the project root, always with "python", never ".\script.py"):
  python _tools/uploadDataTracking.py created Video5                 # stage + log a built video folder
  python _tools/uploadDataTracking.py register <mp4> --kind short    # stage + log one mp4
  python _tools/uploadDataTracking.py ready video|short              # list rows that are ready-to-upload
  python _tools/uploadDataTracking.py uploaded "to-upload/videos/1video.mp4"
  python _tools/uploadDataTracking.py failed "to-upload/videos/1video.mp4" --error "quotaExceeded"
  python _tools/uploadDataTracking.py sync      # stage anything left in finalVideos\, rebuild rows (keeps statuses)

Needs openpyxl (pip install openpyxl). Excel must not have the sheet open while it is written;
if it does, close Excel and run "sync".
"""
import argparse
import contextlib
import datetime as dt
import functools
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path, PureWindowsPath

PROJECT_ROOT = Path(os.path.abspath(__file__)).parent.parent
SHEET_FILE = PROJECT_ROOT / "uploadDataTracking.xlsx"
FINAL_DIR = PROJECT_ROOT / "finalVideos"
ARCHIVE_DIR = PROJECT_ROOT / "archive"
TO_UPLOAD = PROJECT_ROOT / "to-upload"
QUEUE = {"video": TO_UPLOAD / "videos", "short": TO_UPLOAD / "shorts"}
VIDEO_DIRS = (FINAL_DIR / "Videos", ARCHIVE_DIR / "Videos")   # Video<N>\ (video-create skill)
SHORT_DIRS = (FINAL_DIR / "Shorts", ARCHIVE_DIR / "Shorts")   # Short<N>_<slug>\ (short-create skill)
OLD_DIR = ARCHIVE_DIR / "_old"                                 # pre-pipeline projects video1, video2
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".wma"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

READY_REVIEW, READY_UPLOAD = "ready-for-review", "ready-to-upload"
STATUSES = (READY_REVIEW, READY_UPLOAD, "Done", "Failed")
FORMATS = {"video": ("youtube", "1 hour"), "short": ("short",)}   # what next-video / next-short may upload

COLUMNS = [
    ("Video", 10), ("Video File", 22), ("Format", 10), ("Created", 18), ("Status", 16), ("File Path", 45),
    ("Music Titles", 45), ("Image Used", 40), ("Background File", 16),
    ("Upload Result", 13), ("YouTube URL", 30), ("YouTube Title", 60),
    ("Privacy", 10), ("Publish At", 20), ("Uploaded At", 20), ("Tags", 60), ("Error", 40),
    ("Quote", 50), ("Source", 45), ("Original Name", 50),
]
HEADERS = [c[0] for c in COLUMNS]
KEY = "Video File"


def rel(p):
    """Project-relative path with backslashes (what the sheet shows); absolute if outside the project."""
    p = Path(p)
    try:
        out = p.resolve().relative_to(PROJECT_ROOT.resolve())
    except ValueError:
        try:
            out = p.relative_to(PROJECT_ROOT)
        except ValueError:
            return str(p)
    return str(out).replace("/", "\\")      # the same text from Windows and from the Linux container


def from_sheet(text):
    """A path written by rel() or by Windows -> Path on this system."""
    return Path(str(text or "").replace("\\", "/"))


def norm_status(s):
    return re.sub(r"[\s_]+", "-", str(s or "").strip().lower())


# ---------------------------------------------------------------- facts about a video
def video_folder_name(mp4):
    """finalVideos/Videos/Video5/x.mp4 -> 'Video5'."""
    return Path(mp4).parent.name


def video_number(name):
    m = re.search(r"\d+", name or "")
    return m.group(0) if m else ""


def read_manifest(num):
    # build workspace: video<N>\ while building, archive\Videos\Video<N>\project\ once archived
    for folder in (PROJECT_ROOT / f"video{num}", ARCHIVE_DIR / "Videos" / f"Video{num}" / "project",
                   OLD_DIR / f"video{num}", ARCHIVE_DIR / "Videos" / f"Video{num}"):
        f = folder / "manifest.txt"
        if f.is_file():
            meta = {}
            for line in f.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
                m = re.match(r"^\s*([A-Za-z_]+)\s*=\s*(.*?)\s*$", line)
                if m:
                    meta[m.group(1)] = m.group(2)
            return meta
    return {}


def music_titles(num):
    """Song names from video<N>\\songs\\, else from archive\\Videos\\Video<N>\\."""
    for folder in (PROJECT_ROOT / f"video{num}" / "songs", ARCHIVE_DIR / "Videos" / f"Video{num}",
                   ARCHIVE_DIR / "Videos" / f"Video{num}" / "project" / "songs", OLD_DIR / f"video{num}" / "songs"):
        if folder.is_dir():
            names = sorted(p.stem for p in folder.iterdir() if p.suffix.lower() in AUDIO_EXTS)
            if names:
                return "; ".join(names)
    return ""


def image_used(num):
    """The original image name from archive\\Videos\\Video<N>\\ (what was dropped in dropOff)."""
    folder = ARCHIVE_DIR / "Videos" / f"Video{num}"
    if folder.is_dir():
        imgs = sorted(p.name for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXTS)
        if imgs:
            return imgs[0]
    return ""


def file_format(mp4):
    stem = Path(mp4).stem.lower()
    if "_instagram" in stem:
        return "instagram"
    return "1 hour" if stem.startswith("1_hour_") else "youtube"


def default_tags():
    f = PROJECT_ROOT / "tags.txt"
    if not f.is_file():
        return ""
    return ", ".join(t.strip() for t in f.read_text(encoding="utf-8", errors="ignore").split(",") if t.strip())


def info_path(mp4):
    return Path(mp4).with_suffix(".info.json")


def read_info(mp4):
    """The queue sidecar (<n>video.info.json) of a numbered mp4, or {}."""
    f = info_path(mp4)
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {}


def write_info(mp4, info):
    info_path(mp4).write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def is_short(mp4):
    info = read_info(mp4)
    if info:
        return info.get("kind") == "short"
    return Path(mp4).parent.parent.name.lower() == "shorts"


def short_folder(mp4):
    """Folder holding a short's poster/spec: its Source from the sidecar (finalVideos or archive), else its own folder."""
    info = read_info(mp4)
    if info.get("source_folder"):
        src = PROJECT_ROOT / from_sheet(info["source_folder"])
        if src.is_dir():
            return src
        alt = ARCHIVE_DIR / "Shorts" / from_sheet(info["source_folder"]).name   # moved to archive after upload
        if alt.is_dir():
            return alt
    return Path(mp4).parent


def short_spec(mp4):
    """The short-create JSON (quote, theme, song...) of a short, or {}."""
    folder = short_folder(mp4)
    mp4 = Path(mp4)
    cands = [mp4.with_name(re.sub(r"_short$", "", mp4.stem) + ".json")] + sorted(folder.glob("*.json"))
    for f in cands:
        if f.is_file() and not f.name.endswith((".youtube.json", ".info.json")):
            try:
                spec = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if isinstance(spec, dict) and spec.get("quote"):
                return spec
    return {}


def created_at(mp4):
    mp4 = Path(mp4)
    info = read_info(mp4)
    if info.get("created"):
        return info["created"]
    t = dt.datetime.fromtimestamp(mp4.stat().st_mtime) if mp4.exists() else dt.datetime.now()
    return t.strftime("%Y-%m-%d %H:%M")


def short_row(mp4):
    mp4 = Path(mp4)
    spec = short_spec(mp4)
    info = read_info(mp4)
    folder = short_folder(mp4)
    return {
        "Video": folder.name.split("_")[0],  # "Short1_walk_slowly..." -> "Short1"
        "Video File": mp4.name,
        "Format": "short",
        "Created": created_at(mp4),
        "Music Titles": PureWindowsPath(spec["song_file"]).stem if spec.get("song_file") else "",
        "Image Used": PureWindowsPath(spec["image_file"]).name if spec.get("image_file") else "",
        "Background File": "",
        "Quote": spec.get("quote", ""),
        "Source": rel(folder),
        "Original Name": info.get("source_name", ""),
    }


def base_row(mp4):
    mp4 = Path(mp4)
    if is_short(mp4):
        row = short_row(mp4)
    else:
        info = read_info(mp4)
        name = info.get("video") or video_folder_name(mp4)
        num = video_number(name)
        row = {
            "Video": name,
            "Video File": mp4.name,
            "Format": info.get("format") or file_format(mp4),
            "Created": created_at(mp4),
            "Music Titles": music_titles(num),
            "Image Used": image_used(num),
            "Background File": read_manifest(num).get("background", ""),
            "Source": info.get("source_folder", rel(mp4.parent)),
            "Original Name": info.get("source_name", ""),
        }
    row["File Path"] = rel(mp4)
    return row


def upload_fields(record, tags=None):
    """Columns filled from an upload.py record (the .youtube.json content)."""
    if tags is None:
        tags = record.get("tags")
    if isinstance(tags, list):
        tags = ", ".join(tags)
    return {
        "Status": "Done",
        "Upload Result": "Success",
        "YouTube URL": record.get("url", ""),
        "YouTube Title": record.get("title", ""),
        "Privacy": record.get("privacy", ""),
        "Publish At": record.get("publishAt") or "",
        "Uploaded At": (record.get("uploadedAt") or "").replace("T", " "),
        "Tags": tags if tags else default_tags(),
        "Error": "",
    }


# ---------------------------------------------------------------- the sheet
def _openpyxl():
    try:
        import openpyxl
        return openpyxl
    except ImportError:
        raise RuntimeError("openpyxl is not installed (pip install openpyxl)")


@contextlib.contextmanager
def sheet_lock(wait=30):
    """One program at a time reads or writes the sheet (review page, builders, uploader), so no change is lost.
    A lock older than a minute was left by a program that crashed and is ignored."""
    lock = SHEET_FILE.with_suffix(".lock")
    deadline = time.monotonic() + wait
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):      # PermissionError: Windows is still deleting the old lock
            try:
                if time.time() - lock.stat().st_mtime > 60:
                    lock.unlink()
                    continue
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError(f"{SHEET_FILE.name} is busy in another program. Try again in a moment.")
            time.sleep(0.1)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def _locked(fn):
    @functools.wraps(fn)
    def run(*a, **k):
        with sheet_lock():
            return fn(*a, **k)
    return run


def _status_dropdown(ws, col):
    """Excel drop-down on the Status column so the user can pick ready-to-upload."""
    from openpyxl.worksheet.datavalidation import DataValidation
    for dv in ws.data_validations.dataValidation:
        if READY_UPLOAD in str(dv.formula1):
            return
    letter = ws.cell(row=1, column=col).column_letter
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True,
                        showErrorMessage=False)
    dv.add(f"{letter}2:{letter}5000")
    ws.add_data_validation(dv)


def load_sheet():
    openpyxl = _openpyxl()
    if SHEET_FILE.exists():
        wb = openpyxl.load_workbook(SHEET_FILE)
        ws = wb.active
        have = [c.value for c in ws[1]]
        for h, width in COLUMNS:  # add any new columns to an older sheet
            if h not in have:
                cell = ws.cell(row=1, column=len(have) + 1, value=h)
                ws.column_dimensions[cell.column_letter].width = width
                have.append(h)
        _status_dropdown(ws, have.index("Status") + 1)
        return wb, ws

    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Videos"
    ws.append(HEADERS)
    for i, (_, width) in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="3B4A3F")
        ws.column_dimensions[cell.column_letter].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    _status_dropdown(ws, HEADERS.index("Status") + 1)
    return wb, ws


def save_sheet(wb):
    """Save, or raise PermissionError while Excel has the sheet open. Windows refuses that by itself; Linux (the
    container on the NAS) would overwrite the open file, so there Excel's own "~$" marker file is checked."""
    if os.name != "nt" and SHEET_FILE.with_name("~$" + SHEET_FILE.name).exists():
        raise PermissionError(f"{SHEET_FILE.name} is open in Excel")
    wb.save(SHEET_FILE)


def find_row(ws, col, *keys):
    keys = [k for k in keys if k]
    for r in range(2, ws.max_row + 1):
        if ws.cell(row=r, column=col[KEY]).value in keys:
            return r
    return None


@_locked
def upsert(fields, old_key=None):
    """Add or update the row whose 'Video File' matches (or matches old_key, e.g. the pre-queue name), then save."""
    wb, ws = load_sheet()
    col = {c.value: i + 1 for i, c in enumerate(ws[1])}
    target = find_row(ws, col, fields[KEY]) or find_row(ws, col, old_key) or ws.max_row + 1
    for h, v in fields.items():
        if h in col:
            ws.cell(row=target, column=col[h], value=v)
    ws.auto_filter.ref = ws.dimensions
    try:
        save_sheet(wb)
    except PermissionError:
        raise RuntimeError(f"{SHEET_FILE.name} is open in Excel - close it and run: "
                           "python _tools/uploadDataTracking.py sync")
    return target


class StatusConflict(Exception):
    """The row is missing or no longer has the status the caller expected."""


@_locked
def set_status(video_file, new, expect):
    """Change one row's Status, only if it is still `expect`. Used by the review page (_tools/reviewUI), where the
    USER clicks Approve. Skills and scheduled tasks must never call this to approve something themselves."""
    wb, ws = load_sheet()
    col = {c.value: i + 1 for i, c in enumerate(ws[1])}
    r = find_row(ws, col, video_file)
    if not r:
        raise StatusConflict(f"{video_file} is not in the tracker.")
    cell = ws.cell(row=r, column=col["Status"])
    if norm_status(cell.value) != norm_status(expect):
        raise StatusConflict(f"{video_file} is now '{cell.value}' in the tracker, so nothing was changed.")
    cell.value = new
    try:
        save_sheet(wb)
    except PermissionError:
        raise RuntimeError(f"{SHEET_FILE.name} is open in Excel, so nothing was saved. Close it there and try again.")
    return r


@_locked
def rows():
    """All sheet rows as dicts."""
    if not SHEET_FILE.exists():
        return []
    _, ws = load_sheet()
    header = [c.value for c in ws[1]]
    return [dict(zip(header, r)) for r in ws.iter_rows(min_row=2, values_only=True) if any(r)]


def ready(kind):
    """Rows with Status ready-to-upload whose Format fits `kind` ('video': youtube / 1 hour, 'short': short),
    lowest queue number first. Each item: (mp4 Path, row)."""
    out = []
    for r in rows():
        if norm_status(r.get("Status")) != READY_UPLOAD or (r.get("Format") or "").lower() not in FORMATS[kind]:
            continue
        p = from_sheet(r.get("File Path"))
        p = p if p.is_absolute() else PROJECT_ROOT / p
        if not p.is_file():
            print(f"WARNING: {r.get(KEY)} is ready-to-upload but its file is missing: {p}", file=sys.stderr)
            continue
        out.append((p, r))
    return sorted(out, key=lambda x: int(video_number(x[0].stem) or 0))


# ---------------------------------------------------------------- the upload queue
def next_number(kind):
    """Next free <n> for <n>video.mp4 / <n>short.mp4: never reuses one seen in to-upload\\, archive\\ or the sheet."""
    pat = re.compile(rf"^(\d+){kind}\.mp4$", re.I)
    names = [p.name for d in (QUEUE[kind], ARCHIVE_DIR) if d.is_dir() for p in d.rglob(f"*{kind}.mp4")]
    names += [str(r.get(KEY) or "") for r in rows()]
    nums = [int(m.group(1)) for n in names if (m := pat.match(n))]
    return max(nums, default=0) + 1


def stage(mp4, kind=None):
    """Move a finished mp4 into to-upload\\<kind>s\\<n><kind>.mp4 and write its .info.json. Returns the new path.
    Already-queued files are returned unchanged."""
    mp4 = Path(mp4)
    kind = kind or ("short" if mp4.parent.parent.name.lower() == "shorts" else "video")
    if mp4.parent.resolve() == QUEUE[kind].resolve():
        return mp4
    QUEUE[kind].mkdir(parents=True, exist_ok=True)
    dest = QUEUE[kind] / f"{next_number(kind)}{kind}.mp4"
    info = {"kind": kind, "number": int(video_number(dest.stem)), "source_name": mp4.name,
            "source_folder": rel(mp4.parent), "video": mp4.parent.name.split("_")[0] if kind == "short" else mp4.parent.name,
            "format": "short" if kind == "short" else file_format(mp4),
            "created": dt.datetime.fromtimestamp(mp4.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
    shutil.move(str(mp4), str(dest))
    write_info(dest, info)
    if kind == "video" and mp4.parent.is_dir() and mp4.parent.parent.resolve() == VIDEO_DIRS[0].resolve() \
            and not any(mp4.parent.iterdir()):
        mp4.parent.rmdir()                      # finalVideos\Videos\VideoN\ is empty now
    return dest


# ---------------------------------------------------------------- actions
def _existing_status(video_file, old_key=None):
    """Keep the row's status (the user's ready-to-upload, Done, Failed) when a row is refreshed."""
    for r in rows():
        if r.get(KEY) in (video_file, old_key) and r.get("Status"):
            s = r["Status"]
            return READY_REVIEW if norm_status(s) == "created" else s
    return None


def log_created(mp4):
    row = base_row(mp4)
    old = row.get("Original Name")
    return upsert({**row, "Status": _existing_status(row[KEY], old) or READY_REVIEW}, old_key=old)


def register(mp4, kind=None):
    """stage() + log_created(): the one call a skill makes after building a video or short.
    Returns (queued mp4, sheet row or None, warning or None) - the file is queued even if the sheet is locked."""
    dest = stage(mp4, kind)
    try:
        return dest, log_created(dest), None
    except RuntimeError as e:
        return dest, None, str(e)


def log_upload(mp4, record, tags=None):
    row = base_row(mp4)
    return upsert({**row, **upload_fields(record, tags)}, old_key=row.get("Original Name"))


def log_failure(mp4, error):
    row = base_row(mp4)
    return upsert({**row, "Status": "Failed", "Upload Result": "Failed",
                   "Uploaded At": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                   "Error": str(error)[:500]}, old_key=row.get("Original Name"))


def resolve(target):
    p = Path(target)
    if p.suffix.lower() == ".mp4":
        p = p if p.is_absolute() else PROJECT_ROOT / p
        if not p.is_file():
            sys.exit(f"File not found: {p}")
        return [p]
    d = p if p.is_absolute() else PROJECT_ROOT / p
    if d.is_dir() and not re.fullmatch(r"(?i)video\d+", target):
        folder = d
    else:  # VideoN: waiting in finalVideos\Videos, else already archived
        folder = next((v / f"Video{video_number(target)}" for v in VIDEO_DIRS
                       if (v / f"Video{video_number(target)}").is_dir()), VIDEO_DIRS[0] / f"Video{video_number(target)}")
    mp4s = sorted(folder.glob("*.mp4")) if folder.is_dir() else []
    if not mp4s:
        sys.exit(f"No .mp4 in {folder}")
    return mp4s


def sync():
    """Queue anything still waiting in finalVideos\\ (not uploaded), then refresh every row. Statuses are kept."""
    n = 0
    for d, kind in ((VIDEO_DIRS[0], "video"), (SHORT_DIRS[0], "short")):
        for mp4 in sorted(d.glob("*/*.mp4"), key=lambda m: int(video_number(m.parent.name) or 0)):
            if not mp4.with_suffix(".youtube.json").exists():
                dest = stage(mp4, kind)
                print(f"  queued {rel(mp4)} -> {rel(dest)}")
    queued = [m for q in QUEUE.values() if q.is_dir() for m in sorted(q.glob("*.mp4"))]
    archived = [m for d in (VIDEO_DIRS[1], SHORT_DIRS[1]) for m in sorted(d.glob("*/*.mp4"))]
    for mp4 in queued + archived:
        log = mp4.with_suffix(".youtube.json")
        if log.is_file():
            log_upload(mp4, json.loads(log.read_text(encoding="utf-8")))
        else:
            log_created(mp4)
        n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description="Log ZenWarriorSounds videos into uploadDataTracking.xlsx")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("created", help="queue + log a built video (VideoN folder or .mp4) as ready-for-review")
    c.add_argument("target")
    rg = sub.add_parser("register", help="queue + log one mp4 as ready-for-review")
    rg.add_argument("target")
    rg.add_argument("--kind", choices=["video", "short"])
    rd = sub.add_parser("ready", help="list rows with status ready-to-upload")
    rd.add_argument("kind", choices=["video", "short"])
    u = sub.add_parser("uploaded", help="mark an .mp4 as uploaded (reads its .youtube.json)")
    u.add_argument("target")
    f = sub.add_parser("failed", help="mark an .mp4 upload as failed")
    f.add_argument("target")
    f.add_argument("--error", default="upload failed")
    sub.add_parser("sync", help="queue leftovers from finalVideos\\, refresh rows for to-upload\\ and archive\\")
    args = ap.parse_args()

    try:
        if args.cmd == "sync":
            print(f"Synced {sync()} video file(s) into {SHEET_FILE.name}")
        elif args.cmd in ("created", "register"):
            for mp4 in resolve(args.target):
                dest, row, warn = register(mp4, getattr(args, "kind", None))
                print(f"Queued {rel(dest)}" + (f" -> row {row}: {READY_REVIEW}" if row else f"  WARNING: {warn}"))
        elif args.cmd == "ready":
            items = ready(args.kind)
            for p, r in items:
                print(f"{rel(p)}  ({r.get('Video')}, {r.get('Format')})")
            if not items:
                print(f"No {args.kind} is {READY_UPLOAD}.")
                sys.exit(3)
        elif args.cmd == "uploaded":
            for mp4 in resolve(args.target):
                log = mp4.with_suffix(".youtube.json")
                if not log.is_file():
                    sys.exit(f"No upload record {log.name} - was it uploaded?")
                print(f"Row {log_upload(mp4, json.loads(log.read_text(encoding='utf-8')))}: {mp4.name} -> Done")
        elif args.cmd == "failed":
            for mp4 in resolve(args.target):
                print(f"Row {log_failure(mp4, args.error)}: {mp4.name} -> Failed")
    except RuntimeError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
