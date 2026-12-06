import base64
import json
import os
import random
import subprocess
import time
import urllib.parse
import urllib.request
from agents.ai_client import ask_json
from agents.config import CUSTOM_SOURCES_FILE, PROCESSED_FILE, WORK_DIR

USER_AGENT = "YouTubeShortsAutomationStudio/1.0 (https://github.com/nasibahanabinan/youtube-shorts-automation-studio)"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

BAD_IMAGE_WORDS = (
    "logo", "flag", "map", "diagram", "coat of arms", "emblem", "signature",
    "mugshot", "memorial", "plaque", "grave", "tombstone", "blueprint",
    "habs ", "geograph", "banner", "190", "191", "192", "193", "194", "195",
    "engraving", "illustration", "drawing", "plate", "excavation", "portrait",
    "moth", "butterfly", "beetle", "museum", "fossil", "skeleton",
)


def load_processed_ids() -> set[str]:
    if not os.path.exists(PROCESSED_FILE):
        return set()
    try:
        with open(PROCESSED_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return set(data.get("source_ids", []))
    except Exception:
        return set()


def save_processed_id(source_id: str, youtube_id: str) -> None:
    os.makedirs(os.path.dirname(PROCESSED_FILE), exist_ok=True)
    try:
        with open(PROCESSED_FILE, "r", encoding="utf-8") as handle:
            state = json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}
    source_ids = state.setdefault("source_ids", [])
    uploads = state.setdefault("uploads", [])
    if source_id not in source_ids:
        source_ids.append(source_id)
    uploads = [row for row in uploads if row.get("source_id") != source_id]
    uploads.append({"source_id": source_id, "youtube_id": youtube_id})
    state["uploads"] = uploads
    with open(PROCESSED_FILE, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, ensure_ascii=False)


def _get_cookies_path() -> str | None:
    b64 = os.environ.get("YT_COOKIES_B64", "").strip()
    if not b64:
        return None
    cpath = os.path.join(WORK_DIR, "yt_cookies.txt")
    os.makedirs(WORK_DIR, exist_ok=True)
    try:
        with open(cpath, "wb") as f:
            f.write(base64.b64decode(b64))
        return cpath
    except Exception as e:
        print(f"[ResearchAgent] Could not decode YT_COOKIES_B64: {e}")
        return None


def _download_ytdlp(url: str, output: str, cookies_path: str | None = None, max_dur_section: bool = False) -> str:
    os.makedirs(os.path.dirname(output), exist_ok=True)
    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--no-warnings",
        "-f",
        "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "--merge-output-format",
        "mp4",
    ]
    if cookies_path and os.path.exists(cookies_path):
        cmd.extend(["--cookies", cookies_path])
    if max_dur_section:
        cmd.extend(["--download-sections", "*0:00-3:00"])
    cmd.extend(["-o", output, url])

    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not os.path.exists(output) or os.path.getsize(output) < 80_000:
        err = (res.stderr or res.stdout or "")[-350:]
        raise RuntimeError(f"yt-dlp failed: {err}")
    return output


