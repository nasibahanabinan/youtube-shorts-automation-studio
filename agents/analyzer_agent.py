import json
import os
import subprocess


def run_analyzer_agent(item: dict) -> dict:
    """Technical preflight QA check for 1080x1920 Shorts compliance."""
    issues = []
    if item.get("rights_confirmed") is not True:
        issues.append("Source rights were not confirmed.")
    path = item.get("final_path", "")
    if not path or not os.path.exists(path) or os.path.getsize(path) < 100_000:
        return {"approved": False, "issues": issues + ["Output file missing or too small"]}

    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", path],
            text=True,
        )
    )
    duration = float(probe["format"]["duration"])
    video = next((s for s in probe["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in probe["streams"] if s["codec_type"] == "audio"), None)
    if not video or not audio:
        issues.append("Video or audio stream is missing.")
    elif (int(video.get("width", 0)), int(video.get("height", 0))) != (1080, 1920):
        issues.append("Output is not 1080x1920 vertical.")
    if duration < 15 or duration > 115:
        issues.append(f"Duration outside Shorts target: {duration:.1f}s")

    approved = not issues
    print(f"[AnalyzerAgent] {item.get('id')} QA approved={approved}; issues={issues}")
    return {"approved": approved, "issues": issues}
