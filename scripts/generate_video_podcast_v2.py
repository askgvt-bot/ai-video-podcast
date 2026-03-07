#!/usr/bin/env python3
"""
AI Video Podcast Generator v2 - with Layout Support

Supports three layout modes:
- nick_solo: Full screen Nick
- jessica_solo: Full screen Jessica  
- split_screen: Both hosts side-by-side

For split_screen, generates both videos separately then composites.
"""

import os
import sys
import json
import time
import base64
import requests
import subprocess
from pathlib import Path
from typing import Literal

# === CONFIGURATION ===
COMFYUI_URL = "https://okzrfdtlyvcf57-8188.proxy.runpod.net"
# === TTS (Voicebox - local Qwen3-TTS via MLX) ===
VOICEBOX_URL = os.environ.get("VOICEBOX_URL", "http://localhost:8100")
VOICEBOX_PROFILES = {
    "nick": "575ef790-8170-4a31-b217-aa5aac7f5872",
    "jessica": "8089b4a7-5204-4122-be24-70b2c8fcdf4a",
}

# Host configurations
HOSTS = {
    "nick": {
        "name": "Nick",
        "voicebox_profile": VOICEBOX_PROFILES["nick"],
        "solo_image": "nick_host_left_single.png",
        "half_image": "nick_half_front.png",
    },
    "jessica": {
        "name": "Jessica", 
        "voicebox_profile": VOICEBOX_PROFILES["jessica"],
        "solo_image": "jessica_host_right_single.png",
        "half_image": "jessica_half_front.png",
    }
}

# Layout type
LayoutType = Literal["nick_solo", "jessica_solo", "split_screen"]

# === SEGMENT STRUCTURE ===
class Segment:
    def __init__(self, speaker: str, text: str, layout: LayoutType = None):
        self.speaker = speaker.lower()
        self.text = text
        # Auto-determine layout if not specified
        if layout is None:
            self.layout = f"{self.speaker}_solo"
        else:
            self.layout = layout
    
    def __repr__(self):
        return f"Segment({self.speaker}, layout={self.layout}, text={self.text[:30]}...)"


def parse_script(script_text: str) -> list[Segment]:
    """
    Parse script with optional layout hints.
    
    Format:
    [NICK] text here
    [JESSICA] text here
    [BOTH] text here  # Creates split_screen
    [NICK:split] text here  # Force split_screen for Nick speaking
    """
    segments = []
    lines = script_text.strip().split('\n')
    
    current_speaker = None
    current_text = []
    current_layout = None
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # Check for speaker tag
        if line.startswith('[') and ']' in line:
            # Save previous segment
            if current_speaker and current_text:
                text = ' '.join(current_text).strip()
                if text:
                    segments.append(Segment(current_speaker, text, current_layout))
            
            # Parse new speaker
            tag = line[1:line.index(']')].upper()
            text_after = line[line.index(']')+1:].strip()
            
            # Parse layout hint
            if ':' in tag:
                speaker, hint = tag.split(':', 1)
                if hint == 'SPLIT':
                    current_layout = 'split_screen'
                else:
                    current_layout = None
            elif tag == 'BOTH':
                speaker = 'NICK'  # Primary speaker for split
                current_layout = 'split_screen'
            else:
                speaker = tag
                current_layout = None
            
            current_speaker = speaker
            current_text = [text_after] if text_after else []
        else:
            # Continuation of current speaker
            if current_speaker:
                current_text.append(line)
    
    # Save final segment
    if current_speaker and current_text:
        text = ' '.join(current_text).strip()
        if text:
            segments.append(Segment(current_speaker, text, current_layout))
    
    return segments