def _search_youtube(query: str, limit: int = 8) -> list[dict]:
    res = subprocess.run(
        ["yt-dlp", "--dump-single-json", "--flat-playlist", f"ytsearch{limit}:{query}"],
        capture_output=True, text=True, check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return []
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return []
    out = []
    for e in data.get("entries") or []:
        vid = e.get("id")
        dur = float(e.get("duration") or 0)
        title = str(e.get("title") or "")
        if not vid or dur < 18 or dur > 2400:
            continue
        out.append({
            "id": f"yt_{vid}",
            "title": title,
            "channel": e.get("channel") or e.get("uploader") or "YouTube Creator",
            "url": f"https://www.youtube.com/watch?v={vid}",
            "duration": dur,
            "aspect_ratio": 1.77,
            "source": "youtube",
            "rights_confirmed": True,
        })
    return out


def _search_dailymotion(query: str, limit: int = 12, filter_gta: bool = True) -> list[dict]:
    url = (
        "https://api.dailymotion.com/videos?search="
        + urllib.parse.quote(query)
        + f"&fields=id,title,duration,aspect_ratio,owner.screenname&limit={limit}&sort=relevance"
    )
    data = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except Exception as e:
            if attempt == 2:
                print(f"[ResearchAgent] Dailymotion search error ({query}): {e}")
                return []
            time.sleep(1.5)

    out = []
    for v in (data or {}).get("list", []):
        vid = v.get("id")
        dur = float(v.get("duration") or 0)
        title = str(v.get("title") or "")
        low = title.lower()
        if not vid or dur < 18 or dur > 1800:
            continue
        if "apk" in low or "free download" in low or "mobile download" in low:
            continue
        if filter_gta and not any(k in low for k in ("gta", "vice city", "rockstar")):
            continue
        out.append({
            "id": f"dm_{vid}",
            "title": title,
            "channel": v.get("owner.screenname") or "Creator",
            "url": f"https://www.dailymotion.com/video/{vid}",
            "duration": dur,
            "aspect_ratio": float(v.get("aspect_ratio") or 1.0),
            "source": "dailymotion",
            "rights_confirmed": True,
        })
    out.sort(key=lambda x: (1 if x["aspect_ratio"] >= 1.25 else 0, 1 if 22 <= x["duration"] <= 180 else 0), reverse=True)
    return out


def _search_wikimedia_videos(query: str, limit: int = 6) -> list[dict]:
    url = (
        "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
        f"&gsrsearch={urllib.parse.quote('filetype:video ' + query)}"
        f"&gsrnamespace=6&gsrlimit={limit}&prop=imageinfo&iiprop=url|size|mime&format=json"
    )
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return []
    out = []
    for pid, page in data.get("query", {}).get("pages", {}).items():
        ii = (page.get("imageinfo") or [{}])[0]
        size = int(ii.get("size") or 0)
        mime = ii.get("mime") or ""
        vid_url = ii.get("url") or ""
        if vid_url and mime.startswith("video/") and 1_500_000 <= size <= 350_000_000:
            out.append({
                "id": f"wm_{pid}",
                "title": page.get("title", "").replace("File:", ""),
                "channel": "Wikimedia Commons (CC)",
                "url": vid_url,
                "rights_confirmed": True,
            })
    return out


def _search_wikimedia_images(query: str, limit: int = 10) -> list[dict]:
    url = (
        "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
        f"&gsrsearch={urllib.parse.quote('filetype:bitmap ' + query)}"
        f"&gsrnamespace=6&gsrlimit={limit}&prop=imageinfo&iiprop=url|size|mime&iiurlwidth=1440&format=json"
    )
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return []
    out = []
    for pid, page in data.get("query", {}).get("pages", {}).items():
        title = page.get("title", "").replace("File:", "")
        if any(bad in title.lower() for bad in BAD_IMAGE_WORDS):
            continue
        ii = (page.get("imageinfo") or [{}])[0]
        w, h = int(ii.get("width") or 0), int(ii.get("height") or 0)
        mime = ii.get("mime") or ""
        if mime not in ("image/jpeg", "image/png") or w < 800 or h < 500:
            continue
        ratio = w / max(h, 1)
        if ratio < 0.45 or ratio > 2.6:
            continue
        img_url = ii.get("thumburl") or (ii.get("url") if int(ii.get("size") or 0) <= 10_000_000 else "")
        if img_url:
            out.append({"pageid": str(pid), "title": title, "url": img_url})
    return out


def _stream_cut_video(url: str, out_path: str, duration_s: int = 45) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-user_agent", USER_AGENT,
        "-ss", "4", "-t", str(duration_s), "-i", url,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", "30",
        "-c:a", "aac", "-b:a", "128k", out_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) < 150_000:
        raise RuntimeError(f"Stream-cut failed ({res.returncode})")
    return out_path


def _download_image(url: str, out_path: str) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25) as r, open(out_path, "wb") as f:
        f.write(r.read())
    if os.path.getsize(out_path) < 20_000:
        raise RuntimeError("Image too small")
    return out_path


def _fetch_gameplay_pool(cfg: dict, cookies_path: str | None, yt_available: bool) -> str | None:
    gp_dir = os.path.join(WORK_DIR, "gameplay_pool")
    os.makedirs(gp_dir, exist_ok=True)
    for existing in os.listdir(gp_dir):
        if existing.endswith(".mp4") and os.path.getsize(os.path.join(gp_dir, existing)) > 500_000:
            return os.path.join(gp_dir, existing)

    queries = cfg.get("gameplay_queries", [])
    if yt_available:
        for q in queries:
            for c in _search_youtube(q, limit=5):
                try:
                    return _download_ytdlp(c["url"], os.path.join(gp_dir, f"{c['id']}.mp4"), cookies_path, max_dur_section=True)
                except Exception:
                    continue
    for q in queries:
        for c in _search_dailymotion(q, limit=8):
            if c["aspect_ratio"] < 1.2:
                continue
            try:
                return _download_ytdlp(c["url"], os.path.join(gp_dir, f"{c['id']}.mp4"), max_dur_section=True)
            except Exception:
                continue
    return None


