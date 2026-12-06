import json
import math
import os
import struct
import subprocess
from PIL import Image, ImageDraw
from agents.ai_client import ask_json
from agents.config import BOTTOM_PANEL_H, TOP_PANEL_H, WORK_DIR


def probe_video(path: str) -> dict:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", path],
        text=True,
    )
    info = json.loads(out)
    vstream = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    return {
        "duration": float(info["format"]["duration"]),
        "width": int(vstream.get("width", 1920)),
        "height": int(vstream.get("height", 1080)),
        "has_audio": has_audio,
    }


def _find_peak_window(src: str, total_dur: float, target_dur: float, max_dur: float = 56.0) -> tuple[float, float]:
    if total_dur <= max_dur:
        return 0.0, round(total_dur, 2)
    win = min(target_dur, total_dur)
    min_start = 8 if total_dur > win + 12 else 0
    try:
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", src, "-ac", "1", "-ar", "4000", "-f", "s16le", "-"],
            stderr=subprocess.DEVNULL,
        )
        samples = struct.unpack(f"<{len(raw)//2}h", raw[: len(raw) - (len(raw) % 2)])
        sr = 4000
        sec_energies = [
            math.sqrt(sum(x * x for x in samples[s : s + sr]) / len(samples[s : s + sr]))
            for s in range(0, len(samples), sr) if samples[s : s + sr]
        ]
        w_secs = max(10, int(win))
        if len(sec_energies) > min_start + w_secs:
            best_i = min_start
            cur = sum(sec_energies[min_start : min_start + w_secs])
            best_sum = cur
            for i in range(min_start + 1, len(sec_energies) - w_secs + 1):
                cur += sec_energies[i + w_secs - 1] - sec_energies[i - 1]
                if cur > best_sum:
                    best_sum = cur
                    best_i = i
            return float(best_i), round(min(win, total_dur - best_i), 2)
    except Exception:
        pass
    start = max(float(min_start), round((total_dur - win) * 0.25, 2))
    return start, round(min(win, total_dur - start), 2)


def _pct_to_box(box: dict | None, w: int, h: int, fallback: tuple[int, int, int, int], max_w_pct: float = 100.0, min_h_pct: float = 12.0) -> tuple[int, int, int, int]:
    if not isinstance(box, dict):
        return fallback
    try:
        if "x_pct" in box or "w_pct" in box:
            xp, yp = float(box.get("x_pct", 0)), float(box.get("y_pct", 0))
            wp, hp = float(box.get("w_pct", 30)), float(box.get("h_pct", 35))
            if wp > max_w_pct or hp < min_h_pct or wp < 8:
                return fallback
            x, y, bw, bh = int(w * xp / 100.0), int(h * yp / 100.0), int(w * wp / 100.0), int(h * hp / 100.0)
        else:
            x, y, bw, bh = int(box.get("x", 0)), int(box.get("y", 0)), int(box.get("w", w)), int(box.get("h", h))
            if (bw / max(w, 1)) * 100.0 > max_w_pct or (bh / max(h, 1)) * 100.0 < min_h_pct:
                return fallback
        x = max(0, min(w - 80, x))
        y = max(0, min(h - 80, y))
        return x, y, max(80, min(w - x, bw)), max(80, min(h - y, bh))
    except Exception:
        return fallback


def _make_grid_sample(src_jpg: str, out_jpg: str) -> str:
    img = Image.open(src_jpg).convert("RGB")
    w, h = img.size
    draw = ImageDraw.Draw(img)
    for pct in range(10, 100, 10):
        x, y = int(w * pct / 100.0), int(h * pct / 100.0)
        draw.line([(x, 0), (x, h)], fill=(255, 255, 0), width=2)
        draw.line([(0, y), (w, y)], fill=(0, 255, 255), width=2)
        draw.text((x + 4, 6), f"x={pct}", fill=(255, 255, 0))
        draw.text((6, y + 4), f"y={pct}", fill=(0, 255, 255))
    img.save(out_jpg, quality=85)
    return out_jpg