def generate_tts_voicebox(text: str, profile_id: str, output_path: str) -> str:
    """Generate TTS audio using local Voicebox (Qwen3-TTS via MLX)."""
    url = f"{VOICEBOX_URL}/generate"
    data = {"text": text, "profile_id": profile_id, "language": "en"}
    
    response = requests.post(url, json=data)
    response.raise_for_status()
    result = response.json()
    
    audio_response = requests.get(f"{VOICEBOX_URL}/audio/{result['id']}")
    audio_response.raise_for_status()
    
    wav_path = output_path.replace('.mp3', '.wav')
    with open(wav_path, 'wb') as f:
        f.write(audio_response.content)
    
    subprocess.run(['ffmpeg', '-y', '-i', wav_path, '-b:a', '192k', output_path],
                    capture_output=True, check=True)
    if os.path.exists(wav_path) and wav_path != output_path:
        os.remove(wav_path)
    
    return output_path


def generate_tts(text: str, output_path: str, speaker: str = None) -> str:
    """Generate TTS audio using Voicebox."""
    if speaker and speaker in VOICEBOX_PROFILES:
        profile_id = VOICEBOX_PROFILES[speaker]
    else:
        profile_id = VOICEBOX_PROFILES["nick"]
    print(f"  🎙️ Voicebox (local): {speaker or 'default'}")
    return generate_tts_voicebox(text, profile_id, output_path)


def upload_to_comfyui(file_path: str, subfolder: str = "") -> str:
    """Upload file to ComfyUI input folder."""
    url = f"{COMFYUI_URL}/upload/image"
    
    with open(file_path, 'rb') as f:
        files = {'image': (os.path.basename(file_path), f)}
        data = {'subfolder': subfolder, 'overwrite': 'true'}
        
        response = requests.post(
            url, 
            files=files, 
            data=data,
            headers={'User-Agent': 'GVT-Podcast/1.0'}
        )
        response.raise_for_status()
    
    result = response.json()
    return result.get('name', os.path.basename(file_path))


def generate_infinitetalk_video(
    audio_filename: str,
    image_filename: str,
    output_path: str,
    workflow_path: str = None
) -> str:
    """Generate video using InfiniteTalk via ComfyUI API."""
    
    # Load workflow
    if workflow_path is None:
        workflow_path = Path(__file__).parent / "video" / "infinitetalk_api_workflow.json"
    
    with open(workflow_path) as f:
        workflow = json.load(f)
    
    # Update workflow with our files
    # Node 125: LoadAudio
    workflow["125"]["inputs"]["audio"] = audio_filename
    
    # Node 228: VHS_LoadVideo (reference image)
    workflow["228"]["inputs"]["video"] = image_filename
    
    # Queue the prompt
    response = requests.post(
        f"{COMFYUI_URL}/prompt",
        json={"prompt": workflow},
        headers={'User-Agent': 'GVT-Podcast/1.0'}
    )
    response.raise_for_status()
    
    result = response.json()
    prompt_id = result['prompt_id']
    print(f"  ⏳ Queued: {prompt_id}")
    
    # Poll for completion
    while True:
        time.sleep(5)
        history = requests.get(
            f"{COMFYUI_URL}/history/{prompt_id}",
            headers={'User-Agent': 'GVT-Podcast/1.0'}
        ).json()
        
        if prompt_id in history:
            outputs = history[prompt_id].get('outputs', {})
            if outputs:
                # Find video output (node 131 - VideoCombine)
                if '131' in outputs and 'gifs' in outputs['131']:
                    video_info = outputs['131']['gifs'][0]
                    video_filename = video_info['filename']
                    subfolder = video_info.get('subfolder', '')
                    
                    # Download the video
                    download_url = f"{COMFYUI_URL}/view"
                    params = {
                        'filename': video_filename,
                        'subfolder': subfolder,
                        'type': 'output'
                    }
                    
                    video_response = requests.get(
                        download_url, 
                        params=params,
                        headers={'User-Agent': 'GVT-Podcast/1.0'}
                    )
                    video_response.raise_for_status()
                    
                    with open(output_path, 'wb') as f:
                        f.write(video_response.content)
                    
                    print(f"  ✓ Video generated: {video_filename}")
                    return output_path
            
            # Check for errors
            status = history[prompt_id].get('status', {})
            if status.get('status_str') == 'error':
                raise Exception(f"Generation failed: {status}")
    
    return None


