"""One-time helper to generate YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, and YT_CHANNEL_ID."""
import json
import sys
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/get_youtube_token.py path/to/client_secret.json")
        sys.exit(1)

    secret_path = sys.argv[1]
    with open(secret_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    client_info = raw.get("installed") or raw.get("web") or {}

    flow = InstalledAppFlow.from_client_secrets_file(secret_path, SCOPES)
    creds = flow.run_local_server(port=8765, prompt="consent", access_type="offline")

    yt = build("youtube", "v3", credentials=creds)
    ch = yt.channels().list(part="id,snippet", mine=True).execute()
    items = ch.get("items") or []
    channel_id = items[0]["id"] if items else "NOT_FOUND_CREATE_YOUTUBE_CHANNEL_FIRST"
    channel_title = items[0]["snippet"]["title"] if items else "Unknown"

    print("\n=== COPY THESE INTO GITHUB REPO SECRETS ===")
    print(f"YT_CLIENT_ID     = {client_info.get('client_id', '')}")
    print(f"YT_CLIENT_SECRET = {client_info.get('client_secret', '')}")
    print(f"YT_REFRESH_TOKEN = {creds.refresh_token}")
    print(f"YT_CHANNEL_ID    = {channel_id}  ({channel_title})")
    print("==========================================\n")


if __name__ == "__main__":
    main()
