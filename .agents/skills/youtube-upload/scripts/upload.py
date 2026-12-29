"""ZenWarriorSounds - YouTube uploader.

Usage (from the project root):
  python .claude/skills/youtube-upload/scripts/upload.py auth
  python .claude/skills/youtube-upload/scripts/upload.py whoami
  python .claude/skills/youtube-upload/scripts/upload.py upload <next-video | next-short | file.mp4 | Video5 | latest> [options]

next-video / next-short read uploadDataTracking.xlsx: the lowest-numbered row whose Status is ready-to-upload
(set by the user) and whose Format is youtube / 1 hour (next-video) or short (next-short), using its File Path
(to-upload\\videos\\<n>video.mp4 / to-upload\\shorts\\<n>short.mp4). If none is ready the script exits with code 3
and prints NONE_READY, so the caller can create a new video/short instead.

Credentials live in %USERPROFILE%\\.zenwarrior\\youtube (never in the repo):
  client_secret.json  - OAuth "Desktop app" client from console.cloud.google.com
  token.json          - created by `auth`, refreshed automatically
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SKILL_DIR = Path(os.path.abspath(__file__)).parent.parent  # abspath keeps Y:\ (resolve() gives the UNC share)
PROJECT_ROOT = SKILL_DIR.parent.parent.parent
# Same layout for both kinds: finalVideos\<Kind>\ = waiting for upload, archive\<Kind>\ = uploaded.
VIDEOS_DIR = PROJECT_ROOT / "finalVideos" / "Videos"      # VideoN\ from the video-create skill
SHORTS_DIR = PROJECT_ROOT / "finalVideos" / "Shorts"      # ShortN_<slug>\ from the short-create skill
VIDEOS_ARCHIVE = PROJECT_ROOT / "archive" / "Videos"      # VideoN\ also holds that video's dropOff inputs
SHORTS_ARCHIVE = PROJECT_ROOT / "archive" / "Shorts"
TO_UPLOAD = PROJECT_ROOT / "to-upload"                    # videos\<n>video.mp4, shorts\<n>short.mp4 (queue)
sys.path.insert(0, str(PROJECT_ROOT / "_tools"))
import uploadDataTracking as tracking  # noqa: E402  (queue sidecars + the sheet)
NONE_READY_EXIT = 3
AUTH_PORT = 9987  # OAuth sign-in callback: http://localhost:9987/ (registered in Google Cloud)

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",  # playlists, thumbnails, channel info
]


def load_defaults():
    cfg = json.loads((SKILL_DIR / "config" / "defaults.json").read_text(encoding="utf-8"))
    cfg["credentialsDir"] = Path(os.path.expandvars(cfg["credentialsDir"]))
    return cfg


# ---------------------------------------------------------------- auth
def get_credentials(cfg, interactive=False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    cdir = cfg["credentialsDir"]
    secret = cdir / "client_secret.json"
    token = cdir / "token.json"
    if not secret.exists():
        sys.exit(f"Missing {secret}. Download the OAuth Desktop client JSON there.")

    creds = None
    if token.exists():
        creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if creds and creds.valid and not interactive:
        return creds
    if creds and creds.expired and creds.refresh_token and not interactive:
        try:
            creds.refresh(Request())
            token.write_text(creds.to_json(), encoding="utf-8")
            return creds
        except Exception as e:  # refresh token revoked/expired (7-day limit in Testing mode)
            print(f"Token refresh failed ({e}); re-authorization needed.", file=sys.stderr)
    if not interactive:
        sys.exit("Not authorized. Run:  python .claude/skills/youtube-upload/scripts/upload.py auth")

    flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
    opts = dict(prompt="select_account consent", access_type="offline",
                authorization_prompt_message="Opening browser for Google sign-in:\n{url}\n",
                success_message="ZenWarriorSounds uploader authorized. You can close this tab.")
    try:
        creds = flow.run_local_server(port=AUTH_PORT, **opts)
    except OSError:  # the callback URL registered in Google is fixed, so don't fall back to another port
        sys.exit(f"Port {AUTH_PORT} is in use by another program. Free it (netstat -ano | findstr :{AUTH_PORT}) and run auth again.")
    cdir.mkdir(parents=True, exist_ok=True)
    token.write_text(creds.to_json(), encoding="utf-8")
    print(f"Saved token to {token}")
    return creds


MANUAL_REDIRECT = f"http://localhost:{AUTH_PORT}/"


def manual_auth_start(cfg):
    """Step 1: print a sign-in URL; the browser ends on a 'can't connect' page whose URL holds the code."""
    from google_auth_oauthlib.flow import Flow
    cdir = cfg["credentialsDir"]
    flow = Flow.from_client_secrets_file(str(cdir / "client_secret.json"), SCOPES,
                                         redirect_uri=MANUAL_REDIRECT, autogenerate_code_verifier=True)
    url, state = flow.authorization_url(prompt="select_account consent", access_type="offline")
    (cdir / "pending_auth.json").write_text(json.dumps(
        {"state": state, "code_verifier": flow.code_verifier}), encoding="utf-8")
    print(url)