def _analyze_layout(sample_jpg: str, w: int, h: int) -> dict:
    grid_jpg = sample_jpg.replace("_sample.jpg", "_grid.jpg")
    _make_grid_sample(sample_jpg, grid_jpg)
    is_landscape = w > h * 1.15
    if is_landscape:
        prompt = (
            f"This video frame is WIDESCREEN {w}x{h} with yellow x=10..90% and cyan y=10..90% grid lines.\n"
            "Classify into 'corner_facecam', 'streamer_only', or 'gameplay_only'.\n"
            "'streamer_box': tight box around ONLY the streamer webcam rectangle (exclude chat text above webcam).\n"
            "'gameplay_box': clean gameplay/action rectangle (w_pct>=60, h_pct>=70) excluding webcam.\n"
            'Return strict JSON: {"layout": str, "streamer_box": {"x_pct":int,"y_pct":int,"w_pct":int,"h_pct":int}, '
            '"gameplay_box": {"x_pct":int,"y_pct":int,"w_pct":int,"h_pct":int}}'
        )
    else:
        prompt = (
            f"This frame is VERTICAL {w}x{h} with yellow x=10..90% and cyan y=10..90% grid lines.\n"
            "Classify into 'vertical_split', 'streamer_only', or 'gameplay_only'.\n"
            "For 'vertical_split': keep streamer_box strictly y_pct <= 33 above baked middle captions; gameplay_box y_pct >= 46.\n"
            'Return strict JSON: {"layout": str, "streamer_box": {"x_pct":int,"y_pct":int,"w_pct":int,"h_pct":int}, '
            '"gameplay_box": {"x_pct":int,"y_pct":int,"w_pct":int,"h_pct":int}}'
        )

    res = ask_json(prompt, image_path=grid_jpg)
    if isinstance(res, dict) and res.get("layout"):
        if is_landscape and res["layout"] == "vertical_split":
            res["layout"] = "corner_facecam"
        return res
    if not is_landscape:
        return {"layout": "vertical_split", "streamer_box": {"x_pct": 0, "y_pct": 3, "w_pct": 100, "h_pct": 30}, "gameplay_box": {"x_pct": 0, "y_pct": 46, "w_pct": 100, "h_pct": 50}}
    return {"layout": "corner_facecam", "streamer_box": {"x_pct": 0, "y_pct": 12, "w_pct": 22, "h_pct": 30}, "gameplay_box": {"x_pct": 21, "y_pct": 0, "w_pct": 79, "h_pct": 100}}


def _process_streamer_split(item: dict, proc_dir: str, target_dur: float) -> dict:
    src, gameplay, vid = item["local_path"], item.get("gameplay_path") or item["local_path"], item["id"]
    meta = probe_video(src)
    w, h = meta["width"], meta["height"]
    ss, clip_dur = _find_peak_window(src, meta["duration"], target_dur)

    sample_jpg = os.path.join(proc_dir, f"{vid}_sample.jpg")
    subprocess.run(["ffmpeg", "-y", "-ss", f"{ss + clip_dur * 0.35:.2f}", "-i", src, "-frames:v", "1", "-q:v", "2", sample_jpg], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    info = _analyze_layout(sample_jpg, w, h)
    layout = str(info.get("layout", "vertical_split"))
    if layout == "gameplay_only":
        raise RuntimeError(f"Clip {vid} has no visible streamer webcam.")

    fx, fy, fw, fh = _pct_to_box(
        info.get("streamer_box"), w, h,
        (0, int(h * 0.03), w, int(h * 0.30)) if h >= w else (0, int(h * 0.12), int(w * 0.22), int(h * 0.30)),
        max_w_pct=48.0 if layout == "corner_facecam" else 100.0, min_h_pct=18.0,
    )
    if layout == "vertical_split" and fy + fh > int(h * 0.35):
        fh = max(64, int(h * 0.34) - fy)

    use_ext = (layout == "streamer_only") and (gameplay != src) and os.path.exists(gameplay)
    if use_ext:
        gm = probe_video(gameplay)
        gx, gy, gw, gh, gp_idx = 0, 0, gm["width"], gm["height"], "1:v"
    else:
        gx, gy, gw, gh = _pct_to_box(info.get("gameplay_box"), w, h, (0, int(h * 0.45), w, int(h * 0.50)) if h >= w else (int(w * 0.20), 0, int(w * 0.80), h))
        gp_idx = "0:v"
        if h >= w and gy < fy + fh:
            gy = min(h - 64, max(int(h * 0.44), fy + fh + int(h * 0.04)))
            gh = min(h - gy, int(h * 0.50))

    print(f"[ProcessorAgent] {vid} layout={layout} cam=({fx},{fy},{fw},{fh}) gp=({gx},{gy},{gw},{gh})")
    out_path = os.path.join(proc_dir, f"{vid}_ready.mp4")
    fc = (
        f"color=c=black:s=1080x1920:d={clip_dur:.2f}:r=30[canvas];"
        f"[0:v]crop={fw}:{fh}:{fx}:{fy},fps=30,scale=1080:{TOP_PANEL_H}:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:{TOP_PANEL_H},setsar=1,unsharp=5:5:0.70:5:5:0.0,eq=contrast=1.06:saturation=1.15[top_cam];"
        f"[{gp_idx}]crop={gw}:{gh}:{gx}:{gy},fps=30,scale=1080:{BOTTOM_PANEL_H}:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:{BOTTOM_PANEL_H},setsar=1,unsharp=5:5:0.65:5:5:0.0,eq=contrast=1.08:saturation=1.18[bot_gp];"
        f"[canvas][top_cam]overlay=0:0[c1];[c1][bot_gp]overlay=0:{TOP_PANEL_H},"
        f"drawbox=x=0:y={TOP_PANEL_H - 46}:w=1080:h=92:color=black@0.52:t=fill[vout]"
    )
    cmd = ["ffmpeg", "-y", "-ss", f"{ss:.2f}", "-t", f"{clip_dur:.2f}", "-i", src]
    if use_ext:
        cmd.extend(["-stream_loop", "-1", "-t", f"{clip_dur:.2f}", "-i", gameplay])
    cmd.extend(["-filter_complex", fc, "-map", "[vout]"])
    if meta["has_audio"]:
        cmd.extend(["-map", "0:a", "-c:a", "aac", "-b:a", "192k"])
    else:
        cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "2:a" if use_ext else "1:a", "-shortest", "-c:a", "aac"])
    cmd.extend(["-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30", "-g", "30", out_path])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    item["clean_path"] = out_path
    item["clean_duration"] = clip_dur
    return item


