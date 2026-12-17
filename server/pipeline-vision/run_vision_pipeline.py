import cv2
import os
import glob
import time
import argparse
import torch
from skimage.metrics import structural_similarity as ssim


# ─────────────────────────────────────────────────────────────
# GPU UTILITIES — Rich terminal reporting
# ─────────────────────────────────────────────────────────────

def print_gpu_status(label=""):
    """Prints current GPU memory usage to terminal."""
    if torch.cuda.is_available():
        allocated = torch.cuda.memory_allocated() / (1024 ** 3)
        reserved = torch.cuda.memory_reserved() / (1024 ** 3)
        total = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        used_pct = (reserved / total) * 100
        print(f"  🟢 GPU [{label}]: {allocated:.2f} GB allocated | {reserved:.2f} GB reserved | {total:.1f} GB total | {used_pct:.1f}% VRAM used")
    else:
        print(f"  ⚠️  GPU [{label}]: CUDA not available — running on CPU")


def print_separator(title):
    """Prints a formatted section separator."""
    width = 70
    print(f"\n{'═' * width}")
    print(f"  {title}")
    print(f"{'═' * width}")


def print_banner():
    """Prints the startup banner with system info."""
    print_separator("BoardSYNC — Vision Pipeline (GPU Accelerated)")
    print(f"  PyTorch    : {torch.__version__}")
    print(f"  CUDA       : {torch.version.cuda if torch.cuda.is_available() else 'N/A'}")
    if torch.cuda.is_available():
        print(f"  GPU        : {torch.cuda.get_device_name(0)}")
        total = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        print(f"  VRAM       : {total:.1f} GB")
    print(f"  Device     : {'cuda' if torch.cuda.is_available() else 'cpu'}")
    print()


# ─────────────────────────────────────────────────────────────
# STEP 1 — STABLE-STATE FRAME EXTRACTION
# ─────────────────────────────────────────────────────────────