def composite_split_screen(
    left_video: str,
    right_video: str,
    output_path: str,
    width: int = 1280,
    height: int = 720
) -> str:
    """Composite two videos side-by-side using ffmpeg."""
    
    half_width = width // 2
    
    cmd = [
        'ffmpeg', '-y',
        '-i', left_video,
        '-i', right_video,
        '-filter_complex',
        f'[0:v]scale={half_width}:{height}:force_original_aspect_ratio=decrease,pad={half_width}:{height}:(ow-iw)/2:(oh-ih)/2[left];'
        f'[1:v]scale={half_width}:{height}:force_original_aspect_ratio=decrease,pad={half_width}:{height}:(ow-iw)/2:(oh-ih)/2[right];'
        f'[left][right]hstack=inputs=2[v];'
        f'[0:a][1:a]amix=inputs=2:duration=longest[a]',
        '-map', '[v]',
        '-map', '[a]',
        '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
        '-c:a', 'aac', '-b:a', '192k',
        output_path
    ]
    
    subprocess.run(cmd, check=True, capture_output=True)
    return output_path


def stitch_videos(video_paths: list[str], output_path: str) -> str:
    """Concatenate all segment videos into final podcast."""
    
    # Create concat file
    concat_file = Path(output_path).parent / "concat.txt"
    with open(concat_file, 'w') as f:
        for path in video_paths:
            f.write(f"file '{path}'\n")
    
    cmd = [
        'ffmpeg', '-y',
        '-f', 'concat', '-safe', '0',
        '-i', str(concat_file),
        '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
        '-c:a', 'aac', '-b:a', '192k',
        output_path
    ]
    
    subprocess.run(cmd, check=True, capture_output=True)
    concat_file.unlink()
    
    return output_path


def generate_podcast(
    script_text: str,
    output_dir: str,
    hosts_dir: str = None,
    workflow_path: str = None
) -> str:
    """
    Main pipeline: parse script → TTS → video → stitch
    
    Handles layout modes automatically.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    if hosts_dir is None:
        hosts_dir = Path(__file__).parent.parent / "hosts" / "reference"
    else:
        hosts_dir = Path(hosts_dir)
    
    # Parse script
    segments = parse_script(script_text)
    print(f"\n📝 Parsed {len(segments)} segments")
    for i, seg in enumerate(segments):
        print(f"   {i+1}. [{seg.speaker.upper()}] layout={seg.layout}")
    
    # Upload host images to ComfyUI
    print("\n📤 Uploading host images...")
    uploaded_images = {}
    for host_id, config in HOSTS.items():
        for img_type in ['solo_image', 'half_image']:
            img_path = hosts_dir / config[img_type]
            if img_path.exists():
                uploaded_name = upload_to_comfyui(str(img_path))
                uploaded_images[f"{host_id}_{img_type}"] = uploaded_name
                print(f"   ✓ {config[img_type]} → {uploaded_name}")
    
    # Process each segment
    video_paths = []
    
    for i, segment in enumerate(segments):
        print(f"\n🎬 Segment {i+1}/{len(segments)} [{segment.speaker.upper()}] ({segment.layout})")
        print(f'   "{segment.text[:50]}..."')
        
        host_config = HOSTS[segment.speaker]
        
        # Generate TTS
        audio_path = output_dir / f"segment_{i:03d}_{segment.speaker}.mp3"
        generate_tts(segment.text, str(audio_path), speaker=segment.speaker)
        print(f"  ✓ Generated TTS: {audio_path}")
        
        # Upload audio
        audio_name = upload_to_comfyui(str(audio_path))
        print(f"  ✓ Uploaded audio: {audio_name}")
        
        if segment.layout == 'split_screen':
            # Generate both hosts and composite
            print("  🎥 Generating split-screen (both hosts)...")
            
            # Generate Nick's video
            nick_video = output_dir / f"segment_{i:03d}_nick_half.mp4"
            nick_image = uploaded_images.get('nick_half_image', 'nick_half_front.png')
            generate_infinitetalk_video(audio_name, nick_image, str(nick_video), workflow_path)
            
            # Generate Jessica's video (reuse same audio for lip sync)
            jessica_video = output_dir / f"segment_{i:03d}_jessica_half.mp4"
            jessica_image = uploaded_images.get('jessica_half_image', 'jessica_half_front.png')
            generate_infinitetalk_video(audio_name, jessica_image, str(jessica_video), workflow_path)
            
            # Composite side-by-side
            final_video = output_dir / f"segment_{i:03d}_split.mp4"
            composite_split_screen(str(nick_video), str(jessica_video), str(final_video))
            print(f"  ✓ Composited split-screen: {final_video}")
            
            video_paths.append(str(final_video))
        else:
            # Solo shot
            video_path = output_dir / f"segment_{i:03d}_{segment.speaker}.mp4"
            
            # Use solo image for full-screen shots
            image_key = f"{segment.speaker}_solo_image"
            image_name = uploaded_images.get(image_key, host_config['solo_image'])
            
            generate_infinitetalk_video(audio_name, image_name, str(video_path), workflow_path)
            print(f"  ✓ Downloaded: {video_path}")
            
            video_paths.append(str(video_path))
    
    # Stitch all segments
    print(f"\n🎞 Stitching {len(video_paths)} segments...")
    final_path = output_dir / "podcast_final.mp4"
    stitch_videos(video_paths, str(final_path))
    print(f"✓ Final video: {final_path}")
    
    return str(final_path)


# === SAMPLE SCRIPT WITH LAYOUT HINTS ===
SAMPLE_SCRIPT_V2 = """
[BOTH] Welcome to the GVT AI Podcast! I'm Nick Halstead, and joining me as always is Jessica.

