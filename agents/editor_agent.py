import asyncio
import math
import os
import struct
import subprocess
import wave
import edge_tts
import numpy as np
from faster_whisper import WhisperModel
from agents.ai_client import ask_json
from agents.config import SEAM_Y, WHISPER_MODEL, WORK_DIR

_MODEL_CACHE: dict[str, WhisperModel] = {}

PALETTE = [
    "&H00FFFFFF&",  # Crisp White
    "&H0033E0FF&",  # Bright Yellow
    "&H00FFEB4C&",  # Electric Cyan
    "&H006BFF6B&",  # Neon Green
    "&H00C850FF&",  # Hot Pink
]

SLANG_FIXES = {
    "chad": "chat",
    "dd": "gg",
    "dds": "GGs",
    "gg's": "GGs",
    "gda": "GTA",
    "lusia": "Lucia",
    "jasen": "Jason",
}

EXPLORATION_BRIEFS = {
    "game_exploration": "GTA 6 / Vice City open-world gameplay exploration & secret breakdown narrator",
    "entertainment_explainer": "movie, cinema history & pop-culture exploration storyteller",
    "wildlife_predator": "dramatic NatGeo-style wildlife hunting & predator survival narrator",
    "custom_footage_explainer": "high-retention viral YouTube Shorts documentary narrator",
}


def _get_whisper() -> WhisperModel:
    if WHISPER_MODEL not in _MODEL_CACHE:
        _MODEL_CACHE[WHISPER_MODEL] = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    return _MODEL_CACHE[WHISPER_MODEL]


def _probe_dur(path: str) -> float:
    return float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
            text=True,
        ).strip()
    )


def _format_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    return f"{h}:{m:02d}:{sec % 60:05.2f}"


