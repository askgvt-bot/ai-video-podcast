#!/usr/bin/env python3
"""
AI Video Podcast Generator
Generates lip-synced video podcast from script using ElevenLabs TTS + InfiniteTalk
"""

import os
import json
import time
import requests
import subprocess
from pathlib import Path
from typing import List, Dict, Optional
from dataclasses import dataclass

# Configuration
COMFYUI_URL = "https://okzrfdtlyvcf57-8188.proxy.runpod.net"
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "sk_d44b9d2001f4a3a7b2b705e42a280ddb0563f1576e8c7ba4")

# Host configuration
HOSTS = {
    "nick": {
        "image": "nick_host.png",
        "voice_id": "pNInz6obpgDQGcFmaJgB",  # Adam - deep male
        "prompt": "a man talking naturally in a podcast studio"
    },
    "alex": {
        "image": "male_host_1.jpg",
        "voice_id": "pNInz6obpgDQGcFmaJgB",  # Adam - deep male
        "prompt": "a man talking naturally"
    },
    "jessica": {
        "image": "female_host_1.jpg",
        "voice_id": "WAhoMTNdLdMoq1j3wf3I",  # Hope - soft, sultry
        "prompt": "a woman talking naturally"
    }
}

HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}

@dataclass
class Segment:
    host: str
    text: str
    audio_path: Optional[str] = None
    video_path: Optional[str] = None


def generate_tts(text: str, voice_id: str, output_path: str) -> bool:
    """Generate TTS audio using ElevenLabs"""
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json"
    }
    data = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75
        }
    }
    
    response = requests.post(url, headers=headers, json=data)
    if response.status_code == 200:
        with open(output_path, "wb") as f:
            f.write(response.content)
        print(f"  ✓ Generated TTS: {output_path}")
        return True
    else:
        print(f"  ✗ TTS failed: {response.status_code} - {response.text}")
        return False


def upload_audio(audio_path: str) -> Optional[str]:
    """Upload audio file to ComfyUI"""
    with open(audio_path, "rb") as f:
        files = {"image": (os.path.basename(audio_path), f, "audio/mpeg")}
        response = requests.post(
            f"{COMFYUI_URL}/upload/image",
            headers=HEADERS,
            files=files
        )
    
    if response.status_code == 200:
        result = response.json()
        print(f"  ✓ Uploaded audio: {result['name']}")
        return result["name"]
    else:
        print(f"  ✗ Upload failed: {response.status_code}")
        return None


def create_workflow(host_image: str, audio_file: str, prompt: str) -> dict:
    """Create InfiniteTalk workflow for ComfyUI"""
    # Load base workflow
    workflow_path = Path(__file__).parent / "video" / "infinitetalk_api_workflow.json"
    with open(workflow_path, "r") as f:
        workflow = json.load(f)
    
    # Update inputs
    workflow["125"]["inputs"]["audio"] = audio_file  # LoadAudio
    workflow["228"]["inputs"]["video"] = host_image  # VHS_LoadVideo (image input)
    workflow["308"]["inputs"]["positive_prompt"] = prompt  # Text prompt
    
    return workflow


def generate_video(host: str, audio_file: str, output_name: str) -> Optional[str]:
    """Generate lip-synced video using ComfyUI InfiniteTalk"""
    host_config = HOSTS[host]
    
    # Create workflow
    workflow = create_workflow(
        host_config["image"],
        audio_file,
        host_config["prompt"]
    )
    
    # Queue workflow
    response = requests.post(
        f"{COMFYUI_URL}/prompt",
        headers=HEADERS,
        json={"prompt": workflow}
    )
    
    if response.status_code != 200:
        print(f"  ✗ Queue failed: {response.status_code}")
        return None
    
    prompt_id = response.json()["prompt_id"]
    print(f"  ⏳ Queued: {prompt_id}")
    
    # Poll for completion
    max_wait = 600  # 10 minutes max
    start_time = time.time()
    
    while time.time() - start_time < max_wait:
        time.sleep(10)
        
        try:
            history = requests.get(
                f"{COMFYUI_URL}/history/{prompt_id}",
                headers=HEADERS,
                timeout=15
            ).json()
        except:
            continue
        
        if prompt_id not in history:
            continue
            
        status = history[prompt_id].get("status", {})
        status_str = status.get("status_str", "")
        
        if status_str == "success":
            outputs = history[prompt_id].get("outputs", {})
            if "131" in outputs and outputs["131"].get("gifs"):
                video_file = outputs["131"]["gifs"][0]["filename"]
                print(f"  ✓ Video generated: {video_file}")
                return video_file
        elif status_str == "error":
            error_msg = status.get("messages", [])[-1] if status.get("messages") else "Unknown error"
            print(f"  ✗ Generation failed: {error_msg}")
            return None
    
    print(f"  ✗ Timeout waiting for video")
    return None


def download_video(filename: str, output_path: str) -> bool:
    """Download video from ComfyUI"""
    url = f"{COMFYUI_URL}/view?filename={filename}&type=output"
    response = requests.get(url, headers=HEADERS)
    
    if response.status_code == 200:
        with open(output_path, "wb") as f:
            f.write(response.content)
        print(f"  ✓ Downloaded: {output_path}")
        return True
    return False