def manual_auth_finish(cfg, redirected_url):
    """Step 2: exchange the code from the pasted address-bar URL for a token."""
    from google_auth_oauthlib.flow import Flow
    cdir = cfg["credentialsDir"]
    pending = json.loads((cdir / "pending_auth.json").read_text(encoding="utf-8"))
    flow = Flow.from_client_secrets_file(str(cdir / "client_secret.json"), SCOPES,
                                         redirect_uri=MANUAL_REDIRECT, state=pending["state"])
    flow.code_verifier = pending["code_verifier"]
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"  # localhost http redirect
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    flow.fetch_token(authorization_response=redirected_url.strip())
    (cdir / "token.json").write_text(flow.credentials.to_json(), encoding="utf-8")
    (cdir / "pending_auth.json").unlink(missing_ok=True)
    print(f"Saved token to {cdir / 'token.json'}")


def youtube_client(cfg, interactive=False):
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=get_credentials(cfg, interactive), cache_discovery=False)


def print_channel(yt):
    r = yt.channels().list(part="snippet,statistics", mine=True).execute()
    if not r.get("items"):
        print("Authorized, but this Google account has no YouTube channel.")
        return
    ch = r["items"][0]
    print(f"Channel: {ch['snippet']['title']}  (id {ch['id']})  "
          f"subscribers={ch['statistics'].get('subscriberCount', '?')} "
          f"videos={ch['statistics'].get('videoCount', '?')}")


# ---------------------------------------------------------------- resolve input
def pending_shorts():
    """Short mp4s in finalVideos\\Shorts\\<folder>\\ that have no upload record yet, oldest first."""
    return sorted((m for m in SHORTS_DIR.glob("*/*.mp4") if not m.with_suffix(".youtube.json").exists()),
                  key=lambda m: m.parent.name)


def resolve_videos(target):
    """Return mp4 paths for a file, a folder, a VideoN name, 'latest', 'shorts' or 'short-latest'."""
    fv = VIDEOS_DIR
    t = target.lower()
    if t in ("next-video", "next-short", "ready-videos", "ready-shorts"):
        kind = "video" if "video" in t else "short"
        try:
            items = tracking.ready(kind)
        except RuntimeError as e:
            sys.exit(f"Cannot read the tracking sheet: {e}")
        if not items:
            fmts = " / ".join(tracking.FORMATS[kind])
            print(f"NONE_READY: no {kind} with Status '{tracking.READY_UPLOAD}' (Format {fmts}) in {tracking.SHEET_FILE.name}")
            sys.exit(NONE_READY_EXIT)
        files = [p for p, _ in items]
        return files[:1] if t.startswith("next") else files
    p = Path(target)
    if p.suffix.lower() == ".mp4":
        p = p if p.is_absolute() else (PROJECT_ROOT / p)
        if not p.exists():
            sys.exit(f"File not found: {p}")
        return [p]
    if target.lower() in ("shorts", "short-latest"):
        mp4s = pending_shorts()
        if not mp4s:
            sys.exit(f"No un-uploaded shorts in {SHORTS_DIR}")
        return mp4s[-1:] if target.lower() == "short-latest" else mp4s
    d = p if p.is_absolute() else PROJECT_ROOT / p
    if d.is_dir() and not re.fullmatch(r"(?i)video\d+", target):  # e.g. finalVideos/Shorts/<folder>
        mp4s = sorted(d.glob("*.mp4"))
        if not mp4s:
            sys.exit(f"No .mp4 in {d}")
        return mp4s
    if target.lower() == "latest":
        folders = [d for d in fv.glob("Video*") if d.is_dir()]
        if not folders:
            sys.exit(f"No Video* folders waiting in {fv} (uploaded ones are in {VIDEOS_ARCHIVE}).")
        folder = max(folders, key=lambda d: int(re.sub(r"\D", "", d.name) or 0))
    else:
        num = re.sub(r"\D", "", target)
        folder = fv / f"Video{num}"
        if not folder.is_dir() and (VIDEOS_ARCHIVE / f"Video{num}").is_dir():
            folder = VIDEOS_ARCHIVE / f"Video{num}"  # already uploaded; skipped unless --force
    if not folder.is_dir():
        sys.exit(f"Folder not found: {folder}")
    mp4s = sorted(folder.glob("*.mp4"))
    if not mp4s:
        sys.exit(f"No .mp4 in {folder}")
    return mp4s


