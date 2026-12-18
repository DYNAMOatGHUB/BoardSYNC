import torch
import numpy as np
import scipy.io.wavfile as wav
from faster_whisper import WhisperModel

device = "cuda" if torch.cuda.is_available() else "cpu"
compute_type = "float16" if device == "cuda" else "int8"
print(f"[Whisper] Initializing Whisper-Turbo on {device} ({compute_type})...")
model = WhisperModel("large-v3-turbo", device=device, compute_type=compute_type)

# faster-whisper (CTranslate2) needs the CUDA 12 cuBLAS/cuDNN libraries. If they are missing
# (e.g. torch in this venv is built for another CUDA version) every segment used to fail and the
# transcript came out empty. Then we switch to the CPU once and carry on: slower, but correct.
_GPU_LIB_ERRORS = ("libcublas", "libcudnn", "cuda", "cublas", "cudnn")


def _switch_to_cpu(reason: str):
    global model, device, compute_type
    print(f"[Whisper] GPU transcription unavailable ({reason}). Falling back to CPU (int8); this is slower.")
    print("[Whisper] To use the GPU again: venv/bin/pip install nvidia-cublas-cu12 nvidia-cudnn-cu12==9.*")
    device, compute_type = "cpu", "int8"
    model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")


def _transcribe(audio, **kwargs):
    """model.transcribe, consumed immediately (it is lazy), with the one-time CPU fallback."""
    try:
        segments, info = model.transcribe(audio, **kwargs)
        return list(segments), info
    except Exception as exc:
        msg = str(exc).lower()
        if device == "cuda" and any(k in msg for k in _GPU_LIB_ERRORS):
            _switch_to_cpu(str(exc))
            segments, info = model.transcribe(audio, **kwargs)
            return list(segments), info
        raise

def transcribe_audio_segments(audio_path: str, diarized_segments: list) -> list:
    """
    GPU Worker Pool Block: Whisper-Turbo ASR with in-memory numpy audio slicing.
    """
    print(f"[Whisper] Starting text transcription for: {audio_path}")
    
    try:
        sr, audio_data = wav.read(audio_path)
        if audio_data.ndim > 1:
            audio_data = audio_data.mean(axis=1)
        if audio_data.dtype != np.float32:
            audio_data = audio_data.astype(np.float32) / 32768.0
    except Exception as e:
        print(f"[Whisper] Warning: Failed to read WAV with scipy ({e}), falling back to filepath.")
        audio_data = None

    final_transcript = []

    for seg in diarized_segments:
        try:
            if audio_data is not None:
                start_idx = max(0, int(seg["start"] * sr))
                end_idx = min(len(audio_data), int(seg["end"] * sr))
                chunk = audio_data[start_idx:end_idx]
                if len(chunk) == 0:
                    continue
                segments, info = _transcribe(chunk, beam_size=1)
            else:
                segments, info = _transcribe(
                    audio_path,
                    beam_size=1,
                    clip_timestamps=f"{seg['start']},{seg['end']}"
                )
            
            text_content = " ".join([s.text for s in segments]).strip()
            
            final_transcript.append({
                "start": seg["start"],
                "end": seg["end"],
                "speaker": seg["speaker"],
                "text": text_content
            })
        except Exception as seg_err:
            print(f"[Whisper] Warning: Segment ({seg.get('start')}s - {seg.get('end')}s) skipped due to error: {seg_err}")
            continue
        
    print(f"[Whisper] Transcription complete for {len(final_transcript)} of {len(diarized_segments)} segments.")
    if diarized_segments and not final_transcript:
        raise RuntimeError("Speech was detected but no segment could be transcribed; see the warnings above.")
    return final_transcript

# ─────────────────────────────────────────────────────────────
# Whole-lecture transcription (used by main.py since 2026-12-18)
# ─────────────────────────────────────────────────────────────
# Transcribing each short VAD piece on its own made Whisper guess the language per piece: a quiet
# classroom recording came out as Turkish, Chinese, Indonesian, Spanish and Korean "subtitle"
# lines. One pass over the whole file, with the language fixed, keeps context and stops that.
import os
import re

# "en" by default. Set WHISPER_LANGUAGE=auto to let Whisper detect it once for the whole lecture,
# or e.g. "hi" / "ta" for lectures taught in that language.
LECTURE_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "en").strip().lower()

# Lines Whisper is known to invent on silence or noise (from subtitle files in its training data).
_HALLUCINATIONS = re.compile(
    r"(thank(s| you) for watching|please subscribe|subtitles? by|caption(s|ed) by|amara\.org|"
    r"한글자막|字幕|terima kasih|продолжение следует|sous-titr)", re.IGNORECASE)


def transcribe_full(audio_path: str, speaker: str = "SPEAKER_00") -> dict:
    """
    Transcribes the whole file in one pass. Returns
        {"utterances": [...], "language": "en", "language_probability": 1.0,
         "speech_seconds": 123.4, "dropped": 3}
    Utterances have start, end, speaker, text (same shape as before).
    """
    language = None if LECTURE_LANGUAGE in ("", "auto") else LECTURE_LANGUAGE
    print(f"[Whisper] Transcribing the whole lecture in one pass (language={language or 'auto-detect'})")
    segments, info = _transcribe(
        audio_path,
        language=language,
        task="transcribe",
        beam_size=5,
        vad_filter=True,                              # skip silence (Silero, inside faster-whisper)
        vad_parameters={"threshold": 0.35, "min_silence_duration_ms": 700, "speech_pad_ms": 300},
        condition_on_previous_text=False,             # one bad line must not poison the next ones
        no_speech_threshold=0.6,
        compression_ratio_threshold=2.4,              # drops "the the the the..." loops
    )

    utterances, dropped = [], 0
    for s in segments:
        text = (s.text or "").strip()
        if not text:
            continue
        noise = getattr(s, "no_speech_prob", 0.0) > 0.6 and getattr(s, "avg_logprob", 0.0) < -1.0
        if noise or _HALLUCINATIONS.search(text):
            dropped += 1
            continue
        utterances.append({"start": round(s.start, 2), "end": round(s.end, 2), "speaker": speaker, "text": text})

    speech = round(sum(u["end"] - u["start"] for u in utterances), 1)
    print(f"[Whisper] {len(utterances)} utterances, {speech}s of speech, {dropped} noise/invented lines dropped "
          f"(language {getattr(info, 'language', '?')}, p={getattr(info, 'language_probability', 0):.2f})")
    return {
        "utterances": utterances,
        "language": getattr(info, "language", language),
        "language_probability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 2),
        "speech_seconds": speech,
        "dropped": dropped,
    }