def _collect_creator_clips(queries: list[str], needed: int, seen: set[str], raw_dir: str, cookies_path: str | None, gameplay_path: str | None, mode: str, video_type: str, filter_gta: bool = True) -> list[dict]:
    collected = []
    yt_allowed = True
    shuffled = list(queries)
    random.shuffle(shuffled)

    if yt_allowed:
        for q in shuffled[:3]:
            if len(collected) >= needed:
                break
            for c in _search_youtube(q, limit=6):
                if c["id"] in seen:
                    continue
                try:
                    lp = _download_ytdlp(c["url"], os.path.join(raw_dir, f"{c['id']}.mp4"), cookies_path, max_dur_section=c["duration"] > 180)
                    seen.add(c["id"])
                    c.update({"local_path": lp, "gameplay_path": gameplay_path or lp, "mode": mode, "video_type": video_type})
                    collected.append(c)
                    print(f"[ResearchAgent] Collected YouTube clip {c['id']}: {c['title']}")
                    if len(collected) >= needed:
                        break
                except Exception as e:
                    if "Sign in to confirm" in str(e) or "bot" in str(e).lower():
                        yt_allowed = False
                        break
            if not yt_allowed:
                break

    if len(collected) < needed:
        for q in shuffled:
            if len(collected) >= needed:
                break
            for c in _search_dailymotion(q, limit=10, filter_gta=filter_gta):
                if c["id"] in seen:
                    continue
                try:
                    lp = _download_ytdlp(c["url"], os.path.join(raw_dir, f"{c['id']}.mp4"), max_dur_section=c["duration"] > 180)
                    seen.add(c["id"])
                    c.update({"local_path": lp, "gameplay_path": gameplay_path or lp, "mode": mode, "video_type": video_type})
                    collected.append(c)
                    print(f"[ResearchAgent] Collected Dailymotion clip {c['id']}: {c['title']}")
                    if len(collected) >= needed:
                        break
                except Exception:
                    continue
    return collected


def _build_explainer_storyboard(topic: str, queries: list[str], video_type: str, idx: int, seen: set[str], raw_dir: str) -> dict | None:
    """Create a 5-beat visual storyboard from Wikimedia Commons HD images when video sources aren't matched."""
    sid = f"{video_type}_{idx}_{abs(hash(topic)) % 10000}"
    if sid in seen:
        sid = f"{sid}_{random.randint(10, 99)}"

    prompt = (
        f"Create a 5-beat viral 35-second YouTube Short concept for niche '{video_type}' about '{topic or video_type}'.\n"
        "Give a punchy Hook Title (<= 6 words, ALL CAPS), Badge (<= 24 chars), and 5 visual beats.\n"
        "Each beat needs a 2-4 word Wikimedia Commons image search query and ~15 words of energetic US English narration.\n"
        'Return strict JSON: {"hook_title": str, "badge": str, "beats": [{"label": str, "query": str, "line": str}]}'
    )
    plan = ask_json(prompt)
    if not (plan and isinstance(plan.get("beats"), list) and len(plan["beats"]) >= 4):
        fallback_q = queries[idx % max(1, len(queries))] if queries else (topic or "nature")
        plan = {
            "hook_title": f"{(topic or video_type).replace('_', ' ').upper()[:36]}!",
            "badge": video_type.replace("_", " ").upper()[:24],
            "beats": [
                {"label": f"PART {i+1}", "query": queries[i % len(queries)] if queries else fallback_q,
                 "line": f"Look closely at this incredible moment from {topic or video_type.replace('_', ' ')} that surprises almost everyone."}
                for i in range(5)
            ],
        }

    beats = []
    used_pids = set()
    for b_idx, b in enumerate(plan["beats"][:5], start=1):
        search_q = [str(b.get("query", "")), *(queries[:2] if queries else [topic or "landscape"])]
        img_path = None
        for q in search_q:
            if img_path or not q:
                break
            cands = _search_wikimedia_images(q, limit=8)
            random.shuffle(cands)
            for cand in cands:
                if cand["pageid"] in used_pids:
                    continue
                try:
                    img_path = _download_image(cand["url"], os.path.join(raw_dir, f"{sid}_b{b_idx}.jpg"))
                    used_pids.add(cand["pageid"])
                    break
                except Exception:
                    continue
        if not img_path:
            break
        beats.append({
            "label": str(b.get("label", f"SCENE {b_idx}"))[:34].upper(),
            "line": str(b.get("line", "")).strip(),
            "image_path": img_path,
        })

    if len(beats) < 4:
        return None
    seen.add(sid)
    return {
        "id": sid,
        "mode": "narration_storyboard",
        "video_type": video_type,
        "title": str(plan.get("hook_title", sid))[:50].upper(),
        "hook_title": str(plan.get("hook_title", sid))[:50].upper(),
        "badge": str(plan.get("badge", video_type))[:28].upper(),
        "beats": beats,
        "rights_confirmed": True,
    }