# ---------------------------------------------------------------- metadata
def probe(path):
    ff = PROJECT_ROOT / "ffmpeg" / "bin" / "ffprobe.exe"
    exe = str(ff) if ff.exists() else "ffprobe"
    try:
        out = subprocess.run(
            [exe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, check=True).stdout
        j = json.loads(out)
        s = j["streams"][0]
        return float(j["format"]["duration"]), int(s["width"]), int(s["height"])
    except Exception:
        return None, None, None


def duration_text(sec):
    if not sec:
        return "Pure"
    m = round(sec / 60)
    if m >= 55:
        h = round(sec / 3600)
        return f"{h} hour" + ("s" if h > 1 else "")
    return f"{m} minutes"


def title_from_filename(path, seconds, is_short):
    stem = path.stem
    one_hour = stem.lower().startswith("1_hour_")
    stem = re.sub(r"^1_hour_", "", stem, flags=re.I)
    stem = re.sub(r"_\d{8}_(youtube|instagram)(_\d+m)?$", "", stem, flags=re.I)
    words = stem.replace("_", " ").replace("-", " ").split()
    small = {"by", "the", "of", "and", "in", "on", "a", "an", "to", "for", "at"}
    words = [w if (i and w.lower() in small) else (w[:1].upper() + w[1:]) for i, w in enumerate(words)]
    base = " ".join(words) or "Zen Warrior Sounds"
    if is_short:
        title = f"{base} #Shorts"
    elif one_hour or (seconds and seconds >= 55 * 60):
        title = f"{base} | {duration_text(seconds).title()} Meditation Music | Zen Warrior Sounds"
    else:
        title = f"{base} | Relaxing Zen Meditation Music | Zen Warrior Sounds"
    return title[:100], base


def load_tags(cfg):
    f = PROJECT_ROOT / cfg["tagsFile"]
    if not f.exists():
        return []
    raw = [t.strip() for t in f.read_text(encoding="utf-8", errors="ignore").split(",") if t.strip()]
    tags, total = [], 0
    for t in raw:  # YouTube limit: 500 chars incl. separators (tags with spaces count +2 for quotes)
        cost = len(t) + (2 if " " in t else 0) + (1 if tags else 0)
        if total + cost > 490:
            break
        tags.append(t)
        total += cost
    return tags


def build_description(cfg, base_title, seconds, override_file=None, short=None):
    if override_file:
        f = Path(override_file)
    elif short:
        f = SKILL_DIR / "config" / cfg.get("shortDescriptionTemplate", "description_short.txt")
    else:
        f = SKILL_DIR / "config" / cfg["descriptionTemplate"]
    text = f.read_text(encoding="utf-8")
    text = text.replace("{title}", base_title).replace("{duration_text}", duration_text(seconds))
    if short:
        text = text.replace("{quote}", short.get("quote", "")).replace("{theme}", short.get("theme", ""))
    return text[:5000]


def short_spec(path):
    """The short-create JSON of a short (beside it, or in its Source folder for a queued <n>short.mp4), or None."""
    return tracking.short_spec(path) or None


def short_title(quote):
    """Quote as the title, trimmed on a word boundary so ' #Shorts' always fits in 100 chars."""
    q, tag = quote.strip(), " #Shorts"
    if len(q) + len(tag) > 100:
        q = q[:100 - len(tag) - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return q + tag


def archive_kind(path):
    """'Videos' / 'Shorts' when the mp4 sits in to-upload\\ or finalVideos\\<Kind>\\<folder>\\, else None."""
    if path.parent.parent.resolve() == TO_UPLOAD.resolve():
        return "Shorts" if tracking.is_short(path) else "Videos"
    parent = path.parent.parent.resolve()
    if parent == VIDEOS_DIR.resolve():
        return "Videos"
    if parent == SHORTS_DIR.resolve():
        return "Shorts"
    return None


def archive_queued(path):
    """A queued to-upload\\...\\<n>video.mp4 / <n>short.mp4 (+ .info.json, .youtube.json) goes to
    archive\\Videos\\Video<N>\\ or archive\\Shorts\\Short<N>_<slug>\\ (the short's poster folder moves there too)."""
    info = tracking.read_info(path)
    if tracking.is_short(path):
        src = tracking.short_folder(path)                    # finalVideos\Shorts\Short<N>_<slug>\ (poster, spec)
        own = src.resolve() != path.parent.resolve()          # False when the short has no poster folder
        dest = SHORTS_ARCHIVE / (src.name if own else path.stem)
        SHORTS_ARCHIVE.mkdir(parents=True, exist_ok=True)
        if own and src.is_dir() and src.resolve() != dest.resolve():
            if dest.exists():
                dest = SHORTS_ARCHIVE / f"{src.name}_{dt.datetime.now():%H%M%S}"
            shutil.move(str(src), str(dest))
    else:
        dest = VIDEOS_ARCHIVE / (info.get("video") or "Video_unknown")
    dest.mkdir(parents=True, exist_ok=True)
    for f in (path.with_suffix(".youtube.json"), tracking.info_path(path), path):
        if f.exists():
            shutil.move(str(f), str(dest / f.name))
    moved = dest / path.name
    if info:
        info["source_folder"] = tracking.rel(dest)
        tracking.write_info(moved, info)
    return moved


def archive_uploaded(path):
    """After an upload: Videos move the mp4 + .youtube.json into archive\\Videos\\VideoN\\ (next to the
    dropOff inputs; other mp4s of that video stay until they are uploaded). Shorts move the whole folder."""
    if path.parent.parent.resolve() == TO_UPLOAD.resolve():
        return archive_queued(path)
    kind = archive_kind(path)
    if kind == "Shorts":
        return archive_short(path)
    if kind != "Videos":
        return None
    dest = VIDEOS_ARCHIVE / path.parent.name
    dest.mkdir(parents=True, exist_ok=True)
    for f in (path.with_suffix(".youtube.json"), path):
        if f.exists():
            shutil.move(str(f), str(dest / f.name))
    if not any(path.parent.iterdir()):
        path.parent.rmdir()
    return dest / path.name


def archive_short(path):
    """Move a short's whole folder (mp4, png, json, .youtube.json) to archive\\Shorts\\."""
    folder = path.parent
    SHORTS_ARCHIVE.mkdir(parents=True, exist_ok=True)
    dest = SHORTS_ARCHIVE / folder.name
    if dest.exists():
        dest = SHORTS_ARCHIVE / f"{folder.name}_{dt.datetime.now():%H%M%S}"
    shutil.move(str(folder), str(dest))
    return dest / path.name


# ---------------------------------------------------------------- tracking sheet
def track(action, *args):
    """Log into uploadDataTracking.xlsx (_tools/uploadDataTracking.py). Never breaks an upload."""
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "_tools"))
        import uploadDataTracking as tracking
        row = getattr(tracking, action)(*args)
        print(f"Tracking sheet updated (row {row})")
    except Exception as e:
        print(f"WARNING: tracking sheet not updated: {e}")


