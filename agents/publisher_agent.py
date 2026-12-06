from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from agents.ai_client import ask_json
from agents.config import YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
from agents.research_agent import save_processed_id

DEFAULT_TAGS = {
    "gta6_stream_edit": ["GTA 6", "GTA 6 Gameplay", "GTA 6 Streamer", "Gaming", "Shorts"],
    "game_exploration": ["GTA 6", "Gaming Exploration", "Open World", "Games", "Shorts"],
    "entertainment_explainer": ["Movies", "Cinema", "Entertainment", "Film Facts", "Shorts"],
    "wildlife_predator": ["Wildlife", "Predators", "Nature", "Animals", "Shorts"],
    "custom_footage_explainer": ["Shorts", "Documentary", "Facts", "Trending", "Viral"],
}

CATEGORY_IDS = {
    "gta6_stream_edit": "20",       # Gaming
    "game_exploration": "20",       # Gaming
    "entertainment_explainer": "24",# Entertainment
    "wildlife_predator": "15",      # Pets & Animals / Nature
    "custom_footage_explainer": "22",
}


def get_youtube_service():
    if not (YT_CLIENT_ID and YT_CLIENT_SECRET and YT_REFRESH_TOKEN):
        raise RuntimeError("Missing YT_CLIENT_ID, YT_CLIENT_SECRET, or YT_REFRESH_TOKEN in GitHub Secrets.")
    creds = Credentials(
        token=None,
        refresh_token=YT_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YT_CLIENT_ID,
        client_secret=YT_CLIENT_SECRET,
        scopes=["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl"],
    )
    return build("youtube", "v3", credentials=creds)


def _generate_metadata(script: str, source_title: str, video_type: str) -> dict:
    prompt = (
        f"Generate high-CTR YouTube Shorts metadata for mode '{video_type}'.\n"
        f"Title Hint: {source_title}\nSpeech/Narration: {script[:400]}\n"
        "Title MUST be <= 85 chars, include 1 emoji + #Shorts + niche hashtags. "
        "Include a short engaging description and 10 tags.\n"
        'Return strict JSON: {"title": str, "description": str, "tags": [str]}'
    )
    res = ask_json(prompt)
    if res and res.get("title"):
        return res
    clean_t = source_title.strip()[:58] or "Viral YouTube Short"
    tags = DEFAULT_TAGS.get(video_type, DEFAULT_TAGS["custom_footage_explainer"])
    return {
        "title": f"{clean_t} 🔥 #Shorts",
        "description": f"{source_title}\n\n{script[:280]}\n\n#Shorts #{' #'.join(t.replace(' ', '') for t in tags[:4])}",
        "tags": tags,
    }


def _upload_with_status(youtube, file_path: str, snippet: dict, status: dict) -> str:
    request = youtube.videos().insert(
        part="snippet,status",
        body={"snippet": snippet, "status": status},
        media_body=MediaFileUpload(file_path, chunksize=4 * 1024 * 1024, resumable=True),
    )
    response = None
    while response is None:
        _, response = request.next_chunk()
    return response["id"]


def run_publisher_agent(item: dict, publish_at_utc: str | None = None, publish_now: bool = False) -> str:
    """Upload rendered Short to YouTube either immediately (Public) or Scheduled."""
    youtube = get_youtube_service()
    vtype = item.get("video_type", "gta6_stream_edit")
    meta = _generate_metadata(item.get("script", ""), item.get("hook_title", item.get("title", "")), vtype)
    snippet = {
        "title": meta["title"][:100],
        "description": meta["description"],
        "tags": meta.get("tags", [])[:15],
        "categoryId": CATEGORY_IDS.get(vtype, "22"),
    }

    if publish_now or not publish_at_utc:
        status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
        mode = "DIRECT PUBLIC"
    else:
        status = {"privacyStatus": "private", "publishAt": publish_at_utc, "selfDeclaredMadeForKids": False}
        mode = f"SCHEDULED ({publish_at_utc})"

    try:
        video_id = _upload_with_status(youtube, item["final_path"], snippet, status)
    except HttpError as error:
        print(f"[PublisherAgent] Primary status ({mode}) rejected ({error.resp.status}); retrying as PRIVATE...")
        video_id = _upload_with_status(
            youtube, item["final_path"], snippet, {"privacyStatus": "private", "selfDeclaredMadeForKids": False}
        )
        mode = "PRIVATE (Unverified OAuth Testing Mode — publish manually or add approved Test User)"

    save_processed_id(item["id"], video_id)
    print(f"[PublisherAgent] SUCCESS [{mode}]: https://youtube.com/shorts/{video_id}")
    return video_id
