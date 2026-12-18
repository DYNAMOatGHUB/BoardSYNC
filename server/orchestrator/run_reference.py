#!/usr/bin/env python3
"""
BoardSYNC - read a reference resource with the AI models
=========================================================
Turns a picture, an audio file, a video or a scanned PDF (no text layer) into plain text, so a lecture
can be compared with it. Documents with real text (PDF, Word, PowerPoint, Excel, text...) never come here:
edge_server.py reads those directly.

    image            -> board-reading model (pipeline-vision)  -> text description / OCR
    scanned PDF      -> pages rendered with pdftoppm, then as images
    audio            -> Whisper (pipeline-audio)               -> transcript
    video            -> frames (vision) + sound track (audio)  -> both, joined

Usage:  python3 run_reference.py --file <resource file> --out <text file to write>
Exit code 0 when text was written.
"""

import os
import sys
import glob
import shutil
import argparse
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_session as rs      # noqa: E402  (same folder: reuses how each stage is launched)

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")


def _log(msg):
    print(f"[reference] {msg}", flush=True)


def _vision_on_frames(frames_dir: str, out_md: str, log_path: str, video: str = None) -> str:
    cmd = [rs._python_for("vision"), "run_vision_pipeline.py", "--frames-dir", frames_dir, "--output", out_md]
    cmd += ["--video", video] if video else ["--frames-only"]
    rc = rs._run(cmd, rs.VISION_DIR, env=rs._vision_env(), log_path=log_path)
    if rc == 0 and os.path.exists(out_md):
        return open(out_md, encoding="utf-8", errors="replace").read()
    _log(f"vision stage failed (exit code {rc})")
    return ""


def _transcribe(session_dir: str, log_path: str) -> str:
    rc = rs._run([rs._python_for("audio"), "main.py", "--session-dir", session_dir], rs.AUDIO_DIR,
                 env=rs._venv_cuda_env(rs.AUDIO_DIR), log_path=log_path)
    md = os.path.join(session_dir, "transcript.md")
    if rc == 0 and os.path.exists(md):
        return open(md, encoding="utf-8", errors="replace").read()
    js = os.path.join(session_dir, "transcript.json")
    if rc == 0 and os.path.exists(js):
        import json
        return json.load(open(js, encoding="utf-8")).get("full_text", "")
    _log(f"audio stage failed (exit code {rc})")
    return ""


def _images_to_frames(images, frames_dir: str):
    os.makedirs(frames_dir, exist_ok=True)
    for i, img in enumerate(images):
        dst = os.path.join(frames_dir, f"frame_{i:05d}.jpg")
        if shutil.which("ffmpeg"):
            rs._run(["ffmpeg", "-y", "-loglevel", "error", "-i", img, dst], frames_dir)
        if not os.path.exists(dst) and img.lower().endswith((".jpg", ".jpeg")):
            shutil.copyfile(img, dst)


def read_reference(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    work = tempfile.mkdtemp(prefix="reference_")
    log = None                      # stage output goes to this script's stdout (edge_server saves it as extract.log)
    try:
        if ext in IMAGE_EXTS:
            _images_to_frames([path], os.path.join(work, "frames"))
            return _vision_on_frames(os.path.join(work, "frames"), os.path.join(work, "ctx.md"), log)

        if ext == ".pdf":
            if not shutil.which("pdftoppm"):
                raise SystemExit("This PDF is a scan and 'pdftoppm' (poppler-utils) is not installed to read its pages")
            pages = os.path.join(work, "pages")
            os.makedirs(pages)
            rs._run(["pdftoppm", "-jpeg", "-r", "110", path, os.path.join(pages, "p")], work)
            imgs = sorted(glob.glob(os.path.join(pages, "*.jpg")))
            _images_to_frames(imgs, os.path.join(work, "frames"))
            return _vision_on_frames(os.path.join(work, "frames"), os.path.join(work, "ctx.md"), log)

        if ext in rs.AUDIO_EXTS:
            shutil.copyfile(path, os.path.join(work, "audio" + ext))
            return _transcribe(work, log)

        if ext in rs.VIDEO_EXTS:
            shutil.copyfile(path, os.path.join(work, "lecture" + ext))
            parts = []
            board = _vision_on_frames(os.path.join(work, "frames"), os.path.join(work, "ctx.md"), log,
                                      video=os.path.join(work, "lecture" + ext))
            if board.strip():
                parts.append("[What is shown on screen]\n" + board)
            wav = os.path.join(work, "audio.wav")
            if rs._run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", wav],
                       work) == 0:
                speech = _transcribe(work, log)
                if speech.strip():
                    parts.append("[What is said]\n" + speech)
            return "\n\n".join(parts)

        raise SystemExit(f"Don't know how to read '{ext}' files with the AI models")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description="Read a picture / audio / video / scanned PDF into text")
    p.add_argument("--file", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    text = read_reference(a.file)
    if not text.strip():
        sys.exit(1)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    _log(f"wrote {len(text)} characters to {a.out}")


if __name__ == "__main__":
    main()
