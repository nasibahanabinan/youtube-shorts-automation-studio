import json
import os
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(BASE_DIR, "config", "channel_config.json")
CUSTOM_SOURCES_FILE = os.path.join(BASE_DIR, "config", "custom_sources.json")
STATE_DIR = os.path.join(BASE_DIR, "state")
WORK_DIR = os.path.join(BASE_DIR, "work")

PROCESSED_FILE = os.path.join(STATE_DIR, "processed_ids.json")
REPLIED_FILE = os.path.join(STATE_DIR, "replied_comments.json")
METRICS_FILE = os.path.join(STATE_DIR, "channel_metrics.json")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

YT_CLIENT_ID = os.environ.get("YT_CLIENT_ID", "")
YT_CLIENT_SECRET = os.environ.get("YT_CLIENT_SECRET", "")
YT_REFRESH_TOKEN = os.environ.get("YT_REFRESH_TOKEN", "")
YT_CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "")

WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base.en")

VALID_VIDEO_TYPES = (
    "gta6_stream_edit",
    "game_exploration",
    "entertainment_explainer",
    "wildlife_predator",
    "custom_footage_explainer",
)

VALID_PUBLISH_MODES = (
    "scheduled",
    "direct_public",
    "first_now_rest_scheduled",
)

# Split layout geometry on 1080x1920 vertical canvas (used by gta6_stream_edit)
TOP_PANEL_H = 840
BOTTOM_PANEL_H = 1080
SEAM_Y = TOP_PANEL_H

DEFAULT_CONFIG = {
    "video_type": "gta6_stream_edit",
    "videos_per_day": 3,
    "publish_mode": "scheduled",
    "timezone_offset_hours": 6,
    "publish_slots": ["07:00", "14:00", "19:00"],
    "voice_name": "en-US-ChristopherNeural",
    "voice_rate": "+10%",
    "target_duration_seconds": 42,
    "custom_topic": "",
    "channel_niche": "Gaming & Entertainment",
    "streamer_queries": [
        "ishowspeed gta 6",
        "kaicenat gta 6",
        "xqc gta 6 reaction",
        "caseoh gta 6",
        "gta 6 streamer reaction",
    ],
    "gameplay_queries": [
        "gta 6 gameplay no commentary",
        "gta 6 vice city free roam gameplay",
        "gta 6 lucia jason cutscene gameplay",
    ],
    "entertainment_queries": [
        "classic cinema silent film chase",
        "retro hollywood behind the scenes film",
        "theater stage lights performance",
    ],
    "wildlife_queries": [
        "Panthera leo lion Serengeti",
        "Panthera tigris Bengal tiger",
        "Acinonyx jubatus cheetah hunting",
        "Haliaeetus leucocephalus bald eagle",
        "Carcharodon carcharias great white shark",
    ],
}


def load_channel_config() -> dict:
    """Load config/channel_config.json merged with defaults and environment overrides."""
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
            if isinstance(user_cfg, dict):
                cfg.update(user_cfg)
        except Exception as e:
            print(f"[Config] Warning reading channel_config.json: {e}")

    # Allow GitHub Actions workflow_dispatch or env overrides
    if os.environ.get("VIDEO_TYPE", "").strip():
        cfg["video_type"] = os.environ["VIDEO_TYPE"].strip()
    if os.environ.get("VIDEOS_PER_DAY", "").strip():
        cfg["videos_per_day"] = int(os.environ["VIDEOS_PER_DAY"].strip())
    if os.environ.get("PUBLISH_MODE", "").strip():
        cfg["publish_mode"] = os.environ["PUBLISH_MODE"].strip()
    if os.environ.get("TIMEZONE_OFFSET_HOURS", "").strip():
        cfg["timezone_offset_hours"] = float(os.environ["TIMEZONE_OFFSET_HOURS"].strip())
    if os.environ.get("PUBLISH_SLOTS", "").strip():
        raw_slots = [s.strip() for s in os.environ["PUBLISH_SLOTS"].split(",") if ":" in s]
        if raw_slots:
            cfg["publish_slots"] = raw_slots
    if os.environ.get("CUSTOM_TOPIC", "").strip():
        cfg["custom_topic"] = os.environ["CUSTOM_TOPIC"].strip()

    if cfg["video_type"] not in VALID_VIDEO_TYPES:
        print(f"[Config] Unknown video_type '{cfg['video_type']}', defaulting to 'gta6_stream_edit'")
        cfg["video_type"] = "gta6_stream_edit"
    if cfg["publish_mode"] not in VALID_PUBLISH_MODES:
        cfg["publish_mode"] = "scheduled"
    return cfg


def parse_publish_slots(slot_strings: list[str]) -> list[tuple[int, int]]:
    parsed = []
    for raw in slot_strings:
        try:
            h_str, m_str = str(raw).strip().split(":", 1)
            h, m = int(h_str), int(m_str)
            if 0 <= h <= 23 and 0 <= m <= 59:
                parsed.append((h, m))
        except Exception:
            continue
    return sorted(set(parsed)) or [(7, 0), (14, 0), (19, 0)]


def get_upcoming_publish_slots(
    count: int = 3,
    timezone_offset_hours: float = 6.0,
    publish_slots: list[str] | None = None,
) -> list[str]:
    """Return ISO-8601 UTC timestamps for the next `count` slots in user's local timezone."""
    tz = timezone(timedelta(hours=float(timezone_offset_hours)))
    now_local = datetime.now(tz)
    pairs = parse_publish_slots(publish_slots or DEFAULT_CONFIG["publish_slots"])

    slots: list[datetime] = []
    day_offset = 0
    while len(slots) < count:
        day = (now_local + timedelta(days=day_offset)).date()
        for hour, minute in pairs:
            dt_local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
            if dt_local > now_local + timedelta(minutes=10):
                slots.append(dt_local.astimezone(timezone.utc))
                if len(slots) == count:
                    break
        day_offset += 1
    return [s.strftime("%Y-%m-%dT%H:%M:%SZ") for s in slots]