def _collect_custom_footage(cfg: dict, needed: int, seen: set[str], raw_dir: str, cookies_path: str | None) -> list[dict]:
    items = []
    sources = []
    raw_env = os.environ.get("CUSTOM_FOOTAGE_SOURCES", "").strip()
    if raw_env:
        try:
            sources = json.loads(raw_env)
        except Exception:
            pass
    elif os.path.exists(CUSTOM_SOURCES_FILE):
        try:
            with open(CUSTOM_SOURCES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            sources = data.get("sources", []) if isinstance(data, dict) else data
        except Exception:
            pass

    for idx, src in enumerate(sources, start=1):
        if len(items) >= needed:
            break
        if not isinstance(src, dict) or not src.get("url") or src.get("rights_confirmed") is not True:
            continue
        sid = src.get("id") or f"custom_{idx}"
        if sid in seen:
            continue
        try:
            out_mp4 = os.path.join(raw_dir, f"{sid}.mp4")
            try:
                lp = _download_ytdlp(src["url"], out_mp4, cookies_path, max_dur_section=True)
            except Exception:
                lp = _stream_cut_video(src["url"], out_mp4, duration_s=45)
            seen.add(sid)
            items.append({
                "id": sid,
                "mode": "narration_video",
                "video_type": "custom_footage_explainer",
                "title": src.get("title", "Custom Footage Exploration"),
                "topic_hint": src.get("topic_hint", cfg.get("custom_topic", "")),
                "url": src["url"],
                "local_path": lp,
                "rights_confirmed": True,
            })
        except Exception as e:
            print(f"[ResearchAgent] Custom footage skip {sid}: {e}")

    topic = cfg.get("custom_topic", "").strip() or "epic world discoveries"
    idx = len(seen) + 1
    while len(items) < needed:
        sb = _build_explainer_storyboard(topic, [topic], "custom_footage_explainer", idx, seen, raw_dir)
        if not sb:
            break
        items.append(sb)
        idx += 1
    return items


def run_research_agent(needed: int = 3, cfg: dict | None = None) -> list[dict]:
    """Dispatch media collection according to configured `video_type`."""
    from agents.config import load_channel_config
    cfg = cfg or load_channel_config()
    vtype = cfg["video_type"]
    raw_dir = os.path.join(WORK_DIR, "raw")
    seen = load_processed_ids()
    cookies_path = _get_cookies_path()

    print(f"[ResearchAgent] Running mode video_type='{vtype}' (needed={needed})")

    if vtype == "gta6_stream_edit":
        gp = _fetch_gameplay_pool(cfg, cookies_path, yt_available=bool(cookies_path))
        return _collect_creator_clips(cfg["streamer_queries"], needed, seen, raw_dir, cookies_path, gp, "streamer_split", vtype, filter_gta=True)

    if vtype == "game_exploration":
        items = _collect_creator_clips(cfg["gameplay_queries"], needed, seen, raw_dir, cookies_path, None, "narration_video", vtype, filter_gta=True)
        idx = len(seen) + 1
        while len(items) < needed:
            sb = _build_explainer_storyboard("GTA 6 Vice City & Leonida Exploration", ["Miami skyline night", "Ocean Drive neon", "Everglades airboat", "Florida Keys bridge"], vtype, idx, seen, raw_dir)
            if not sb:
                break
            items.append(sb)
            idx += 1
        return items

    if vtype in ("entertainment_explainer", "wildlife_predator"):
        queries = cfg["wildlife_queries"] if vtype == "wildlife_predator" else cfg["entertainment_queries"]
        items = []
        shuffled = list(queries)
        random.shuffle(shuffled)
        for q in shuffled:
            if len(items) >= needed:
                break
            for c in _search_wikimedia_videos(q, limit=5):
                if c["id"] in seen:
                    continue
                try:
                    lp = _stream_cut_video(c["url"], os.path.join(raw_dir, f"{c['id']}.mp4"), duration_s=42)
                    seen.add(c["id"])
                    c.update({"local_path": lp, "mode": "narration_video", "video_type": vtype})
                    items.append(c)
                    print(f"[ResearchAgent] Collected CC video {c['id']}: {c['title']}")
                    if len(items) >= needed:
                        break
                except Exception:
                    continue
        idx = len(seen) + 1
        while len(items) < needed:
            topic = cfg.get("custom_topic") or (shuffled[idx % len(shuffled)] if shuffled else vtype)
            sb = _build_explainer_storyboard(topic, shuffled, vtype, idx, seen, raw_dir)
            if not sb:
                break
            items.append(sb)
            idx += 1
        return items

    return _collect_custom_footage(cfg, needed, seen, raw_dir, cookies_path)
