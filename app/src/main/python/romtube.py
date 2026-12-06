from fastapi import FastAPI, HTTPException, Body, Request
from fastapi.responses import HTMLResponse, StreamingResponse, Response, JSONResponse
from urllib.parse import quote
import urllib.request
import urllib.error
import hashlib
import struct
import zlib
import yt_dlp
import uvicorn
import random
import time
import json
import os
import re

app = FastAPI()

SUBS_FILE = "subscriptions.json"
LIBRARY_FILE = "library.json"
MEDIA_CACHE = {}
SB_CACHE = {}
ICON_CACHE = {}
CACHE_TTL = 1800

HOME_TOPICS = [
    "trending india",
    "new hindi songs 2026",
    "bangla natok 2026",
    "viral videos india",
    "bollywood hit songs",
    "hindi comedy videos",
    "new bengali songs",
    "gaming videos india",
    "south hindi dubbed full movie",
    "trending shorts india",
    "arijit singh hit songs",
    "interesting facts science",
]

LANG_NAMES = {
    "bn": "বাংলা (Bengali)",
    "hi": "हिन्दी (Hindi)",
    "en": "English",
    "ta": "தமிழ் (Tamil)",
    "te": "తెలుగు (Telugu)",
    "mr": "मराठी (Marathi)",
    "gu": "ગુજરાતી (Gujarati)",
    "kn": "ಕನ್ನಡ (Kannada)",
    "ml": "മലയാളം (Malayalam)",
    "pa": "ਪੰਜਾਬੀ (Punjabi)",
    "ur": "اردو (Urdu)",
    "ja": "日本語 (Japanese)",
    "ko": "한국어 (Korean)",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
    "ar": "العربية",
    "ru": "Русский",
    "pt": "Português",
    "id": "Bahasa Indonesia",
}

last_topic = None


def load_local_subs():
    if not os.path.exists(SUBS_FILE):
        return []
    try:
        with open(SUBS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("subscriptions"), list):
                return data["subscriptions"]
    except Exception:
        pass
    return []


def save_local_subs(subs: list):
    with open(SUBS_FILE, "w", encoding="utf-8") as f:
        json.dump(subs, f, ensure_ascii=False, indent=2)


def load_local_library():
    if not os.path.exists(LIBRARY_FILE):
        return {"history": [], "watch_later": []}
    try:
        with open(LIBRARY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return {
                    "history": data.get("history", []) if isinstance(data.get("history"), list) else [],
                    "watch_later": data.get("watch_later", []) if isinstance(data.get("watch_later"), list) else [],
                }
    except Exception:
        pass
    return {"history": [], "watch_later": []}


def save_local_library(history: list, watch_later: list):
    with open(LIBRARY_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {"history": history[:200], "watch_later": watch_later[:200]},
            f,
            ensure_ascii=False,
            indent=2,
        )


def generate_pwa_png(size: int) -> bytes:
    if size in ICON_CACHE:
        return ICON_CACHE[size]

    red_row = b"\xff\x00\x00\xff" * size
    cy = size * 0.5
    max_dy = size * 0.21
    x_left = int(size * 0.38)
    x_tip = size * 0.71
    y_top = int(cy - max_dy)
    y_bot = int(cy + max_dy)

    raw_rows = bytearray()
    for y in range(size):
        raw_rows.append(0)
        if y_top <= y <= y_bot:
            dy = abs(y - cy)
            x_right = int(x_tip - (dy / max_dy) * (x_tip - x_left))
            if x_right > x_left:
                row = bytearray(red_row)
                white_span = b"\xff\xff\xff\xff" * (x_right - x_left)
                row[x_left * 4 : x_right * 4] = white_span
                raw_rows.extend(row)
            else:
                raw_rows.extend(red_row)
        else:
            raw_rows.extend(red_row)

    def png_chunk(chunk_type: bytes, data: bytes) -> bytes:
        chunk = chunk_type + data
        return struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    compressed = zlib.compress(bytes(raw_rows), level=6)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", compressed)
        + png_chunk(b"IEND", b"")
    )
    ICON_CACHE[size] = png_bytes
    return png_bytes


@app.get("/", response_class=HTMLResponse)
def home():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.get("/manifest.json")
def pwa_manifest():
    manifest = {
        "id": "/",
        "name": "RomTube",
        "short_name": "RomTube",
        "description": "Ad-Free Local YouTube Player",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#ffffff",
        "theme_color": "#ff0000",
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
    }
    return JSONResponse(manifest, media_type="application/manifest+json")


