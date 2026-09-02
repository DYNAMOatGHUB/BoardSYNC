import os
import glob
import json
import gc
import torch
import logging
import importlib

# Import the existing processor modules
import vad_processor
import transcribe_processor

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

def transcribe_audio(session_dir: str):
    """
    Main orchestrator for the Audio Pipeline.
    Designed to run sequentially and clear VRAM immediately after execution.
    """
    # 1. Reload modules to instantiate models in VRAM (critical for sequential runs)
    logging.info("[Audio Pipeline] Loading Silero and Whisper models into VRAM...")
    importlib.reload(vad_processor)
    importlib.reload(transcribe_processor)
    
    # 2. File Discovery
    logging.info(f"[Audio Pipeline] Scanning {session_dir} for .wav file...")
    wav_files = glob.glob(os.path.join(session_dir, "*.wav"))
    
    if not wav_files:
        logging.warning(f"[Audio Pipeline] No .wav file found in {session_dir}. Exiting safely.")
        return
        
    wav_path = wav_files[0]
    logging.info(f"[Audio Pipeline] Found audio: {wav_path}")
    
    try:
        # 3. VAD (Voice Activity Detection) - Chunking continuous audio
        speech_segments = vad_processor.detect_voice_activity(wav_path)
        
        # 4. Transcription
        # Map VAD output into the format transcribe_processor expects
        diarized_input = [
            {"start": seg["start"], "end": seg["end"], "speaker": "SPEAKER_00"} 
            for seg in speech_segments
        ]
        
        transcript_data = transcribe_processor.transcribe_audio_segments(wav_path, diarized_input)
        
        # 5. Output Formatting
        full_text = " ".join([seg["text"] for seg in transcript_data]).strip()
        
        final_output = {
            "utterances": transcript_data,
            "full_text": full_text
        }
        
        output_path = os.path.join(session_dir, "transcript.json")
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(final_output, f, indent=2)
            
        logging.info(f"[Audio Pipeline] Saved transcript successfully to {output_path}")
        
    except Exception as e:
        logging.error(f"[Audio Pipeline] Crash during execution: {e}", exc_info=True)
        raise
        
    finally:
        # 6. VRAM Purge Protocol (Crucial)
        logging.info("[Audio Pipeline] Executing crucial VRAM Purge Protocol...")
        try:
            # Explicitly delete model instances from the modules
            if hasattr(vad_processor, 'model'):
                del vad_processor.model
            if hasattr(transcribe_processor, 'model'):
                del transcribe_processor.model
        except Exception as e:
            logging.error(f"[Audio Pipeline] Warning during model deletion: {e}")
            
        # Force garbage collection
        gc.collect()
        
        # Empty CUDA cache to free up the 12GB RTX GPU for the Reasoning pipeline
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            
        logging.info("[Audio Pipeline] VRAM successfully purged and GC completed.")