# Step-by-Step Setup Guide (YouTube API v3 + GitHub Actions)

Follow these steps once after forking this repository so your own YouTube channel creates, schedules, and manages Shorts automatically.

---

## Step 1: Enable YouTube Data API v3 in Google Cloud

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a new project (e.g. `my-shorts-bot`).
2. Open **APIs & Services → Library**, search for **YouTube Data API v3**, and click **Enable**.
3. Open **APIs & Services → OAuth consent screen**:
   - Choose **External** → **Create**.
   - Fill in App Name, User Support Email, and Developer Contact Email.
   - Under **Test users**, click **+ Add users** and add the **exact Gmail address of your YouTube channel** *(critical: skipping this causes `Error 403: access_denied` when signing in)*.
4. Open **APIs & Services → Credentials → + Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**.
   - Click **Create**, then click **Download JSON** (`client_secret_...json`).

---

## Step 2: Generate Your YouTube Refresh Token & Channel ID

On your computer (with Python 3.10+ installed):

```bash
pip install -r requirements.txt
python scripts/get_youtube_token.py path/to/client_secret.json
```

1. A browser window opens — sign in with the Gmail that owns your YouTube channel and grant upload permissions.
2. The terminal prints 4 exact values:
   - `YT_CLIENT_ID`
   - `YT_CLIENT_SECRET`
   - `YT_REFRESH_TOKEN`
   - `YT_CHANNEL_ID`

*(Note: While your Google Cloud OAuth app is in **Testing** mode, videos uploaded with `public` status may require Test User approval or OAuth app publishing in Google Cloud Console before public viewers can watch them outside YouTube Studio.)*

---

## Step 3: Get a Free AI Key (`GEMINI_API_KEY`)

Pick **either**:
- **Google AI Studio (Free tier):** Create an API key at [aistudio.google.com](https://aistudio.google.com/) (`AIza...`), **OR**
- **OpenRouter:** Create a key at [openrouter.ai](https://openrouter.ai/) (`sk-or-...`) — automatically detected by `agents/ai_client.py`.

---

## Step 4: Add Secrets to Your GitHub Fork

In your forked GitHub repository, open **Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret Name | Required | Value |
| :--- | :---: | :--- |
| `YT_CLIENT_ID` | Yes | From Step 2 |
| `YT_CLIENT_SECRET` | Yes | From Step 2 |
| `YT_REFRESH_TOKEN` | Yes | From Step 2 |
| `YT_CHANNEL_ID` | Yes | From Step 2 |
| `GEMINI_API_KEY` | Yes | Google AI Studio (`AIza...`) or OpenRouter (`sk-or-...`) key |
| `YT_COOKIES_B64` | Optional | Base64 of exported `youtube.com` `cookies.txt` (`base64 -w0 cookies.txt`) for direct 1080p YouTube creator downloads from GitHub servers |
| `CUSTOM_FOOTAGE_SOURCES` | Optional | JSON array of custom video URLs for `custom_footage_explainer` mode |

---

## Step 5: Configure Schedule, Publish Mode & Video Type

Open [`config/channel_config.json`](../config/channel_config.json) and customize:

```json
{
  "video_type": "gta6_stream_edit",
  "videos_per_day": 3,
  "publish_mode": "scheduled",
  "timezone_offset_hours": 6,
  "publish_slots": ["07:00", "14:00", "19:00"]
}
```

- **Want scheduled uploads?** Set `"publish_mode": "scheduled"` and list your local `HH:MM` slots + `"timezone_offset_hours"` (e.g. `6` for Bangladesh UTC+6, `5.5` for India IST, `-5` for US EST).
- **Want immediate public uploads instead of scheduling?** Set `"publish_mode": "direct_public"`.
- **Want a different daily start time for the GitHub cron?** Edit `.github/workflows/daily_shorts_pipeline.yml` line 6 (`cron: "0 23 * * *"` is 23:00 UTC = 5:00 AM UTC+6).

---

## Step 6: Run & Verify

1. Open the **Actions** tab in your forked repo and click **Enable workflows** (if prompted on a new fork).
2. Click **Autonomous Multi-Mode YouTube Shorts Pipeline → Run workflow**.
3. Choose `video_type`, `count`, and `publish_mode` (`scheduled` or `direct_public`) and click **Run workflow**.
4. Check your **YouTube Studio → Content** once the job completes!