def extract_frames(video_path, frames_dir, motion_threshold=0.98, change_threshold=0.95):
    """
    Step 1: Extracts frames using a 'Stable State' approach with SSIM.
    1. Waits for the screen to STOP changing (consecutive frames very similar = stable).
    2. Only then compares the stable screen to the last SAVED screen.
    This eliminates noisy transition frames (scrolling, swiping, writing in progress).
    """
    print_separator("STEP 1: FRAME EXTRACTION (Stable State)")
    
    # Ensure directory exists and clear old frames
    if not os.path.exists(frames_dir):
        os.makedirs(frames_dir)
    else:
        old_frames = glob.glob(os.path.join(frames_dir, "*.jpg"))
        if old_frames:
            print(f"  🧹 Cleaning up {len(old_frames)} old frames...")
            for f in old_frames:
                os.remove(f)
            
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Could not open video {video_path}")
        
    fps = round(cap.get(cv2.CAP_PROP_FPS))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration_sec = total_frames / fps if fps > 0 else 0
    duration_min = duration_sec / 60

    print(f"  📹 Video       : {os.path.basename(video_path)}")
    print(f"  📐 FPS         : {fps}")
    print(f"  🎞️  Frames      : {total_frames:,}")
    print(f"  ⏱️  Duration    : {duration_min:.1f} min ({duration_sec:.0f}s)")
    print(f"  🔧 Stability   : {motion_threshold} | Uniqueness: {change_threshold}")
    print(f"  📁 Output      : {os.path.abspath(frames_dir)}")
    print()
    
    frame_count = 0
    saved_count = 0
    last_saved_gray = None
    previous_sec_gray = None
    
    start_time = time.time()
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
            
        if frame_count % fps == 0:
            current_sec = frame_count // fps
            
            # Progress indicator every 30 seconds of video
            if current_sec % 30 == 0 and current_sec > 0:
                elapsed = time.time() - start_time
                progress = (frame_count / total_frames * 100) if total_frames > 0 else 0
                print(f"  ⏳ Progress: {progress:.0f}% | Video time: {current_sec//60:02d}:{current_sec%60:02d} | Elapsed: {elapsed:.1f}s | Frames saved: {saved_count}")
            
            # Convert to grayscale and resize for fast SSIM
            small_frame = cv2.resize(frame, (640, 360))
            gray_full = cv2.cvtColor(small_frame, cv2.COLOR_BGR2GRAY)
            
            # Crop out the top 5% and bottom 10% to ignore recording UI elements
            # (status bar, recording timer, playback controls) that cause false duplicates
            h = gray_full.shape[0]
            crop_top = int(h * 0.05)    # Skip top 18px (status bar)
            crop_bottom = int(h * 0.90) # Skip bottom 36px (recording timer/controls)
            gray = gray_full[crop_top:crop_bottom, :]
            
            if last_saved_gray is None:
                # Always save the first frame
                mins, secs = divmod(current_sec, 60)
                timestamp_str = f"{mins:02d}m_{secs:02d}s"
                file_name = f"frame_{timestamp_str}.jpg"
                save_path = os.path.join(frames_dir, file_name)
                cv2.imwrite(save_path, frame)
                last_saved_gray = gray
                previous_sec_gray = gray
                saved_count += 1
                elapsed = time.time() - start_time
                print(f"  ✅ Saved: {file_name} (initial frame) [{elapsed:.1f}s]")
            else:
                # STEP A: Check if the screen is STABLE (not mid-transition)
                motion_score, _ = ssim(previous_sec_gray, gray, full=True)
                
                if motion_score >= motion_threshold:
                    # Screen is stable! Now check if it's DIFFERENT from last saved
                    change_score, _ = ssim(last_saved_gray, gray, full=True)
                    
                    if change_score < change_threshold:
                        # New unique board state detected
                        mins, secs = divmod(current_sec, 60)
                        timestamp_str = f"{mins:02d}m_{secs:02d}s"
                        file_name = f"frame_{timestamp_str}.jpg"
                        save_path = os.path.join(frames_dir, file_name)
                        cv2.imwrite(save_path, frame)
                        last_saved_gray = gray
                        saved_count += 1
                        elapsed = time.time() - start_time
                        print(f"  ✅ Saved: {file_name} (SSIM vs last saved: {change_score:.3f}) [{elapsed:.1f}s]")
                
                # Always update the previous second's frame for motion detection
                previous_sec_gray = gray
                
        frame_count += 1
        
    cap.release()
    elapsed = time.time() - start_time
    
    print()
    print(f"  ─── Extraction Summary ───")
    print(f"  📸 Unique stable frames : {saved_count}")
    print(f"  ⏱️  Total time          : {elapsed:.1f}s")
    print(f"  📁 Saved to             : {os.path.abspath(frames_dir)}")
    
    return saved_count


# ─────────────────────────────────────────────────────────────
# STEP 2 — VLM ANALYSIS (Qwen2.5-VL-7B, 8-bit, GPU)
# ─────────────────────────────────────────────────────────────

