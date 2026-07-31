# pipeline-audio — Accelerated Lecture Audio Diarization & Transcription Engine

> **Status: Active (Production-Ready GPU Pipeline)**

A high-performance FastAPI microservice that processes classroom audio recordings and produces speaker-diarized, time-stamped, and speaker-tagged transcripts in both structured **JSON** and formatted **Markdown (`.md`)**.

---

## Architecture & How It Works

The pipeline executes 3 streamlined, GPU-accelerated stages:

### Stage 1 — Audio Normalization (`audio_processor.py`)
- Uses **pydub** (backed by FFmpeg) to ingest uploaded `.wav` or `.zip` audio files.
- Resamples audio to **16kHz mono** (standard input format for PyAnnote and Whisper).
- Applies volume normalization to a target of **-20 dBFS** to ensure faint voices (e.g. students in the back row) are clearly audible.

### Stage 2 — Speaker Diarization (`diarizer_processor.py`)
- Powered by **PyAnnote 3.1** (`pyannote/speaker-diarization-3.1`) running on **CUDA GPU**.
- Handles **Voice Activity Detection (VAD)** and speaker clustering natively in a single pass.
- Returns timestamped time windows mapped to speaker labels (e.g., `SPEAKER_00`, `SPEAKER_01`).

### Stage 3 — Memory-Sliced Whisper ASR (`transcribe_processor.py`)
- Powered by **faster-whisper (`large-v3-turbo`)** running on **CUDA GPU** with `float16` precision.
- **In-Memory Audio Slicing**: Loads the 16kHz audio into RAM **ONCE** as a 1D `numpy` array (`scipy.io.wavfile`) and slices segment arrays in memory, bypassing disk I/O bottlenecks.
- Benchmark: Processes a 1-hour lecture audio file in **~3.7 minutes (223 seconds)**.

---

## API Endpoints (`main.py`)

Built with **FastAPI**, exposing:

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Health check — returns `{"engine_status": "ONLINE"}` |
| `POST` | `/api/v1/ingest` | Upload a `.wav` or `.zip` file to run the pipeline |

### Example API Response
```json
{
  "status": "success",
  "pipeline_output": {
    "original_file": "lecture_2026-07-24.wav",
    "pipeline_status": "Processing Complete",
    "whisper_status": "Success",
    "processing_time_seconds": 223.08,
    "tagged_transcript_json": [
      {
        "start": 8.9,
        "end": 22.1,
        "speaker": "SPEAKER_01",
        "text": "Okay, welcome to the last class of the semester..."
      }
    ],
    "tagged_transcript_markdown": "# Transcript: lecture_2026-07-24.wav\n\n**[8.9s - 22.1s] SPEAKER_01:**\nOkay, welcome...",
    "saved_md_file": "./received_sessions/lecture_2026-07-24.wav_transcript.md"
  }
}
```

---

## Running Locally

### 1. Install Dependencies
```bash
sudo apt install ffmpeg
pip install fastapi uvicorn pydub scipy faster-whisper pyannote.audio torch nvidia-cublas-cu12 nvidia-cudnn-cu12
```

### 2. Launch Server with CUDA GPU Linked
```bash
export LD_LIBRARY_PATH=$(python3 -c 'import os; import nvidia.cublas.lib; import nvidia.cudnn.lib; print(os.path.dirname(nvidia.cublas.lib.__file__) + ":" + os.path.dirname(nvidia.cudnn.lib.__file__))'):$LD_LIBRARY_PATH && python3 main.py
```
*Server starts at `http://127.0.0.1:8000`*

---

## Key Dependencies

| Package | Purpose |
|---------|---------|
| `fastapi` + `uvicorn` | REST API microservice framework |
| `pydub` + `ffmpeg` | Audio resampling (16kHz mono) and volume normalization (-20 dBFS) |
| `pyannote.audio` | GPU Speaker Diarization 3.1 & native VAD |
| `faster-whisper` | GPU-accelerated Whisper (`large-v3-turbo`, float16) |
| `scipy` | Fast 1D numpy WAV memory loading |

