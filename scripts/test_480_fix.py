#!/usr/bin/env python3
"""
Quick test: Generate a single 480x480 InfiniteTalk segment to verify jitter fix.
"""

import os
import sys
import json
import time
import subprocess
import httpx
from pathlib import Path

# Config
POD_URL = "https://sh7mks7lgtbj9n-8188.proxy.runpod.net"
PROJECT_DIR = Path("/Users/nicholashalstead/Projects/ai-video-podcast")
WORKFLOW_PATH = PROJECT_DIR / "scripts/video/infinitetalk_api_workflow.json"
REFERENCE_IMAGE = PROJECT_DIR / "hosts/reference/nick_480_final.png"
OUTPUT_DIR = PROJECT_DIR / "test_output"
OUTPUT_DIR.mkdir(exist_ok=True)


def upload_file(file_path: Path, file_type: str = "input") -> str:
    """Upload a file to ComfyUI input directory"""
    with open(file_path, "rb") as f:
        ext = file_path.suffix.lower()
        mime_map = {".png": "image/png", ".jpg": "image/jpeg", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".mp4": "video/mp4"}
        mime = mime_map.get(ext, "application/octet-stream")
        files = {"image": (file_path.name, f, mime)}
        data = {"type": file_type, "overwrite": "true"}
        r = httpx.post(f"{POD_URL}/upload/image", files=files, data=data, timeout=120)
        r.raise_for_status()
        return r.json().get("name", file_path.name)


def generate_test_audio() -> Path:
    """Generate a short test audio clip"""
    audio_path = OUTPUT_DIR / "test_audio.wav"
    if audio_path.exists():
        print(f"   Using existing: {audio_path}")
        return audio_path
    
    subprocess.run([
        "say", "-v", "Daniel", "-o", str(audio_path),
        "--data-format=LEF32@22050",
        "Hello, this is a test of the four eighty by four eighty video generation. The jitter should now be fixed."
    ], check=True)
    print(f"   Generated: {audio_path}")
    return audio_path


def main():
    print("=" * 60)
    print("480x480 InfiniteTalk Jitter Fix Test")
    print("=" * 60)
    
    # 1. Check ComfyUI
    print("\n1. Checking ComfyUI...")
    r = httpx.get(f"{POD_URL}/system_stats", timeout=10)
    stats = r.json()
    gpu = stats.get("devices", [{}])[0]
    print(f"   GPU: {gpu.get('name', 'unknown')}, VRAM: {gpu.get('vram_total', 0) / 1e9:.1f} GB")
    
    # 2. Check available T5 model
    print("\n2. Checking T5 model availability...")
    r = httpx.get(f"{POD_URL}/object_info/LoadWanVideoT5TextEncoder", timeout=10)
    t5_info = r.json()
    t5_options = t5_info.get("LoadWanVideoT5TextEncoder", {}).get("input", {}).get("required", {}).get("model_name", [[]])[0]
    print(f"   Available T5 models: {t5_options}")
    
    # 3. Generate audio
    print("\n3. Generating test audio...")
    audio_path = generate_test_audio()
    
    # 4. Upload files
    print("\n4. Uploading files...")
    image_name = upload_file(REFERENCE_IMAGE)
    print(f"   Image: {image_name}")
    audio_name = upload_file(audio_path)
    print(f"   Audio: {audio_name}")
    
    # 5. Load and patch workflow
    print("\n5. Preparing workflow...")
    with open(WORKFLOW_PATH) as f:
        workflow = json.load(f)
    
    patches = []
    for nid, node in workflow.items():
        ct = node.get("class_type", "")
        inputs = node.get("inputs", {})
        
        # Patch audio
        if ct == "LoadAudio":
            inputs["audio"] = audio_name
            patches.append(f"   Node {nid} ({ct}): audio = {audio_name}")
        
        # Patch reference image (loaded as "video" in VHS_LoadVideo)
        if ct == "VHS_LoadVideo" and "video" in inputs:
            inputs["video"] = image_name
            patches.append(f"   Node {nid} ({ct}): video = {image_name}")
        
        # Patch T5 model name if different
        if ct == "LoadWanVideoT5TextEncoder":
            if t5_options and inputs.get("model_name") not in t5_options:
                old = inputs["model_name"]
                inputs["model_name"] = t5_options[0]
                patches.append(f"   Node {nid} ({ct}): T5 model {old} -> {t5_options[0]}")
                # fp8 T5 may need different precision
                # Keep bf16 precision — T5 only accepts fp32/bf16
                inputs["precision"] = "bf16"
                patches.append(f"   Node {nid}: precision -> bf16")
    
    for p in patches:
        print(p)
    
    # Verify 480x480
    for nid in ["245", "246"]:
        if nid in workflow:
            val = workflow[nid]["inputs"]["value"]
            label = workflow[nid].get("_meta", {}).get("title", nid)
            print(f"   Node {nid} ({label}): {val}")
    
    # 6. Queue
    print("\n6. Queuing workflow...")
    payload = {"prompt": workflow, "client_id": "test-480"}
    r = httpx.post(f"{POD_URL}/prompt", json=payload, timeout=30)
    result = r.json()
    
    if result.get("node_errors"):
        print(f"\n   ❌ NODE ERRORS:")
        for nid, err in result["node_errors"].items():
            ct = workflow.get(nid, {}).get("class_type", "?")
            for e in err.get("errors", []):
                print(f"      Node {nid} ({ct}): {e.get('message')} - {e.get('details')}")
        sys.exit(1)
    
    prompt_id = result.get("prompt_id")
    print(f"   Prompt ID: {prompt_id}")
    
    # 7. Wait for completion
    print("\n7. Waiting for generation...")
    start = time.time()
    
    while True:
        elapsed = time.time() - start
        if elapsed > 600:
            print("\n   TIMEOUT!")
            sys.exit(1)
        
        try:
            r = httpx.get(f"{POD_URL}/history/{prompt_id}", timeout=10)
            history = r.json()
            
            if prompt_id in history:
                entry = history[prompt_id]
                status = entry.get("status", {})
                
                if status.get("completed"):
                    duration = time.time() - start
                    print(f"\n   ✅ Done in {duration:.0f}s!")
                    
                    outputs = entry.get("outputs", {})
                    for node_id, output in outputs.items():
                        for key in ["gifs", "images"]:
                            if key in output:
                                for item in output[key]:
                                    fn = item.get("filename")
                                    sf = item.get("subfolder", "")
                                    dl_url = f"{POD_URL}/view?filename={fn}&subfolder={sf}&type=output"
                                    dl = httpx.get(dl_url, timeout=120)
                                    local = OUTPUT_DIR / f"test_480_{fn}"
                                    with open(local, "wb") as f:
                                        f.write(dl.content)
                                    print(f"   📹 {local} ({len(dl.content)/1024:.0f} KB)")
                    
                    print(f"\n{'=' * 60}")
                    print("TEST COMPLETE ✅")
                    print(f"{'=' * 60}")
                    return
                
                if status.get("status_str") == "error":
                    print(f"\n   ❌ Generation failed!")
                    msgs = status.get("messages", [])
                    for msg in msgs:
                        print(f"   {msg}")
                    sys.exit(1)
        except Exception:
            pass
        
        m, s = divmod(int(elapsed), 60)
        sys.stdout.write(f"\r   [{m:02d}:{s:02d}] Generating...")
        sys.stdout.flush()
        time.sleep(5)


if __name__ == "__main__":
    main()