[JESSICA] Hey everyone! Great to be here. Nick, we've got some exciting stories this week.

[NICK] Absolutely! Let's start with the big OpenAI news. They've just announced GPT-5 with native video understanding.

[JESSICA] This is huge! It can watch videos in real-time and answer questions about what's happening. The demos look incredible.

[NICK:split] What really stands out to me is the multimodal reasoning. It's not just watching - it's understanding context, making predictions.

[JESSICA] And the implications for accessibility are massive. Real-time video descriptions, automatic captioning that actually understands context.

[NICK] Meanwhile, Google DeepMind dropped their new paper on "Adaptive Reasoning Chains" - basically AI that knows when to think harder.

[JESSICA] Right! Instead of using the same compute for every question, it dynamically allocates more reasoning steps for complex problems.

[NICK] The efficiency gains are remarkable - 40% less compute for simple tasks while improving on hard benchmarks.

[JESSICA] That's the sweet spot everyone's been chasing - better AND cheaper.

[BOTH] That's all for this week! Thanks for watching the GVT AI Podcast.

[JESSICA] Don't forget to subscribe, and we'll see you next time!
"""


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate AI video podcast with layout support")
    parser.add_argument("--script", "-s", help="Script file or use --sample for demo")
    parser.add_argument("--sample", action="store_true", help="Use sample script")
    parser.add_argument("--output", "-o", default="episodes/latest", help="Output directory")
    parser.add_argument("--hosts", help="Host images directory")
    parser.add_argument("--workflow", help="ComfyUI workflow JSON path")
    
    args = parser.parse_args()
    
    if args.sample:
        script = SAMPLE_SCRIPT_V2
    elif args.script:
        with open(args.script) as f:
            script = f.read()
    else:
        print("Usage: python generate_video_podcast_v2.py --sample")
        print("       python generate_video_podcast_v2.py --script episode.txt")
        sys.exit(1)
    
    project_root = Path(__file__).parent.parent
    output_dir = project_root / args.output
    hosts_dir = project_root / "hosts" / "reference" if not args.hosts else Path(args.hosts)
    
    workflow_path = None
    if args.workflow:
        workflow_path = Path(args.workflow)
    
    generate_podcast(script, str(output_dir), str(hosts_dir), workflow_path)
