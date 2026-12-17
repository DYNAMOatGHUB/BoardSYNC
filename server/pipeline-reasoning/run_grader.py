import os
import json
import gc
import torch
import logging
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

def generate_evaluation(session_dir: str):
    """
    Final stage of the sequential AI pipeline: Reasoning Grader.
    Analyzes vision and audio outputs to produce a JSON evaluation report.
    """
    logging.info(f"[Reasoning Pipeline] Starting evaluation for {session_dir}")
    
    # 1. Data Ingestion
    vision_file = os.path.join(session_dir, "smartboard_context.md")
    audio_file = os.path.join(session_dir, "transcript.json")
    
    vision_context = ""
    audio_context = ""
    
    # Graceful fallback for Vision
    if os.path.exists(vision_file):
        try:
            with open(vision_file, "r", encoding="utf-8") as f:
                vision_context = f.read()
            logging.info("[Reasoning Pipeline] Successfully loaded Vision context.")
        except Exception as e:
            logging.warning(f"[Reasoning Pipeline] Failed to read Vision context: {e}")
    else:
        logging.warning("[Reasoning Pipeline] smartboard_context.md is missing. Proceeding with Audio only.")
        
    # Audio is mandatory for meaningful evaluation, but we still handle gracefully
    if os.path.exists(audio_file):
        try:
            with open(audio_file, "r", encoding="utf-8") as f:
                audio_data = json.load(f)
                audio_context = audio_data.get("full_text", "")
            logging.info("[Reasoning Pipeline] Successfully loaded Audio context.")
        except Exception as e:
            logging.warning(f"[Reasoning Pipeline] Failed to read Audio context: {e}")
    else:
        logging.warning("[Reasoning Pipeline] transcript.json is missing.")
        
    if not vision_context and not audio_context:
        logging.error("[Reasoning Pipeline] No context data found to evaluate. Exiting.")
        return

    # 2. Model Loading
    model_id = "Qwen/Qwen2.5-7B-Instruct"
    logging.info(f"[Reasoning Pipeline] Loading LLM ({model_id}) with 4-bit quantization...")
    
    try:
        quantization_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_compute_dtype=torch.bfloat16
        )
        
        tokenizer = AutoTokenizer.from_pretrained(model_id)
        model = AutoModelForCausalLM.from_pretrained(
            model_id,
            device_map="auto",
            quantization_config=quantization_config
        )
        logging.info("[Reasoning Pipeline] Model loaded successfully.")
        
        # 3. Grader Prompt
        system_prompt = (
            "You are a Senior Academic Evaluator analyzing a classroom session. "
            "You will be provided with the teacher's spoken transcript and the visual content from their smartboard. "
            "Analyze the session for: 1) Topic Alignment, 2) Clarity of Speech, and 3) Effective Use of Visual Aids. "
            "You must output your evaluation STRICTLY as a valid JSON object matching this structure: \n"
            "{\n"
            '  "overall_score": 0-100,\n'
            '  "topic_alignment": "analysis text",\n'
            '  "clarity_of_speech": "analysis text",\n'
            '  "visual_aids": "analysis text",\n'
            '  "strengths": ["...", "..."],\n'
            '  "areas_for_improvement": ["...", "..."]\n'
            "}\n"
            "Do not include any other text, markdown formatting, or explanation outside of the JSON block."
        )
        
        user_prompt = f"### VISUAL CONTENT (Smartboard)\n{vision_context if vision_context else 'No visual content available.'}\n\n"
        user_prompt += f"### AUDIO TRANSCRIPT\n{audio_context if audio_context else 'No audio transcript available.'}\n"
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer([text], return_tensors="pt").to(model.device)
        
        logging.info("[Reasoning Pipeline] Generating evaluation report...")
        with torch.inference_mode():
            generated_ids = model.generate(
                **inputs,
                max_new_tokens=1024,
                temperature=0.3
            )
            
        generated_ids = [
            output_ids[len(input_ids):] for input_ids, output_ids in zip(inputs.input_ids, generated_ids)
        ]
        response = tokenizer.batch_decode(generated_ids, skip_special_tokens=True)[0]
        
        # Strip potential markdown formatting if the model misbehaves
        response = response.strip()
        if response.startswith("```json"):
            response = response[7:]
        if response.endswith("```"):
            response = response[:-3]
            
        response = response.strip()
        
        # 4. Output Generation
        try:
            # Validate JSON format
            parsed_json = json.loads(response)
            output_path = os.path.join(session_dir, "evaluation_report.json")
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(parsed_json, f, indent=2)
            logging.info(f"[Reasoning Pipeline] Evaluation saved successfully to {output_path}")
        except json.JSONDecodeError:
            logging.error("[Reasoning Pipeline] LLM output was not valid JSON. Saving raw output.")
            output_path = os.path.join(session_dir, "evaluation_report_raw.txt")
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(response)
                
    except Exception as e:
        logging.error(f"[Reasoning Pipeline] Crash during evaluation: {e}", exc_info=True)
        raise
        
    finally:
        # 5. Crucial VRAM Purge Protocol
        logging.info("[Reasoning Pipeline] Executing VRAM Purge Protocol...")
        try:
            del model
            del tokenizer
        except NameError:
            pass # Variables might not have been created if initialization failed
            
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            
        logging.info("[Reasoning Pipeline] VRAM successfully purged and GC completed.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Single-model grader (Qwen2.5-7B, 4-bit) for one session folder")
    parser.add_argument("--session-dir", required=True)
    args = parser.parse_args()
    generate_evaluation(args.session_dir)