def stitch_videos(video_paths: List[str], output_path: str) -> bool:
    """Stitch multiple videos together using ffmpeg"""
    if not video_paths:
        return False
    
    # Create concat file
    concat_file = "/tmp/concat_list.txt"
    with open(concat_file, "w") as f:
        for path in video_paths:
            f.write(f"file '{path}'\n")
    
    # Run ffmpeg
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", concat_file,
        "-c:v", "libx264", "-c:a", "aac",
        "-movflags", "+faststart",
        output_path
    ]
    
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode == 0:
        print(f"✓ Final video: {output_path}")
        return True
    else:
        print(f"✗ Stitch failed: {result.stderr.decode()}")
        return False


def parse_script(script_text: str) -> List[Segment]:
    """Parse podcast script into segments"""
    segments = []
    
    for line in script_text.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        
        # Format: "HOST: text" or "[HOST] text"
        if ":" in line:
            parts = line.split(":", 1)
            host = parts[0].strip().lower().replace("[", "").replace("]", "")
            text = parts[1].strip()
        elif line.startswith("["):
            # [ALEX] format
            bracket_end = line.find("]")
            host = line[1:bracket_end].lower()
            text = line[bracket_end+1:].strip()
        else:
            continue
        
        if host in HOSTS and text:
            segments.append(Segment(host=host, text=text))
    
    return segments


def generate_podcast(script_text: str, output_dir: str, final_output: str) -> bool:
    """Generate full video podcast from script"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Parse script
    print("📝 Parsing script...")
    segments = parse_script(script_text)
    print(f"   Found {len(segments)} segments")
    
    if not segments:
        print("✗ No valid segments found")
        return False
    
    video_paths = []
    
    for i, segment in enumerate(segments):
        print(f"\n🎬 Segment {i+1}/{len(segments)} [{segment.host.upper()}]")
        print(f"   \"{segment.text[:50]}...\"" if len(segment.text) > 50 else f"   \"{segment.text}\"")
        
        # Generate TTS
        audio_path = output_dir / f"segment_{i:03d}_{segment.host}.mp3"
        if not generate_tts(segment.text, HOSTS[segment.host]["voice_id"], str(audio_path)):
            print(f"   ⚠ Skipping segment due to TTS failure")
            continue
        
        # Upload audio to ComfyUI
        audio_name = upload_audio(str(audio_path))
        if not audio_name:
            continue
        
        # Generate video
        video_name = generate_video(segment.host, audio_name, f"segment_{i:03d}")
        if not video_name:
            continue
        
        # Download video
        video_path = output_dir / f"segment_{i:03d}_{segment.host}.mp4"
        if download_video(video_name, str(video_path)):
            video_paths.append(str(video_path))
    
    # Stitch all videos
    if video_paths:
        print(f"\n🎞 Stitching {len(video_paths)} segments...")
        return stitch_videos(video_paths, final_output)
    
    return False


# Sample 2-minute podcast script
SAMPLE_SCRIPT = """
NICK: Welcome to the GVT AI Podcast! I'm Nick Halstead, and today we're diving into some exciting developments in the world of artificial intelligence.

JESSICA: And I'm Jessica! Nick, there's been so much happening this week. Where do we even start?

NICK: Well, let's kick things off with the big news from OpenAI. They've announced GPT-5 is in final testing, and early reports suggest it's a significant leap forward in reasoning capabilities.

JESSICA: That's huge! I've been following the rumors, and apparently it can now maintain context across much longer conversations and handle more complex multi-step tasks.

NICK: Exactly. And speaking of reasoning, Google DeepMind just published a paper on their new approach to mathematical problem-solving that's getting a lot of attention.

JESSICA: Oh yes! They're calling it "Chain of Verification" - basically teaching AI to double-check its own work. The accuracy improvements are impressive.

NICK: Meanwhile, in the open source world, there's been a flurry of activity around new fine-tuning techniques that make it possible to customize models with much less data.

JESSICA: That's democratizing AI in a real way. Small teams can now build specialized models that rival what only big labs could do a year ago.

NICK: Absolutely. And we can't forget the hardware side - NVIDIA's new chips are shipping, and the benchmarks are looking incredible.

JESSICA: The performance per watt improvements are what really stood out to me. It's not just faster, it's more efficient.

NICK: That's all the time we have for today. Thanks for joining us on the GVT AI Podcast!

JESSICA: Don't forget to subscribe and we'll see you next time!
"""


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        # Load script from file
        with open(sys.argv[1], "r") as f:
            script = f.read()
    else:
        script = SAMPLE_SCRIPT
    
    output_dir = "/Users/nicholashalstead/Projects/ai-video-podcast/episodes/test_full"
    final_output = "/Users/nicholashalstead/Projects/ai-video-podcast/episodes/test_full/podcast_full.mp4"
    
    success = generate_podcast(script, output_dir, final_output)
    sys.exit(0 if success else 1)