def analyze_frames(frames_dir, output_file):
    """
    Step 2: Analyzes extracted frames using Qwen2.5-VL-7B-Instruct (8-bit quantized).
    GPU-optimized for RTX 5070 12GB VRAM — targets 85-90% VRAM utilization.
    
    Optimizations for maximum throughput:
      - torch.inference_mode() — zero-overhead inference (faster than no_grad)
      - torch.compile() — kernel fusion, reduces GPU idle time
      - CUDA warmup — pre-compiles all kernels before real inference
      - Pre-processed frame queue — all images loaded before inference loop
      - 7B model at 8-bit ≈ 7GB + high-res KV cache ≈ 3GB = ~10GB peak
    """
    from transformers import Qwen2_5_VLForConditionalGeneration, AutoProcessor, BitsAndBytesConfig
    from qwen_vl_utils import process_vision_info
    
    print_separator("STEP 2: VLM ANALYSIS (Qwen2.5-VL-7B-Instruct)")
    
    frame_paths = sorted(glob.glob(os.path.join(frames_dir, "*.jpg")))
    
    if not frame_paths:
        print("  ❌ No frames found to analyze!")
        return
    
    print(f"  📸 Frames to analyze : {len(frame_paths)}")
    print(f"  📄 Output file       : {os.path.abspath(output_file)}")
    print(f"  🎯 Target speed      : 2-4 frames/sec")
    print()
    
    # ── Model Configuration ──
    model_id = "Qwen/Qwen2.5-VL-7B-Instruct"
    
    print(f"  🧠 Model             : {model_id}")
    print(f"  🔢 Quantization      : 8-bit (BitsAndBytes)")
    print(f"  🖥️  Max resolution    : 2560×1440 (3.7M pixels)")
    print(f"  📝 Max output tokens : 2048")
    print()
    
    # Try Flash Attention 2 first (fastest), fall back to SDPA (PyTorch built-in)
    attn_impl = "sdpa"  # Safe default
    try:
        import flash_attn  # noqa: F401
        attn_impl = "flash_attention_2"
        print(f"  ⚡ Attention         : Flash Attention 2 (fastest)")
    except ImportError:
        print(f"  ⚡ Attention         : SDPA (PyTorch built-in)")
    
    print(f"  🔧 Optimizations     : inference_mode + compile + warmup")
    print(f"  ⏳ Loading model into VRAM...")
    load_start = time.time()
       
    quantization_config = BitsAndBytesConfig(
        load_in_8bit=True,
    )
    
    model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
        model_id,
        quantization_config=quantization_config,
        attn_implementation=attn_impl,
        device_map={"":"cuda:0"},
    )
    processor = AutoProcessor.from_pretrained(model_id)
    
    load_time = time.time() - load_start
    print(f"  ✅ Model loaded in {load_time:.1f}s")
    print_gpu_status("Post-load")
    
    # ── torch.compile() — fuses CUDA kernels for faster execution ──
    print(f"  ⏳ Compiling model with torch.compile()...")
    compile_start = time.time()
    try:
        model = torch.compile(model, mode="max-autotune")
        compile_time = time.time() - compile_start
        print(f"  ✅ Model compiled in {compile_time:.1f}s (kernels fused for RTX 5070)")
    except Exception as e:
        print(f"  ⚠️  torch.compile() skipped: {e}")
        print(f"     Falling back to eager mode (still GPU-accelerated)")
    print()
    
    # ── Strict pedagogical prompt (unchanged — this is tuned) ──
    system_prompt = (
        "You are an expert pedagogical OCR assistant analyzing a smartboard screen recording. "
        "Each frame is a screenshot from a classroom smartboard. Follow these rules strictly:\n\n"
        "STEP 1 — CLASSIFY THE SCREEN:\n"
        "First, determine what type of screen you are looking at:\n"
        "  A) LECTURE CONTENT — A presentation slide, PPT, document, or whiteboard with educational content.\n"
        "  B) NON-CONTENT SCREEN — A device home screen, lock screen, desktop wallpaper, blank/white screen, "
        "file manager, app launcher, loading screen, or any screen that is NOT educational content.\n\n"
        "STEP 2 — RESPOND BASED ON CLASSIFICATION:\n\n"
        "If (A) LECTURE CONTENT:\n"
        "  1. EXTRACT ALL WRITTEN TEXT exactly as it appears. Preserve headings, bullet points, and emphasis.\n"
        "  2. TRANSCRIBE mathematical equations using LaTeX formatting (e.g., $E = mc^2$).\n"
        "  3. DESCRIBE EVERY DIAGRAM/IMAGE IN DETAIL. Do NOT just name it. For each diagram:\n"
        "     - Describe its visual components (shapes, arrows, cross-sections, labels, colors)\n"
        "     - Explain what the diagram shows\n"
        "     - Note any labels, annotations, or captions visible on or near the diagram\n"
        "     - If there are multiple images/photos, describe each one separately\n"
        "  4. Do NOT describe the presenter, classroom, camera angle, or slide background.\n"
        "  5. Output ONLY the structured Markdown content found on the slide.\n\n"
        "If (B) NON-CONTENT SCREEN:\n"
        "  Output a single short contextual note in brackets describing what the user is doing. Examples:\n"
        "  - '[Device home screen — no lecture content displayed]'\n"
        "  - '[Blank/white screen — possibly loading or transitioning between slides]'\n"
        "  - '[File manager open — user is navigating to open a presentation file]'\n"
        "  - '[App launcher visible — user is switching applications]'\n"
        "  - '[Lock screen with clock display — class has not started yet]'\n"
        "  Do NOT transcribe clock times, app icon names, or other UI text from non-content screens."
    )
    
    # ── Pre-process ALL frames into GPU-ready tensors ──
    # This eliminates I/O stalls during the inference loop
    print(f"  ⏳ Pre-processing {len(frame_paths)} frames (loading + tokenizing)...")
    preprocess_start = time.time()
    
    preprocessed_queue = []
    for frame_path in frame_paths:
        filename = os.path.basename(frame_path)
        timestamp = filename.replace("frame_", "").replace(".jpg", "")
        
        messages = [
            {
                "role": "system",
                "content": [{"type": "text", "text": system_prompt}]
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "image": frame_path,
                        # Higher resolution for RTX 5070 — more detail = better OCR
                        "max_pixels": 2560 * 1440
                    },
                    {"type": "text", "text": "Analyze this smartboard frame."},
                ],
            }
        ]
        
        text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        image_inputs, video_inputs = process_vision_info(messages)
        
        inputs = processor(
            text=[text],
            images=image_inputs,
            videos=video_inputs,
            padding=True,
            return_tensors="pt",
        )
        
        preprocessed_queue.append({
            "inputs": inputs,
            "filename": filename,
            "timestamp": timestamp,
            "input_tokens": inputs.input_ids.shape[1],
        })
    
    preprocess_time = time.time() - preprocess_start
    print(f"  ✅ All {len(preprocessed_queue)} frames pre-processed in {preprocess_time:.1f}s")
    print_gpu_status("Post-preprocess")
    print()
    
    # ── CUDA Warmup — run one dummy inference to compile all kernels ──
    print(f"  ⏳ CUDA warmup (compiling kernels on first pass)...")
    warmup_start = time.time()
    with torch.inference_mode():
        warmup_inputs = preprocessed_queue[0]["inputs"].to("cuda")
        warmup_ids = model.generate(**warmup_inputs, max_new_tokens=5)
        del warmup_inputs
    torch.cuda.synchronize()
    warmup_time = time.time() - warmup_start
    print(f"  ✅ Warmup complete in {warmup_time:.1f}s — all kernels compiled")
    print_gpu_status("Post-warmup")
    print()
    
    # Initialize the output file
    with open(output_file, "w", encoding="utf-8") as f:
        f.write("# BoardSync Master Transcript\n\n")
    
    # ── Main Inference Loop — pure GPU compute, zero I/O stalls ──
    print(f"  {'─' * 50}")
    print(f"  🚀 Starting GPU inference (all frames pre-loaded)")
    print(f"  {'─' * 50}")
    
    total_inference_time = 0.0
    total_output_tokens = 0
    frame_times = []
    
    for i, item in enumerate(preprocessed_queue, 1):
        print(f"\n  ── Frame {i}/{len(preprocessed_queue)}: {item['filename']} ──")
        print(f"  📊 Input tokens: {item['input_tokens']}")
        
        infer_start = time.time()
        
        with torch.inference_mode():
            gpu_inputs = item["inputs"].to("cuda")
            generated_ids = model.generate(
                **gpu_inputs,
                max_new_tokens=2048,  # Full detailed transcription
            )
            del gpu_inputs
        
        torch.cuda.synchronize()  # Accurate timing
        infer_time = time.time() - infer_start
        total_inference_time += infer_time
        frame_times.append(infer_time)
        
        generated_ids_trimmed = [
            out_ids[len(in_ids):] for in_ids, out_ids in zip(item["inputs"].input_ids, generated_ids)
        ]
        
        output_tokens = generated_ids_trimmed[0].shape[0]
        total_output_tokens += output_tokens
        tokens_per_sec = output_tokens / infer_time if infer_time > 0 else 0
        fps = 1.0 / infer_time if infer_time > 0 else 0
        
        output_text = processor.batch_decode(
            generated_ids_trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
        )[0]
        
        # Terminal reporting — speed metrics prominent
        print(f"  📝 Output: {output_tokens} tokens | ⚡ {tokens_per_sec:.1f} tok/s | 🏎️ {fps:.2f} fps | ⏱️ {infer_time:.1f}s")
        print_gpu_status(f"Frame {i}")
        
        # Print a preview of the output (first 300 chars for detail visibility)
        preview = output_text.strip()[:300]
        if len(output_text.strip()) > 300:
            preview += "..."
        print(f"  📋 Preview: {preview}")
        
        # Running average fps
        avg_fps = i / total_inference_time if total_inference_time > 0 else 0
        remaining = len(preprocessed_queue) - i
        eta = remaining / avg_fps if avg_fps > 0 else 0
        print(f"  📈 Running avg: {avg_fps:.2f} fps | ETA: {eta:.0f}s ({remaining} frames left)")
        
        with open(output_file, "a", encoding="utf-8") as f:
            f.write(f"## Timestamp: {item['timestamp']}\n\n")
            f.write(output_text.strip() + "\n\n")
            f.write("---\n\n")
        
        # Free the preprocessed input to recover VRAM incrementally
        del item["inputs"]
        
    # ── Final Performance Summary ──
    print()
    print(f"  {'═' * 50}")
    print(f"   VLM ANALYSIS — PERFORMANCE REPORT")
    print(f"  {'═' * 50}")
    print(f"  📸 Frames analyzed     : {len(frame_paths)}")
    print(f"  ⏱️  Total inference     : {total_inference_time:.1f}s")
    if len(frame_paths) > 0:
        avg_time = total_inference_time / len(frame_paths)
        avg_fps = len(frame_paths) / total_inference_time if total_inference_time > 0 else 0
        avg_tps = total_output_tokens / total_inference_time if total_inference_time > 0 else 0
        fastest = min(frame_times)
        slowest = max(frame_times)
        print(f"  🏎️  Average speed       : {avg_fps:.2f} frames/sec ({avg_time:.2f}s per frame)")
        print(f"  ⚡ Average throughput  : {avg_tps:.1f} tokens/sec")
        print(f"  📝 Total tokens        : {total_output_tokens:,}")
        print(f"  🏁 Fastest frame       : {fastest:.2f}s")
        print(f"  🐢 Slowest frame       : {slowest:.2f}s")
    print(f"  📄 Output saved to     : {os.path.abspath(output_file)}")
    print_gpu_status("Post-analysis")
    
    # ---------------------------------------------------------
    # CLEANUP (Critical for VRAM management)
    # ---------------------------------------------------------
    print()
    print(f"  🧹 Cleaning up VRAM...")
    del model
    del processor
    del preprocessed_queue
    torch.cuda.empty_cache()
    print_gpu_status("Post-cleanup")
    print(f"  ✅ VRAM cleared. Vision pipeline finished!")


