import json
import os
from datetime import datetime, timezone
from agents.ai_client import ask_text
from agents.config import METRICS_FILE, REPLIED_FILE, YT_CHANNEL_ID, load_channel_config
from agents.publisher_agent import get_youtube_service


def _load_json(path: str, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _craft_human_reply(comment_text: str, video_title: str, niche: str) -> str | None:
    prompt = (
        f"You run a '{niche}' YouTube Shorts channel. A viewer commented on '{video_title}':\n"
        f"\"{comment_text}\"\n\n"
        "Write a chill, humanized reply (1-2 natural sentences, zero robotic phrasing). "
        "If the comment is spam, hate speech, or a scam link, reply with exactly: SKIP"
    )
    reply = (ask_text(prompt) or "").strip()
    if not reply:
        return "Appreciate you watching! More coming very soon."
    if reply.upper() == "SKIP":
        return None
    return reply[:300]


def run_manager_agent() -> None:
    """Monitor YouTube channel metrics & post humanized replies to new viewer comments."""
    cfg = load_channel_config()
    niche = cfg.get("channel_niche") or cfg.get("video_type", "Gaming & Entertainment")
    youtube = get_youtube_service()

    ch_resp = youtube.channels().list(part="contentDetails,statistics", mine=not bool(YT_CHANNEL_ID), id=YT_CHANNEL_ID or None).execute()
    items = ch_resp.get("items", [])
    if not items:
        print("[ManagerAgent] No channel found.")
        return

    uploads_playlist = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    pl_resp = youtube.playlistItems().list(part="snippet", playlistId=uploads_playlist, maxResults=10).execute()
    video_ids = [v["snippet"]["resourceId"]["videoId"] for v in pl_resp.get("items", [])]
    if not video_ids:
        return

    stats_resp = youtube.videos().list(part="snippet,statistics", id=",".join(video_ids)).execute()
    metrics = [
        {
            "video_id": v["id"],
            "title": v["snippet"]["title"],
            "views": int(v["statistics"].get("viewCount", 0)),
            "likes": int(v["statistics"].get("likeCount", 0)),
            "comments": int(v["statistics"].get("commentCount", 0)),
        }
        for v in stats_resp.get("items", [])
    ]
    _save_json(METRICS_FILE, {"updated_at": datetime.now(timezone.utc).isoformat(), "videos": metrics})
    print(f"[ManagerAgent] Updated metrics for {len(metrics)} videos.")

    replied = set(_load_json(REPLIED_FILE, []))
    new_replies = 0
    for m in metrics[:5]:
        try:
            threads = youtube.commentThreads().list(part="snippet,replies", videoId=m["video_id"], maxResults=15, order="time").execute()
        except Exception:
            continue
        for th in threads.get("items", []):
            top = th["snippet"]["topLevelComment"]
            cid = top["id"]
            if cid in replied or th["snippet"].get("totalReplyCount", 0) > 0:
                continue
            text = top["snippet"].get("textDisplay", "")
            reply_text = _craft_human_reply(text, m["title"], niche)
            if reply_text:
                youtube.comments().insert(
                    part="snippet", body={"snippet": {"parentId": cid, "textOriginal": reply_text}}
                ).execute()
                new_replies += 1
                print(f"[ManagerAgent] Replied to {cid}: {reply_text}")
            replied.add(cid)

    _save_json(REPLIED_FILE, sorted(replied))
    print(f"[ManagerAgent] Done. Posted {new_replies} humanized replies.")


if __name__ == "__main__":
    run_manager_agent()
