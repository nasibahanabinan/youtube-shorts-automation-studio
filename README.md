# YouTube Shorts Automation Studio (Multi-Agent AI)

An open-source, fork-and-run **Multi-Agent AI YouTube Shorts Automation Studio** powered by **GitHub Actions**, **FFmpeg**, **faster-whisper**, **edge-tts**, **Gemini / OpenRouter Vision**, and **YouTube Data API v3**.

Fork this repository, connect your own YouTube channel in ~5 minutes, pick your **video style** and **schedule (or direct publish)**, and let GitHub Actions create, edit, caption, upload, and manage your YouTube Shorts 100% automatically.

---

## 5 Supported Video Modes (`video_type`)

| Mode (`video_type`) | What It Creates | Audio & Subtitles |
| :--- | :--- | :--- |
| **`gta6_stream_edit`** | **Split-Screen Streamer Edit:** Top HD streamer webcam (AI grid-cropped) + Bottom GTA 6 gameplay | Authentic streamer & game audio + **`faster-whisper`** bold colorful middle-seam subtitles |
| **`game_exploration`** | **Game Exploration & Lore Edit:** Full-vertical 1080×1920 gameplay & Vice City breakdowns | US English AI narration (`edge-tts`) + Top Hook HUD + synced pop captions |
| **`entertainment_explainer`** | **Movies & Entertainment Exploration:** Film trivia, retro Hollywood, pop-culture breakdowns | US English storytelling narration + motion pan/zoom + synced pop captions |
| **`wildlife_predator`** | **Wildlife Predator Exploration:** Hunting & survival breakdowns (lions, tigers, eagles, gators, sharks) | Intense NatGeo-style narration + predator visuals + atmospheric soundbed |
| **`custom_footage_explainer`** | **Custom Footage / Any Topic:** Use your own MP4/URL list (`CUSTOM_FOOTAGE_SOURCES` or `config/custom_sources.json`) or any `custom_topic` | Custom AI script + US English narration + Top Hook HUD + pop captions |

---

## Quick Start (Fork & Configure)

1. **Fork this repository** (`Use this template` or `Fork` in top-right).
2. **Set up YouTube Data API v3 & get your credentials:** Follow the step-by-step [Setup Guide](docs/SETUP_GUIDE.md).
3. **Add Repository Secrets** in your fork (`Settings → Secrets and variables → Actions`):
   - `YT_CLIENT_ID`
   - `YT_CLIENT_SECRET`
   - `YT_REFRESH_TOKEN`
   - `YT_CHANNEL_ID`
   - `GEMINI_API_KEY` *(Google AI Studio key OR OpenRouter `sk-or-...` key)*
   - *(Optional)* `YT_COOKIES_B64` *(base64-encoded `cookies.txt` if GitHub runner IPs hit YouTube bot checks)*
   - *(Optional)* `CUSTOM_FOOTAGE_SOURCES` *(JSON array of custom clips for `custom_footage_explainer`)*
4. **Pick your Video Mode & Schedule** in [`config/channel_config.json`](config/channel_config.json):
   - Set `"video_type"` to any of the 5 modes above.
   - Set `"videos_per_day"` (e.g. `3`), `"timezone_offset_hours"` (e.g. `6` for UTC+6 / `-5` for EST / `0` for UTC), and `"publish_slots"` (e.g. `["07:00", "14:00", "19:00"]`).
   - Set `"publish_mode"`:
     - `"scheduled"` — schedules every Short at your chosen time slots.
     - `"direct_public"` — publishes immediately as **Public** without scheduling.
     - `"first_now_rest_scheduled"` — publishes the 1st Short immediately and schedules the rest.
5. **Run Now or Automated Daily:**
   - Go to **Actions → Autonomous Multi-Mode YouTube Shorts Pipeline → Run workflow** to choose options right from the UI, **or** let the daily cron run automatically!

---

## Multi-Agent Pipeline Architecture

1. **`ResearchAgent` (`agents/research_agent.py`):** Collects fresh clips/imagery for the active `video_type` and skips already-published IDs tracked in `state/processed_ids.json`.
2. **`ProcessorAgent` (`agents/processor_agent.py`):** Detects peak-energy moments, overlays a `0–100%` coordinate grid so AI Vision locates streamer facecams & clean gameplay accurately, and formats to crisp `1080×1920` 30fps.
3. **`EditorAgent` (`agents/editor_agent.py`):** Either transcribes real streamer audio via `faster-whisper` for middle-seam subtitles (`gta6_stream_edit`) or generates cohesive exploration narration + synced `edge-tts` voiceover + HUD overlays.
4. **`AnalyzerAgent` (`agents/analyzer_agent.py`):** Verifies `1080×1920` resolution, duration, and audio/video streams before uploading.
5. **`PublisherAgent` (`agents/publisher_agent.py`):** Generates SEO titles/tags and uploads as **Scheduled** or **Direct Public**.
6. **`ManagerAgent` (`agents/manager_agent.py`):** Runs every 3 hours via [`youtube_manager.yml`](.github/workflows/youtube_manager.yml) to track video metrics and post natural replies to viewer comments.
