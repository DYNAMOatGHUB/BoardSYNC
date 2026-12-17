# pipeline-audio — Accelerated Lecture Audio Diarization & Transcription Engine

> **Status: Active**

A FastAPI microservice (and CLI stage) that turns classroom audio into time-stamped transcripts in **JSON** and **Markdown**.

---

## Architecture & How It Works

The pipeline runs 3 stages (all orchestrated in `main.py`):

### Stage 1 — Audio Normalization (`audio_processor.py`)
- **pydub** (FFmpeg) reads `.wav`, `.mp3`, `.m4a`, `.flac`, `.ogg` (or the first of those inside a `.zip`).
- Resamples to **16 kHz mono** and normalizes to **-20 dBFS**. This is required: the VAD timestamps assume 16 kHz.

### Stage 2 — Voice Activity Detection (`vad_processor.py`)
- **Silero VAD** finds the speech regions (min speech 250 ms, gaps under 500 ms merged).

### Stage 3 — Whisper ASR (`transcribe_processor.py`)
- **faster-whisper `large-v3-turbo`** on CUDA (`float16`), CPU fallback (`int8`).
- Loads the audio into RAM once and slices segments in memory.

All segments are labelled `SPEAKER_00`. `diarizer_processor.py` (PyAnnote 3.1) is kept for optional
speaker diarisation but is not wired in, because it needs a HuggingFace token.

---

## API Endpoints (`main.py`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Health check — `{"engine_status": "ONLINE", "active_jobs": n, ...}` |
| `POST` | `/api/v1/ingest` | Upload an audio file or `.zip`; returns `{"job_id", "poll_url"}` at once (HTTP 202) |
| `GET` | `/api/v1/status/{job_id}` | Job status: `QUEUED` → `PROCESSING` → `COMPLETE` / `FAILED` |
| `GET` | `/api/v1/jobs` | List jobs |

A `COMPLETE` job looks like:
```json
{
  "job_id": "…",
  "status": "COMPLETE",
  "stage": "Done",
  "pipeline_output": {
    "original_file": "lecture.wav",
    "processing_time_seconds": 223.08,
    "tagged_transcript_json": [{"start": 8.9, "end": 22.1, "speaker": "SPEAKER_00", "text": "Okay, welcome…"}],
    "tagged_transcript_markdown": "# Transcript: lecture.wav\n\n**[8.9s - 22.1s] SPEAKER_00:** …",
    "full_text": "Okay, welcome…",
    "saved_md_file": "./received_sessions/<job_id>/transcript.md"
  }
}
```

The GPU handles one job at a time; later uploads wait as `QUEUED`. Models stay loaded between API jobs.

### CLI / sequential mode
```bash
python main.py --session-dir /path/to/session
```
Transcribes the audio file in that folder, writes `transcript.json` and `transcript.md` there, and frees the GPU.
Used by `server/orchestrator/run_session.py`.

---

## Running Locally

### 1. Install Dependencies
```bash
sudo apt install ffmpeg
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt nvidia-cublas-cu12 nvidia-cudnn-cu12
```

### 2. Launch Server with CUDA GPU Linked
```bash
export LD_LIBRARY_PATH=$(python3 -c 'import os; import nvidia.cublas.lib; import nvidia.cudnn.lib; print(os.path.dirname(nvidia.cublas.lib.__file__) + ":" + os.path.dirname(nvidia.cudnn.lib.__file__))'):$LD_LIBRARY_PATH && uvicorn main:app --host 0.0.0.0 --port 8100
```
*Server starts at `http://127.0.0.1:8100`*

---

## Key Dependencies

| Package | Purpose |
|---------|---------|
| `fastapi` + `uvicorn` | REST API microservice framework |
| `pydub` + `ffmpeg` | Audio resampling (16kHz mono) and volume normalization (-20 dBFS) |
| `silero-vad` | Voice activity detection |
| `pyannote.audio` | Optional speaker diarisation (not wired in) |
| `faster-whisper` | GPU-accelerated Whisper (`large-v3-turbo`, float16) |
| `scipy` | Fast 1D numpy WAV memory loading |