def _transcribe_streamer_audio(src_mp4: str, wav_path: str) -> list[dict]:
    subprocess.run(["ffmpeg", "-y", "-i", src_mp4, "-vn", "-ac", "1", "-ar", "16000", wav_path], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with wave.open(wav_path, "rb") as wf:
        pcm = wf.readframes(wf.getnframes())
    audio_np = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    segments, _ = _get_whisper().transcribe(audio_np, language="en", word_timestamps=True, vad_filter=True, vad_parameters={"min_silence_duration_ms": 250})
    words = []
    for seg in segments:
        for w in seg.words or []:
            txt = (w.word or "").strip()
            if txt:
                words.append({"text": txt, "start": float(w.start), "end": float(w.end)})
    return words


def _polish_words_with_ai(words: list[dict], source_title: str) -> list[dict]:
    if not words:
        return words
    normalized = []
    for w in words:
        tok = w["text"].strip()
        bare = tok.lower().strip(".,!?\"'")
        if bare in SLANG_FIXES:
            punct = tok[len(tok.rstrip(".,!?\"'")):]
            tok = SLANG_FIXES[bare] + punct
        normalized.append({"text": tok, "start": w["start"], "end": w["end"]})
    words = normalized
    if len(words) > 140:
        return words
    raw_list = [w["text"] for w in words]
    prompt = (
        f"Clean ASR word tokens from gaming clip '{source_title}'. Tokens ({len(raw_list)}): {raw_list}\n"
        f"Fix gaming typos (Lucia, Jason, GTA, Leonida, chat, GGs). Return JSON {{\"tokens\": [...]}} with EXACTLY {len(raw_list)} strings."
    )
    res = ask_json(prompt)
    if res and isinstance(res.get("tokens"), list) and len(res["tokens"]) == len(words):
        return [{"text": str(t).strip() or o["text"], "start": o["start"], "end": o["end"]} for o, t in zip(words, res["tokens"])]
    return words


def _write_ass(words: list[dict], out_ass: str, max_dur: float, seam_y: int | None = None, hook_title: str = "", badge: str = "") -> None:
    if seam_y is not None:
        sub_style = "Style: Sub,Liberation Sans,76,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,6,3,5,40,40,0,1\n"
    else:
        sub_style = "Style: Sub,Liberation Sans,72,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,6,3,2,60,60,310,1\n"

    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"{sub_style}"
        "Style: HookTitle,Liberation Sans,50,&H0033E0FF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,4,2,8,45,45,58,1\n"
        "Style: Badge,Liberation Sans,30,&H00D8D8D8,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,2,0,1,3,1,8,45,45,134,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    end_all = _format_ass_time(max_dur - 0.04)
    if hook_title:
        lines.append(f"Dialogue: 2,0:00:00.00,{end_all},HookTitle,,0,0,0,,{hook_title.upper()[:52]}\n")
    if badge:
        lines.append(f"Dialogue: 2,0:00:00.00,{end_all},Badge,,0,0,0,,{badge.upper()[:38]}\n")

    groups, i = [], 0
    while i < len(words):
        w1 = words[i]
        if i + 1 < len(words) and (words[i + 1]["start"] - w1["end"]) < 0.20 and len(w1["text"] + " " + words[i + 1]["text"]) <= 13:
            groups.append([w1, words[i + 1]])
            i += 2
        else:
            groups.append([w1])
            i += 1

    red_words = {"NO", "HELL", "NAW", "DEAD", "KILL", "STOP", "PREDATOR", "HUNT", "AMBUSH", "SHOCKING", "CRAZY"}
    yellow_words = {"GTA", "GTA6", "CHAT", "BRO", "JASON", "LUCIA", "VICE", "GGS", "LION", "TIGER", "SHARK", "EAGLE"}

    for idx, ch in enumerate(groups):
        s = max(0.0, ch[0]["start"] - 0.03)
        if idx + 1 < len(groups):
            ns = max(0.0, groups[idx + 1][0]["start"] - 0.03)
            e = min(max(ch[-1]["end"] + 0.10, s + 0.20), ns - 0.01)
        else:
            e = min(ch[-1]["end"] + 0.30, max_dur - 0.04)
        if e <= s + 0.05:
            continue
        base_color = PALETTE[idx % len(PALETTE)]
        styled = []
        for w in ch:
            txt = w["text"].upper().replace("{", "").replace("}", "")
            clean = txt.strip(".,!?\"'—:")
            color = "&H003B3BFF&" if clean in red_words else ("&H0033E0FF&" if clean in yellow_words else base_color)
            styled.append(f"{{\\c{color}}}{txt}")
        pos_tag = (r"{\an5\pos(540," + str(seam_y) + r")\fscx108\fscy108\t(0,65,\fscx100\fscy100)}") if seam_y else r"{\fscx106\fscy106\t(0,60,\fscx100\fscy100)}"
        lines.append(f"Dialogue: 3,{_format_ass_time(s)},{_format_ass_time(e)},Sub,,0,0,0,,{pos_tag}{' '.join(styled)}\n")

    with open(out_ass, "w", encoding="utf-8") as f:
        f.writelines(lines)


async def _synth_tts(text: str, raw_mp3: str, voice_name: str, voice_rate: str) -> list[dict]:
    comm = edge_tts.Communicate(text, voice_name, rate=voice_rate, boundary="WordBoundary")
    words = []
    with open(raw_mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                s = chunk["offset"] / 10_000_000.0
                d = chunk["duration"] / 10_000_000.0
                words.append({"text": chunk["text"], "start": s, "end": s + d})
    return words


def _generate_synth_bed(out_wav: str, duration_s: float) -> None:
    sr = 44100
    n_samples = int(sr * (duration_s + 0.4))
    bass_freqs = [65.41, 51.91, 43.65, 49.00]
    fade = int(sr * 0.5)
    frames = bytearray()
    for i in range(n_samples):
        t = i / sr
        bf = bass_freqs[int(t // 2.0) % len(bass_freqs)]
        pulse = math.exp(-3.0 * ((t % 0.5) / 0.5))
        val = 0.35 * pulse * math.sin(2 * math.pi * bf * t) + 0.12 * math.sin(2 * math.pi * bf * 2 * t)
        env = min(1.0, i / fade) * min(1.0, max(0.0, (n_samples - i) / fade))
        frames.extend(struct.pack("<h", int(max(-0.9, min(0.9, val * env)) * 32767)))
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def _edit_streamer_split(item: dict, edit_dir: str) -> dict:
    vid, src, dur = item["id"], item["clean_path"], float(item["clean_duration"])
    words = _polish_words_with_ai(_transcribe_streamer_audio(src, os.path.join(edit_dir, f"{vid}_asr.wav")), item.get("title", ""))
    transcript = " ".join(w["text"] for w in words).strip()
    ass_path = os.path.join(edit_dir, f"{vid}_seam.ass")
    _write_ass(words, ass_path, dur, seam_y=SEAM_Y)
    out_mp4 = os.path.join(edit_dir, f"{vid}_final.mp4")
    ass_esc = ass_path.replace("\\", "/").replace(":", "\\:")
    subprocess.run(
        ["ffmpeg", "-y", "-i", src, "-vf", f"ass='{ass_esc}'", "-af", "loudnorm=I=-14:TP=-1.0:LRA=11",
         "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{dur:.2f}", out_mp4],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    item.update({"final_path": out_mp4, "script": transcript or item.get("title", ""), "hook_title": item.get("title", "")})
    return item


def _edit_narration_video(item: dict, edit_dir: str, cfg: dict) -> dict:
    vid, src, dur = item["id"], item["clean_path"], float(item["clean_duration"])
    vtype = item.get("video_type", "game_exploration")
    role_desc = EXPLORATION_BRIEFS.get(vtype, EXPLORATION_BRIEFS["custom_footage_explainer"])
    hint = item.get("topic_hint") or item.get("title", "")

    sheet = os.path.join(edit_dir, f"{vid}_sheet.jpg")
    subprocess.run(["ffmpeg", "-y", "-i", src, "-vf", "fps=0.25,scale=360:640,tile=3x3", "-frames:v", "1", sheet], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    target_words = max(45, min(95, int(dur * 2.1)))
    prompt = (
        f"You are a {role_desc}. Source context: '{hint}' ({dur:.1f}s).\n"
        f"Write a punchy HOOK TITLE (<=6 words, ALL CAPS) and cohesive ~{target_words}-word US English exploration voiceover.\n"
        'Return strict JSON: {"hook_title": str, "script": str}'
    )
    res = ask_json(prompt, image_path=sheet) or {}
    hook_title = str(res.get("hook_title") or item.get("title", "EXPLORATION BREAKDOWN"))[:48].upper()
    script = str(res.get("script") or f"Watch closely as we break down {hint}. Every frame reveals surprising details most people completely miss. Drop a comment below!").strip()

    raw_vo = os.path.join(edit_dir, f"{vid}_vo_raw.mp3")
    words = asyncio.run(_synth_tts(script, raw_vo, cfg["voice_name"], cfg["voice_rate"]))
    raw_dur = _probe_dur(raw_vo)
    tempo = max(1.0, min(1.35, raw_dur / max(10.0, dur - 0.8)))
    final_vo = os.path.join(edit_dir, f"{vid}_vo.mp3")
    subprocess.run(
        ["ffmpeg", "-y", "-i", raw_vo, "-af", f"atempo={tempo:.4f},adelay=250|250,loudnorm=I=-15:TP=-1.5:LRA=11", "-b:a", "192k", final_vo],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    shifted = [{"text": w["text"], "start": w["start"] / tempo + 0.25, "end": w["end"] / tempo + 0.25} for w in words]
    ass_path = os.path.join(edit_dir, f"{vid}_subs.ass")
    _write_ass(shifted, ass_path, dur, seam_y=None, hook_title=hook_title, badge=vtype.replace("_", " ").upper())

    ass_esc = ass_path.replace("\\", "/").replace(":", "\\:")
    fc = (
        f"[0:v]drawbox=x=0:y=0:w=1080:h=215:color=black@0.65:t=fill,ass='{ass_esc}'[vout];"
        f"[1:a]apad=whole_dur={dur:.2f},asplit=2[vo_sc][vo_mix];"
        f"[0:a]volume=0.22[bg];[bg][vo_sc]sidechaincompress=threshold=0.03:ratio=4:attack=30:release=300[ducked];"
        f"[ducked][vo_mix]amix=inputs=2:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11[aout]"
    )
    out_mp4 = os.path.join(edit_dir, f"{vid}_final.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-i", src, "-i", final_vo, "-filter_complex", fc, "-map", "[vout]", "-map", "[aout]",
         "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{dur:.2f}", out_mp4],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    item.update({"final_path": out_mp4, "script": script, "hook_title": hook_title})
    return item


def _edit_storyboard(item: dict, edit_dir: str, cfg: dict) -> dict:
    vid, beats = item["id"], item["beats"]
    gap_mp3 = os.path.join(edit_dir, f"{vid}_gap.mp3")
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "0.14", "-c:a", "libmp3lame", "-q:a", "4", gap_mp3], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    all_words, beat_windows, concat_inputs, cursor = [], [], [], 0.0
    for idx, b in enumerate(beats):
        bm = os.path.join(edit_dir, f"{vid}_b{idx+1}_vo.mp3")
        bw = asyncio.run(_synth_tts(b["line"], bm, cfg["voice_name"], cfg["voice_rate"]))
        bd = _probe_dur(bm)
        for w in bw:
            all_words.append({"text": w["text"], "start": w["start"] + cursor, "end": w["end"] + cursor})
        concat_inputs.append(bm)
        start_t = cursor
        cursor += bd
        if idx < len(beats) - 1:
            concat_inputs.append(gap_mp3)
            cursor += 0.14
        else:
            cursor += 0.40
        beat_windows.append({"start": start_t, "end": cursor, "dur": cursor - start_t, "image_path": b["image_path"]})

    total_dur = cursor
    vlist = os.path.join(edit_dir, f"{vid}_volist.txt")
    with open(vlist, "w", encoding="utf-8") as f:
        for p in concat_inputs:
            f.write(f"file '{p.replace(chr(92), '/')}'\n")
    vo_mp3 = os.path.join(edit_dir, f"{vid}_vo.mp3")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", vlist, "-af", f"apad=whole_dur={total_dur:.3f},loudnorm=I=-15:TP=-1.5:LRA=11", "-t", f"{total_dur:.3f}", "-b:a", "192k", vo_mp3], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    xfade_d, clips = 0.25, []
    for idx, bw in enumerate(beat_windows):
        dur_c = bw["dur"] + (xfade_d if idx < len(beat_windows) - 1 else 0.0)
        cm = os.path.join(edit_dir, f"{vid}_sc_{idx+1}.mp4")
        frames = max(30, int(round(dur_c * 30)))
        vf = f"scale=1620:2880:force_original_aspect_ratio=increase,crop=1620:2880,setsar=1,eq=contrast=1.10:saturation=1.20,zoompan=z='1.0+0.10*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,vignette=PI/6,format=yuv420p"
        subprocess.run(["ffmpeg", "-y", "-i", bw["image_path"], "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-t", f"{dur_c:.3f}", cm], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        clips.append(cm)

    stitched = os.path.join(edit_dir, f"{vid}_stitched.mp4")
    cmd = ["ffmpeg", "-y"] + sum([["-i", p] for p in clips], [])
    fc_parts, prev, offset = [], "[0:v]", 0.0
    for idx in range(len(beat_windows) - 1):
        offset += beat_windows[idx]["dur"]
        tag = "[vxf]" if idx == len(beat_windows) - 2 else f"[vx{idx}]"
        fc_parts.append(f"{prev}[{idx+1}:v]xfade=transition=fade:duration={xfade_d}:offset={offset:.3f}{tag}")
        prev = tag
    subprocess.run(cmd + ["-filter_complex", ";".join(fc_parts), "-map", "[vxf]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", "30", "-t", f"{total_dur:.3f}", stitched], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    bed_wav = os.path.join(edit_dir, f"{vid}_bed.wav")
    _generate_synth_bed(bed_wav, total_dur)
    ass_path = os.path.join(edit_dir, f"{vid}_subs.ass")
    _write_ass(all_words, ass_path, total_dur, seam_y=None, hook_title=item["hook_title"], badge=item.get("badge", ""))
    ass_esc = ass_path.replace("\\", "/").replace(":", "\\:")
    fc = (
        f"[0:v]drawbox=x=0:y=0:w=1080:h=215:color=black@0.68:t=fill,ass='{ass_esc}'[vout];"
        f"[1:a]asplit=2[vo_sc][vo_mix];[2:a]lowpass=f=480,volume=0.14[bg];"
        f"[bg][vo_sc]sidechaincompress=threshold=0.02:ratio=5:attack=25:release=300[ducked];"
        f"[ducked][vo_mix]amix=inputs=2:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11[aout]"
    )
    out_mp4 = os.path.join(edit_dir, f"{vid}_final.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-i", stitched, "-i", vo_mp3, "-i", bed_wav, "-filter_complex", fc, "-map", "[vout]", "-map", "[aout]",
         "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{total_dur:.3f}", out_mp4],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    item.update({"final_path": out_mp4, "script": " ".join(b["line"] for b in beats)})
    return item


def run_editor_agent(item: dict, cfg: dict | None = None) -> dict:
    from agents.config import load_channel_config
    cfg = cfg or load_channel_config()
    edit_dir = os.path.join(WORK_DIR, "edited")
    os.makedirs(edit_dir, exist_ok=True)
    mode = item.get("mode", "streamer_split")

    if mode == "narration_storyboard":
        out = _edit_storyboard(item, edit_dir, cfg)
    elif mode == "narration_video":
        out = _edit_narration_video(item, edit_dir, cfg)
    else:
        out = _edit_streamer_split(item, edit_dir)
    print(f"[EditorAgent] Finished {out['id']} ({mode}) -> {out['final_path']}")
    return out