def _process_narration_video(item: dict, proc_dir: str, target_dur: float) -> dict:
    src, vid = item["local_path"], item["id"]
    meta = probe_video(src)
    ss, clip_dur = _find_peak_window(src, meta["duration"], target_dur)
    out_path = os.path.join(proc_dir, f"{vid}_ready.mp4")

    fc = (
        "[0:v]fps=30,scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:1920,setsar=1,eq=contrast=1.08:saturation=1.18:brightness=0.01,vignette=PI/6[vout]"
    )
    cmd = ["ffmpeg", "-y", "-ss", f"{ss:.2f}", "-t", f"{clip_dur:.2f}", "-i", src, "-filter_complex", fc, "-map", "[vout]"]
    if meta["has_audio"]:
        cmd.extend(["-map", "0:a", "-c:a", "aac", "-b:a", "192k"])
    else:
        cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "1:a", "-shortest", "-c:a", "aac"])
    cmd.extend(["-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30", "-g", "30", out_path])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    item["clean_path"] = out_path
    item["clean_duration"] = clip_dur
    return item


def _process_storyboard(item: dict, proc_dir: str) -> dict:
    vid = item["id"]
    clean_beats = []
    for idx, beat in enumerate(item["beats"], start=1):
        out_jpg = os.path.join(proc_dir, f"{vid}_b{idx}.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-i", beat["image_path"], "-vf", "scale='max(1440,iw)':'-2':flags=lanczos", "-q:v", "2", out_jpg],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        clean_beats.append({"label": beat["label"], "line": beat["line"], "image_path": out_jpg})
    item["beats"] = clean_beats
    item["clean_path"] = clean_beats[0]["image_path"]
    return item


def run_processor_agent(item: dict, cfg: dict | None = None) -> dict:
    """Process video/images into standardized 1080x1920 vertical format based on active mode."""
    target_dur = float((cfg or {}).get("target_duration_seconds", 42))
    proc_dir = os.path.join(WORK_DIR, "processed")
    os.makedirs(proc_dir, exist_ok=True)
    mode = item.get("mode", "streamer_split")

    if mode == "narration_storyboard":
        return _process_storyboard(item, proc_dir)
    if mode == "narration_video":
        return _process_narration_video(item, proc_dir, target_dur)
    return _process_streamer_split(item, proc_dir, target_dur)