# ---------------------------------------------------------------- upload
def find_or_create_playlist(yt, name, privacy):
    if re.fullmatch(r"PL[\w-]{10,}", name):
        return name
    req = yt.playlists().list(part="snippet", mine=True, maxResults=50)
    while req:
        r = req.execute()
        for p in r.get("items", []):
            if p["snippet"]["title"].strip().lower() == name.strip().lower():
                return p["id"]
        req = yt.playlists().list_next(req, r)
    r = yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": name}, "status": {"privacyStatus": privacy}}).execute()
    print(f"Created playlist '{name}' ({r['id']})")
    return r["id"]


def upload_one(yt, cfg, path, args):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    log_file = path.with_suffix(".youtube.json")
    if log_file.exists() and not args.force:
        prev = json.loads(log_file.read_text(encoding="utf-8"))
        print(f"SKIP {path.name}: already uploaded -> {prev.get('url')} (use --force to re-upload)")
        return prev

    seconds, w, h = probe(path)
    is_short = bool(w and h and h > w and seconds and seconds <= 180)
    spec = short_spec(path) if is_short else None
    if spec:
        auto_title, base = short_title(spec["quote"]), spec["quote"].strip()
    else:   # a queued <n>video.mp4 is titled from its original build name (kept in its .info.json)
        original = tracking.read_info(path).get("source_name")
        auto_title, base = title_from_filename(Path(original) if original else path, seconds, is_short)
    title = (args.title or auto_title)[:100]
    description = build_description(cfg, base, seconds, args.description_file, short=spec)
    if is_short and "#Shorts" not in description:
        description = "#Shorts\n\n" + description
    privacy = args.privacy or cfg["privacy"]

    status = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": cfg["madeForKids"],
        "containsSyntheticMedia": cfg["containsSyntheticMedia"],
        "embeddable": True,
    }
    if args.publish_at:
        status["privacyStatus"] = "private"  # required for scheduled publishing
        status["publishAt"] = args.publish_at
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": load_tags(cfg),
            "categoryId": cfg["categoryId"],
            "defaultLanguage": cfg["defaultLanguage"],
            "defaultAudioLanguage": cfg["defaultLanguage"],
        },
        "status": status,
    }

    size_mb = path.stat().st_size / 1e6
    print(f"\n=== {path.name}  ({size_mb:.0f} MB, {duration_text(seconds)}, {w}x{h}{', Short' if is_short else ''})")
    print(f"Title:   {title}")
    print(f"Privacy: {status['privacyStatus']}" + (f"  publishAt={args.publish_at}" if args.publish_at else ""))
    print(f"Tags:    {len(body['snippet']['tags'])}")
    kind = None if args.no_archive else archive_kind(path)
    will_archive = kind is not None
    if will_archive:
        if path.parent.parent.resolve() == TO_UPLOAD.resolve():
            info = tracking.read_info(path)
            where = tracking.short_folder(path).name if kind == "Shorts" else info.get("video", "?")
            print(f"After upload: move {path.name} to archive\\{kind}\\{where}\\")
        else:
            what = f"{path.parent.name}\\" if kind == "Shorts" else path.name
            print(f"After upload: move {what} to archive\\{kind}\\{path.parent.name}\\")
    if args.dry_run:
        print("--- description ---\n" + description + "\n--- (dry run, nothing uploaded)")
        return None

    media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=16 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media, notifySubscribers=True)
    response, retries, t0 = None, 0, time.time()
    while response is None:
        try:
            st, response = req.next_chunk()
            if st:
                pct = st.progress() * 100
                el = time.time() - t0
                eta = el / st.progress() - el if st.progress() else 0
                print(f"  {pct:5.1f}%  elapsed {el/60:4.1f} min  eta {eta/60:4.1f} min", flush=True)
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and retries < 8:
                retries += 1
                time.sleep(min(2 ** retries, 60))
                continue
            raise
        except (ConnectionError, TimeoutError, OSError) as e:
            if retries < 8:
                retries += 1
                print(f"  network error ({e}), retry {retries}", flush=True)
                time.sleep(min(2 ** retries, 60))
                continue
            raise
    if getattr(media, "_fd", None):  # MediaFileUpload keeps the file open; Windows can't move it otherwise
        media._fd.close()

    vid = response["id"]
    url = f"https://youtu.be/{vid}"
    print(f"UPLOADED: {url}  (studio: https://studio.youtube.com/video/{vid}/edit)")

    if args.thumbnail:
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(args.thumbnail)).execute()
            print(f"Thumbnail set: {args.thumbnail}")
        except HttpError as e:
            print(f"Thumbnail failed (channel may need phone verification): {e}")

    playlist = args.playlist or cfg.get("playlist")
    if playlist:
        try:
            pid = find_or_create_playlist(yt, playlist, "public")
            yt.playlistItems().insert(part="snippet", body={"snippet": {
                "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
            print(f"Added to playlist {playlist}")
        except HttpError as e:
            print(f"Playlist add failed: {e}")

    record = {"videoId": vid, "url": url, "title": title, "privacy": status["privacyStatus"],
              "publishAt": args.publish_at, "uploadedAt": dt.datetime.now().isoformat(timespec="seconds"),
              "file": path.name, "tags": body["snippet"]["tags"]}
    if spec:
        record["quote"] = spec["quote"]
    log_file.write_text(json.dumps(record, indent=2), encoding="utf-8")
    if will_archive:
        try:
            moved = archive_uploaded(path)
            if moved:
                path = moved
                print(f"Archived to {moved.parent}")
        except OSError as e:
            print(f"WARNING: could not move to archive\\{kind} ({e}); move it by hand, then run "
                  "python _tools/uploadDataTracking.py sync")
    track("log_upload", path, record)
    return record


def main():
    ap = argparse.ArgumentParser(description="ZenWarriorSounds YouTube uploader")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth", help="one-time browser sign-in (local listener)")
    sub.add_parser("auth-url", help="manual sign-in step 1: print URL")
    fin = sub.add_parser("auth-finish", help="manual sign-in step 2: paste redirected URL")
    fin.add_argument("redirected_url")
    sub.add_parser("whoami", help="show the authorized channel")
    up = sub.add_parser("upload")
    up.add_argument("target", help="'next-video' / 'next-short' (first ready-to-upload row in the sheet), "
                                   "'ready-videos' / 'ready-shorts' (all of them), a .mp4 or folder path, "
                                   "a VideoN name, 'latest', 'shorts' or 'short-latest'")
    up.add_argument("--no-archive", action="store_true", help="keep the uploaded file in finalVideos\\ instead of moving it to archive\\")
    up.add_argument("--privacy", choices=["private", "unlisted", "public"])
    up.add_argument("--publish-at", help="schedule, ISO 8601 UTC e.g. 2026-11-21T18:00:00Z")
    up.add_argument("--title")
    up.add_argument("--description-file")
    up.add_argument("--thumbnail")
    up.add_argument("--playlist", help="playlist name (created if missing) or PL... id")
    up.add_argument("--only", choices=["youtube", "instagram"], help="filter files in a folder")
    up.add_argument("--dry-run", action="store_true")
    up.add_argument("--force", action="store_true", help="re-upload even if already uploaded")
    args = ap.parse_args()
    cfg = load_defaults()

    if args.cmd == "auth":
        print_channel(youtube_client(cfg, interactive=True))
        return
    if args.cmd == "auth-url":
        manual_auth_start(cfg)
        return
    if args.cmd == "auth-finish":
        manual_auth_finish(cfg, args.redirected_url)
        print_channel(youtube_client(cfg))
        return
    if args.cmd == "whoami":
        print_channel(youtube_client(cfg))
        return

    files = resolve_videos(args.target)
    if args.only:
        files = [f for f in files if f"_{args.only}" in f.stem.lower()]
    if not files:
        sys.exit("No matching videos.")
    yt = None if args.dry_run else youtube_client(cfg)
    for f in files:
        try:
            upload_one(yt, cfg, f, args)
        except Exception as e:
            if not args.dry_run:
                track("log_failure", f, e)
            raise


if __name__ == "__main__":
    main()