# ─────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="BoardSync Vision Pipeline — GPU Accelerated")
    parser.add_argument("--video", type=str, default=None, help="Path to input video")
    parser.add_argument("--frames-dir", type=str, default="./test-frames", help="Directory to save extracted frames")
    parser.add_argument("--output", type=str, default="smartboard_context.md", help="Output markdown file")
    parser.add_argument("--frames-only", action="store_true",
                        help="Skip extraction and analyse the .jpg frames already in --frames-dir "
                             "(used for Android uploads, which send frames instead of a video)")
    parser.add_argument("--motion-threshold", type=float, default=0.98)
    parser.add_argument("--change-threshold", type=float, default=0.95)

    args = parser.parse_args()

    pipeline_start = time.time()

    print_banner()

    if args.frames_only:
        frame_count = len(glob.glob(os.path.join(args.frames_dir, "*.jpg")))
        print(f"  🖼️  Frames-only mode: {frame_count} frames in {os.path.abspath(args.frames_dir)}")
    else:
        if not args.video or not os.path.exists(args.video):
            print(f"  ❌ Video file not found: {args.video}")
            if args.video:
                print(f"     Absolute path: {os.path.abspath(args.video)}")
            print("     Pass --video <file.mp4>, or --frames-only with --frames-dir.")
            exit(1)

        # Run Step 1: Stable-state frame extraction
        frame_count = extract_frames(args.video, args.frames_dir,
                                     motion_threshold=args.motion_threshold,
                                     change_threshold=args.change_threshold)

    # Run Step 2: VLM analysis
    if frame_count and frame_count > 0:
        analyze_frames(args.frames_dir, args.output)
    else:
        print("\n  ⚠️  No frames to analyse — skipping VLM analysis.")
        exit(2)

    # Final summary
    total_time = time.time() - pipeline_start
    print_separator("PIPELINE COMPLETE")
    print(f"  ⏱️  Total pipeline time : {total_time:.1f}s ({total_time/60:.1f} min)")
    print(f"  📄 Transcript          : {os.path.abspath(args.output)}")
    print()