@app.get("/icon-192.png")
def icon_192():
    return Response(content=generate_pwa_png(192), media_type="image/png")


@app.get("/icon-512.png")
def icon_512():
    return Response(content=generate_pwa_png(512), media_type="image/png")


@app.get("/sw.js")
def service_worker():
    js_code = """
const CACHE_NAME = 'romtube-shell-v1';
self.addEventListener('install', (event) => {
  self.skipWaiting();
});
self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
""".strip()
    return Response(content=js_code, media_type="application/javascript")


@app.get("/api/subscriptions")
def get_subscriptions():
    return {"subscriptions": load_local_subs()}


@app.post("/api/subscriptions")
def sync_subscriptions(payload: dict = Body(...)):
    subs = payload.get("subscriptions", [])
    if isinstance(subs, list):
        save_local_subs(subs)
    return {"subscriptions": load_local_subs()}


@app.get("/api/library")
def get_library():
    return load_local_library()


@app.post("/api/library")
def sync_library(payload: dict = Body(...)):
    current = load_local_library()
    history = payload.get("history", current["history"])
    watch_later = payload.get("watch_later", current["watch_later"])
    if isinstance(history, list) and isinstance(watch_later, list):
        save_local_library(history, watch_later)
    return load_local_library()


@app.get("/api/sponsorblock/{video_id}")
def get_sponsorblock_segments(video_id: str):
    now = time.time()
    cached = SB_CACHE.get(video_id)
    if cached and (now - cached["ts"] < CACHE_TTL):
        return {"segments": cached["segments"]}

    try:
        sha_prefix = hashlib.sha256(video_id.encode("utf-8")).hexdigest()[:4]
        cats = quote('["sponsor","selfpromo","interaction","intro","outro","music_offtopic"]')
        url = f"https://sponsor.ajay.app/api/skipSegments/{sha_prefix}?categories={cats}"
        req = urllib.request.Request(url, headers={"User-Agent": "RomTube/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            items = json.loads(raw)
            segments = []
            if isinstance(items, list):
                for entry in items:
                    if isinstance(entry, dict) and entry.get("videoID") == video_id:
                        for seg in entry.get("segments", []):
                            span = seg.get("segment")
                            if isinstance(span, list) and len(span) == 2:
                                segments.append({
                                    "uuid": seg.get("UUID") or f"{span[0]}_{span[1]}",
                                    "category": seg.get("category") or "sponsor",
                                    "start": float(span[0]),
                                    "end": float(span[1]),
                                })
            segments.sort(key=lambda x: x["start"])
            if len(SB_CACHE) > 60:
                SB_CACHE.pop(next(iter(SB_CACHE)), None)
            SB_CACHE[video_id] = {"ts": now, "segments": segments}
            return {"segments": segments}
    except Exception:
        SB_CACHE[video_id] = {"ts": now, "segments": []}
        return {"segments": []}


def pick_avatar(thumbs):
    if not thumbs or not isinstance(thumbs, list):
        return ""
    url = thumbs[-1].get("url", "")
    if url.startswith("//"):
        url = "https:" + url
    return url


def extract_vid_from_entry(entry: dict):
    vid = str(entry.get("id") or "").strip()
    if len(vid) == 11 and re.match(r"^[a-zA-Z0-9_-]{11}$", vid):
        return vid
    url = str(entry.get("url") or entry.get("webpage_url") or "")
    m = re.search(r"(?:watch\?v=|shorts/|youtu\.be/|embed/)([a-zA-Z0-9_-]{11})", url)
    return m.group(1) if m else None


def parse_entries(info: dict, limit: int = 20):
    default_channel = (
        info.get("channel") or info.get("uploader") or info.get("title") or "Unknown"
    ).replace(" - Videos", "").replace(" - Shorts", "").replace(" - Live", "")
    default_cid = info.get("channel_id") or (
        info.get("id") if str(info.get("id", "")).startswith("UC") else ""
    )
    default_handle = info.get("uploader_id") or ""

    results = []
    seen = set()

    def walk(entries, ch_name, cid, handle):
        for entry in entries or []:
            if not entry or len(results) >= limit:
                continue
            sub_entries = entry.get("entries")
            if isinstance(sub_entries, list):
                sub_ch = (
                    (entry.get("channel") or entry.get("uploader") or ch_name)
                    .replace(" - Videos", "")
                    .replace(" - Shorts", "")
                    .replace(" - Live", "")
                )
                sub_cid = entry.get("channel_id") or cid
                sub_handle = entry.get("uploader_id") or handle
                walk(sub_entries, sub_ch, sub_cid, sub_handle)
                continue

            vid = extract_vid_from_entry(entry)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            results.append({
                "id": vid,
                "title": entry.get("title", "No Title"),
                "channel": entry.get("channel") or entry.get("uploader") or ch_name,
                "channel_id": entry.get("channel_id") or cid,
                "channel_handle": entry.get("uploader_id") or handle,
                "duration": entry.get("duration_string", ""),
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            })

    walk(info.get("entries", []), default_channel, default_cid, default_handle)
    return results


def search_matching_channels(query: str, limit: int = 3):
    q = query.strip()
    if not q:
        return []

    ydl_opts = {
        "quiet": True,
        "extract_flat": True,
        "skip_download": True,
        "playlistend": limit,
    }
    channels = []
    seen = set()

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        if q.startswith("@") or (q.startswith("UC") and len(q) == 24 and " " not in q):
            url = (
                f"https://www.youtube.com/{q}"
                if q.startswith("@")
                else f"https://www.youtube.com/channel/{q}"
            )
            try:
                info = ydl.extract_info(url, download=False)
                cid = info.get("channel_id") or info.get("id") or q
                name = (
                    (info.get("channel") or info.get("uploader") or info.get("title") or q)
                    .replace(" - Videos", "")
                    .replace(" - Shorts", "")
                )
                handle = info.get("uploader_id") or (q if q.startswith("@") else "")
                channels.append({
                    "id": cid,
                    "name": name,
                    "handle": handle,
                    "avatar": pick_avatar(info.get("thumbnails")),
                })
                return channels
            except Exception:
                pass

        try:
            search_url = f"https://www.youtube.com/results?search_query={quote(q)}&sp=EgIQAg%253D%253D"
            info = ydl.extract_info(search_url, download=False)
            for entry in info.get("entries", []):
                if not entry:
                    continue
                cid = entry.get("channel_id") or entry.get("id") or ""
                if not cid or len(cid) == 11 or cid in seen:
                    continue
                seen.add(cid)
                name = entry.get("channel") or entry.get("title") or entry.get("uploader") or ""
                if not name:
                    continue
                channels.append({
                    "id": cid,
                    "name": name,
                    "handle": entry.get("uploader_id") or "",
                    "avatar": pick_avatar(entry.get("thumbnails")),
                })
                if len(channels) >= limit:
                    break
        except Exception:
            pass

    return channels


def fetch_channel_videos(target: str, limit: int = 20):
    q = target.strip()
    base_url = (
        f"https://www.youtube.com/{q}"
        if q.startswith("@")
        else f"https://www.youtube.com/channel/{q}"
    )
    ydl_opts = {
        "quiet": True,
        "extract_flat": True,
        "skip_download": True,
        "playlistend": limit,
    }
    results = []
    seen = set()

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        try:
            info = ydl.extract_info(base_url, download=False)
            for item in parse_entries(info, limit):
                if item["id"] not in seen:
                    seen.add(item["id"])
                    results.append(item)
        except Exception:
            pass

        if len(results) < limit:
            for suffix in ("/videos", "/shorts"):
                if len(results) >= limit:
                    break
                try:
                    info = ydl.extract_info(base_url + suffix, download=False)
                    for item in parse_entries(info, limit):
                        if item["id"] not in seen:
                            seen.add(item["id"])
                            results.append(item)
                            if len(results) >= limit:
                                break
                except Exception:
                    pass

    return results


def fetch_videos(query: str, limit: int = 20):
    q = query.strip()
    if q.startswith("@") or (q.startswith("UC") and len(q) == 24 and " " not in q):
        ch_vids = fetch_channel_videos(q, limit)
        if ch_vids:
            return ch_vids

    ydl_opts = {
        "quiet": True,
        "extract_flat": True,
        "skip_download": True,
        "playlistend": limit,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{q}", download=False)
        return parse_entries(info, limit)


def format_lang_label(lang_code: str, note: str, is_original: bool):
    base = (lang_code or "").split("-")[0].lower()
    name = LANG_NAMES.get(base)
    if not name:
        clean_note = re.sub(
            r"\b(low|medium|high|ultralow|tiny|drc|original|dubbed)\b",
            "",
            note or "",
            flags=re.I,
        ).strip(" ,()-")
        if clean_note:
            name = clean_note
        elif lang_code:
            name = lang_code.upper()
        else:
            name = "Default Audio"
    if is_original and "Original" not in name:
        return f"{name} (Original)"
    return name


def extract_media(video_id: str, force_refresh: bool = False):
    now = time.time()
    cached = MEDIA_CACHE.get(video_id)
    if not force_refresh and cached and (now - cached["ts"] < CACHE_TTL):
        return cached["data"]

    url = f"https://www.youtube.com/watch?v={video_id}"
    client_attempts = [
        {"youtube": {"player_client": ["android", "ios", "web_safari"]}},
        {"youtube": {"player_client": ["android_vr", "tv", "mweb"]}},
        None,
    ]
    info = None
    formats = []
    last_err = None
    for ext_args in client_attempts:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "socket_timeout": 15,
            "retries": 2,
        }
        if ext_args:
            ydl_opts["extractor_args"] = ext_args
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                cand = ydl.extract_info(url, download=False)
                cand_formats = cand.get("formats", []) if isinstance(cand, dict) else []
                if cand_formats:
                    info = cand
                    formats = cand_formats
                    break
        except Exception as e:
            last_err = e
            continue
    if not info or not formats:
        raise last_err or RuntimeError("No playable formats returned by yt-dlp")
    if info:

        combined_url = None
        combined_ext = "mp4"
        for f in reversed(formats):
            furl = f.get("url") or ""
            if f.get("vcodec") != "none" and f.get("acodec") != "none" and furl:
                if ".m3u8" not in furl and f.get("ext") == "mp4":
                    combined_url = furl
                    combined_ext = "mp4"
                    break
                if not combined_url:
                    combined_url = furl
                    combined_ext = f.get("ext") or "mp4"

        video_by_res = {}
        for f in formats:
            furl = f.get("url") or ""
            if f.get("vcodec") != "none" and furl:
                w = f.get("width")
                h = f.get("height")
                res_p = min(int(w), int(h)) if (w and h) else (int(h) if h else 0)
                if res_p < 100 or res_p > 1500:
                    continue

                ext = f.get("ext") or ""
                vcodec = f.get("vcodec") or ""
                acodec = f.get("acodec") or "none"
                proto = f.get("protocol") or ""
                is_direct = proto in ("https", "http") and ".m3u8" not in furl
                has_audio = acodec != "none"

                score = 0
                if is_direct:
                    score += 200
                if has_audio:
                    score += 80
                if ext == "mp4":
                    score += 20
                if "avc1" in vcodec:
                    score += 10
                score += (f.get("tbr") or 0) / 10000.0

                prev = video_by_res.get(res_p)
                if not prev or score > prev["score"]:
                    video_by_res[res_p] = {
                        "height": res_p,
                        "label": f"{res_p}p",
                        "url": furl,
                        "ext": ext or "mp4",
                        "has_audio": has_audio,
                        "score": score,
                    }

        video_qualities = [
            {
                "height": item["height"],
                "label": item["label"],
                "url": item["url"],
                "has_audio": item["has_audio"],
            }
            for item in sorted(video_by_res.values(), key=lambda x: x["height"])
        ]

        if not video_qualities and combined_url:
            video_qualities = [{
                "height": 360,
                "label": "360p",
                "url": combined_url,
                "has_audio": True,
            }]

        audio_tracks_map = {}
        for f in formats:
            furl = f.get("url") or ""
            if f.get("vcodec") == "none" and f.get("acodec") != "none" and furl:
                lang = str(f.get("language") or "").strip()
                if lang.lower().endswith("-desc"):
                    continue
                note = str(f.get("format_note") or "").strip()
                lang_pref = f.get("language_preference")
                is_original = (isinstance(lang_pref, (int, float)) and lang_pref > 0) or (
                    "original" in note.lower()
                )

                key = lang.lower() if lang else (note.lower() if note else "default")
                ext = f.get("ext") or "m4a"
                abr = f.get("abr") or f.get("tbr") or 0
                proto = f.get("protocol") or ""
                is_direct = proto in ("https", "http") and ".m3u8" not in furl

                score = (
                    (300 if is_direct else 0)
                    + (100 if ext == "m4a" else 50)
                    + (abr / 10.0)
                )
                prev = audio_tracks_map.get(key)
                if not prev or score > prev["score"]:
                    audio_tracks_map[key] = {
                        "id": key,
                        "lang": lang or "default",
                        "label": format_lang_label(lang, note, is_original),
                        "url": furl,
                        "ext": ext,
                        "is_original": is_original,
                        "score": score,
                    }

        sorted_audio = sorted(
            audio_tracks_map.values(),
            key=lambda x: (0 if x["is_original"] else 1, x["label"]),
        )

        audio_tracks = [
            {
                "id": t["id"],
                "lang": t["lang"],
                "label": t["label"],
                "url": t["url"],
                "ext": t["ext"],
                "is_original": t["is_original"],
            }
            for t in sorted_audio
        ]

        if not audio_tracks and combined_url:
            audio_tracks = [{
                "id": "default",
                "lang": "default",
                "label": "Default Audio",
                "url": combined_url,
                "ext": combined_ext,
                "is_original": True,
            }]

        default_audio_url = audio_tracks[0]["url"] if audio_tracks else combined_url
        default_audio_ext = audio_tracks[0]["ext"] if audio_tracks else combined_ext

        result = {
            "title": info.get("title") or f"video_{video_id}",
            "channel": info.get("uploader") or info.get("channel"),
            "channel_id": info.get("channel_id") or "",
            "channel_handle": info.get("uploader_id") or "",
            "duration": info.get("duration_string") or "",
            "thumbnail": info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            "video_url": combined_url or (video_qualities[0]["url"] if video_qualities else None),
            "video_has_audio": bool(combined_url),
            "video_ext": combined_ext,
            "audio_url": default_audio_url,
            "audio_ext": default_audio_ext,
            "video_qualities": video_qualities,
            "audio_tracks": audio_tracks,
            "headers": info.get("http_headers") or {"User-Agent": "Mozilla/5.0"},
        }

        if len(MEDIA_CACHE) > 25:
            oldest = next(iter(MEDIA_CACHE))
            MEDIA_CACHE.pop(oldest, None)
        MEDIA_CACHE[video_id] = {"ts": now, "data": result}
        return result


@app.get("/api/home")
def home_feed(limit: int = 20):
    global last_topic
    try:
        choices = [t for t in HOME_TOPICS if t != last_topic]
        topic = random.choice(choices)
        last_topic = topic
        videos = fetch_videos(topic, limit)
        random.shuffle(videos)
        return {"results": videos}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/search")
def search_videos(q: str, limit: int = 20, include_channels: int = 0):
    try:
        videos = fetch_videos(q, limit)
        channels = search_matching_channels(q, 3) if include_channels else []

        if include_channels and not channels and videos:
            ql = q.strip().lower()
            for v in videos:
                cname = (v.get("channel") or "").strip()
                cid = v.get("channel_id") or v.get("channel_handle") or cname
                if cname and (ql in cname.lower() or cname.lower() in ql):
                    channels.append({
                        "id": cid,
                        "name": cname,
                        "handle": v.get("channel_handle") or "",
                        "avatar": "",
                    })
                    break

        if channels:
            ch_target = channels[0].get("handle") or channels[0].get("id")
            if ch_target:
                ch_videos = fetch_channel_videos(ch_target, limit)
                if ch_videos:
                    seen = {v["id"] for v in ch_videos}
                    merged = ch_videos + [v for v in videos if v["id"] not in seen]
                    videos = merged[:limit]

        return {"channels": channels, "results": videos}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/subs_feed")
def subs_feed(payload: dict = Body(...)):
    subs = payload.get("subscriptions", [])
    if not subs:
        return {"results": []}

    all_videos = []
    seen = set()
    for ch in subs[:6]:
        target = ch.get("id") or ch.get("handle") or ch.get("name")
        if not target:
            continue
        try:
            vids = fetch_videos(target, 5)
            for v in vids:
                if v["id"] not in seen:
                    seen.add(v["id"])
                    all_videos.append(v)
        except Exception:
            continue

    return {"results": all_videos}


@app.get("/api/stream/{video_id}")
def get_streams(video_id: str):
    try:
        media = extract_media(video_id)
        return {
            "title": media["title"],
            "channel": media["channel"],
            "channel_id": media["channel_id"],
            "channel_handle": media["channel_handle"],
            "duration": media["duration"],
            "thumbnail": media["thumbnail"],
            "video_url": media["video_url"],
            "video_has_audio": media.get("video_has_audio", False),
            "audio_url": media["audio_url"],
            "video_qualities": media["video_qualities"],
            "audio_tracks": media["audio_tracks"],
        }
    except Exception as e:
        print("STREAM ERROR:", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/audio_stream/{video_id}")
def proxy_audio_stream(video_id: str, request: Request, lang: str = ""):
    try:
        media = extract_media(video_id)
        target_url = media["audio_url"]
        ext = media["audio_ext"]
        if lang:
            for t in media["audio_tracks"]:
                if t["id"] == lang or t["lang"] == lang:
                    target_url = t["url"]
                    ext = t["ext"]
                    break

        if not target_url:
            raise HTTPException(status_code=404, detail="Audio stream not found")

        req_headers = dict(media["headers"])
        range_header = request.headers.get("range")
        if range_header:
            req_headers["Range"] = range_header

        req = urllib.request.Request(target_url, headers=req_headers)
        try:
            upstream = urllib.request.urlopen(req, timeout=25)
        except urllib.error.HTTPError as he:
            if he.code == 403:
                media = extract_media(video_id, force_refresh=True)
                target_url = media["audio_url"]
                if lang:
                    for t in media["audio_tracks"]:
                        if t["id"] == lang or t["lang"] == lang:
                            target_url = t["url"]
                            ext = t["ext"]
                            break
                req_headers = dict(media["headers"])
                if range_header:
                    req_headers["Range"] = range_header
                upstream = urllib.request.urlopen(
                    urllib.request.Request(target_url, headers=req_headers), timeout=25
                )
            else:
                raise

        mime = "audio/webm" if ext == "webm" else "audio/mp4"
        resp_headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store",
        }
        for h_name in ("Content-Length", "Content-Range"):
            if upstream.headers.get(h_name):
                resp_headers[h_name] = upstream.headers[h_name]

        status_code = upstream.getcode() or (206 if range_header else 200)

        def stream_chunks():
            try:
                while True:
                    chunk = upstream.read(32768)
                    if not chunk:
                        break
                    yield chunk
            except (GeneratorExit, BrokenPipeError, ConnectionResetError):
                pass
            finally:
                try:
                    upstream.close()
                except Exception:
                    pass

        return StreamingResponse(
            stream_chunks(),
            status_code=status_code,
            media_type=mime,
            headers=resp_headers,
        )
    except Exception as e:
        print("AUDIO PROXY ERROR:", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/download/{video_id}")
def download_media(video_id: str, kind: str = "video", lang: str = ""):
    try:
        media = extract_media(video_id)
        if kind == "audio":
            target_url = media["audio_url"]
            ext = media["audio_ext"]
            if lang:
                for t in media["audio_tracks"]:
                    if t["id"] == lang or t["lang"] == lang:
                        target_url = t["url"]
                        ext = t["ext"]
                        break
            mime = "audio/mp4" if ext == "m4a" else "application/octet-stream"
        else:
            target_url = media["video_url"]
            ext = media["video_ext"]
            mime = "video/mp4" if ext == "mp4" else "application/octet-stream"

        if not target_url:
            raise HTTPException(status_code=404, detail="Download stream not found")

        req = urllib.request.Request(target_url, headers=media["headers"])
        upstream = urllib.request.urlopen(req, timeout=30)

        safe_ascii = (
            re.sub(r"[^a-zA-Z0-9_-]+", "_", media["title"]).strip("_")
            or f"romtube_{video_id}"
        )
        utf8_name = quote(f"{media['title']}.{ext}")
        resp_headers = {
            "Content-Disposition": f'attachment; filename="{safe_ascii}.{ext}"; filename*=UTF-8\'\'{utf8_name}'
        }
        if upstream.headers.get("Content-Length"):
            resp_headers["Content-Length"] = upstream.headers["Content-Length"]

        def stream_chunks():
            try:
                while True:
                    chunk = upstream.read(65536)
                    if not chunk:
                        break
                    yield chunk
            except (GeneratorExit, BrokenPipeError, ConnectionResetError):
                pass
            finally:
                try:
                    upstream.close()
                except Exception:
                    pass

        return StreamingResponse(stream_chunks(), media_type=mime, headers=resp_headers)
    except Exception as e:
        print("DOWNLOAD ERROR:", e)
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
