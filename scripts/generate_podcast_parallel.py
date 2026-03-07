#!/usr/bin/env python3
"""
AI Video Podcast Generator - Parallel Edition

Full pipeline with multi-pod scaling support:
1. Parse script with layout hints
2. Generate all TTS upfront
3. Spin up pod pool
4. Distribute segments across pods
5. Generate videos in parallel
6. Stitch final output
7. Optionally shutdown pods
"""

import os
import sys
import json
import time
import asyncio
import subprocess
import requests
from pathlib import Path
from typing import Literal, Optional
from dataclasses import dataclass

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Import orchestrator
from pod_orchestrator import PodOrchestrator, ParallelVideoGenerator, estimate_cost, Pod

# === CONFIGURATION ===
# === TTS (Voicebox - local Qwen3-TTS via MLX) ===
VOICEBOX_URL = os.environ.get("VOICEBOX_URL", "http://localhost:8100")
VOICEBOX_PROFILES = {
    "nick": "575ef790-8170-4a31-b217-aa5aac7f5872",
    "jessica": "8089b4a7-5204-4122-be24-70b2c8fcdf4a",
}

# Host configurations - simplified for always side-by-side
HOSTS = {
    "nick": {
        "name": "Nick",
        "voicebox_profile": VOICEBOX_PROFILES["nick"],
        "image": "nick_480_final.png",  # 480x480 square - matches 480p model native res
        "loop": "nick_listening_loop_480.mp4",  # 480x480 idle animation
    },
    "jessica": {
        "name": "Jessica",
        "voicebox_profile": VOICEBOX_PROFILES["jessica"],
        "image": "jessica_480_final.png",  # 480x480 square - matches 480p model native res
        "loop": "jessica_listening_loop_480.mp4",  # 480x480 idle animation
    }
}

LayoutType = Literal["nick_solo", "jessica_solo", "split_screen"]


@dataclass
class Segment:
    speaker: str
    text: str
    layout: LayoutType
    index: int = 0
    audio_path: Optional[str] = None
    video_path: Optional[str] = None


def parse_script(script_text: str) -> list[Segment]:
    """
    Parse script with layout hints.
    
    Format:
    [NICK] text          → nick_solo
    [JESSICA] text       → jessica_solo
    [BOTH] text          → split_screen (Nick speaks)
    [NICK:split] text    → split_screen (Nick speaks)
    [JESSICA:split] text → split_screen (Jessica speaks)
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
        
        if line.startswith('[') and ']' in line:
            # Save previous segment
            if current_speaker and current_text:
                text = ' '.join(current_text).strip()
                if text:
                    layout = current_layout or f"{current_speaker.lower()}_solo"
                    segments.append(Segment(
                        speaker=current_speaker.lower(),
                        text=text,
                        layout=layout,
                        index=len(segments)
                    ))
            
            # Parse new tag
            tag = line[1:line.index(']')].upper()
            text_after = line[line.index(']')+1:].strip()
            
            if ':' in tag:
                speaker, hint = tag.split(':', 1)
                speaker = speaker.strip()
                current_layout = 'split_screen' if 'SPLIT' in hint.upper() else None
            elif tag == 'BOTH':
                speaker = 'NICK'
                current_layout = 'split_screen'
            else:
                speaker = tag
                current_layout = None
            
            # Normalize unknown speakers to valid hosts
            if speaker not in ('NICK', 'JESSICA'):
                if 'NICK' in speaker:
                    speaker = 'NICK'
                    current_layout = 'split_screen'
                elif 'JESSICA' in speaker:
                    speaker = 'JESSICA'
                    current_layout = 'split_screen'
                else:
                    # Skip non-host tags (OUTRO, SFX, etc.)
                    current_speaker = None
                    current_text = []
                    continue
            
            current_speaker = speaker
            current_text = [text_after] if text_after else []
        else:
            if current_speaker:
                current_text.append(line)
    
    # Final segment
    if current_speaker and current_text:
        text = ' '.join(current_text).strip()
        if text:
            layout = current_layout or f"{current_speaker.lower()}_solo"
            segments.append(Segment(
                speaker=current_speaker.lower(),
                text=text,
                layout=layout,
                index=len(segments)
            ))
    
    return segments


def generate_tts_voicebox(text: str, profile_id: str, output_path: str) -> str:
    """Generate TTS audio using local Voicebox (Qwen3-TTS via MLX)."""
    url = f"{VOICEBOX_URL}/generate"
    data = {
        "text": text,
        "profile_id": profile_id,
        "language": "en"
    }
    
    response = requests.post(url, json=data)
    response.raise_for_status()
    result = response.json()
    
    # Download the generated audio
    audio_id = result["id"]
    audio_response = requests.get(f"{VOICEBOX_URL}/audio/{audio_id}")
    audio_response.raise_for_status()
    
    # Voicebox outputs WAV; convert to mp3 for consistency
    wav_path = output_path.replace('.mp3', '.wav')
    with open(wav_path, 'wb') as f:
        f.write(audio_response.content)
    
    # Convert WAV to MP3
    subprocess.run([
        'ffmpeg', '-y', '-i', wav_path, '-b:a', '192k', output_path
    ], capture_output=True, check=True)
    
    # Clean up WAV
    if os.path.exists(wav_path) and wav_path != output_path:
        os.remove(wav_path)
    
    return output_path


def generate_tts(text: str, output_path: str, speaker: str = None) -> str:
    """Generate TTS audio using Voicebox."""
    if speaker and speaker in VOICEBOX_PROFILES:
        profile_id = VOICEBOX_PROFILES[speaker]
    else:
        profile_id = VOICEBOX_PROFILES["nick"]  # default
    print(f"  🎙️ Voicebox (local): {speaker or 'default'}")
    return generate_tts_voicebox(text, profile_id, output_path)


def composite_split_screen(
    speaker_video: str,
    listener_loop: str,
    output_path: str,
    speaker_side: str = "left",  # Which side the speaker is on
) -> str:
    """
    Composite speaking host video with looped listening animation.
    Input: 480x480 speaker video + 480x480 listener loop video
    Output: 960x480 side-by-side (Nick left, Jessica right)
    
    The listener loop is repeated as needed to match speaker video duration.
    """
    if speaker_side == "left":
        # Speaker on left, listener on right
        cmd = [
            'ffmpeg', '-y',
            '-i', speaker_video,
            '-stream_loop', '-1', '-i', listener_loop,  # Loop listener video
            '-filter_complex',
            '[0:v]scale=480:480[left];'
            '[1:v]scale=480:480[right];'
            '[left][right]hstack=inputs=2[v]',
            '-map', '[v]',
            '-map', '0:a',
            '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
            '-c:a', 'aac', '-b:a', '192k',
            '-shortest',
            output_path
        ]
    else:
        # Speaker on right, listener on left
        cmd = [
            'ffmpeg', '-y',
            '-stream_loop', '-1', '-i', listener_loop,  # Loop listener video
            '-i', speaker_video,
            '-filter_complex',
            '[0:v]scale=480:480[left];'
            '[1:v]scale=480:480[right];'
            '[left][right]hstack=inputs=2[v]',
            '-map', '[v]',
            '-map', '1:a',
            '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
            '-c:a', 'aac', '-b:a', '192k',
            '-shortest',
            output_path
        ]
    
    subprocess.run(cmd, check=True, capture_output=True)
    return output_path


def scale_to_full_width(
    input_video: str,
    output_path: str,
    width: int = 1280,
    height: int = 720
) -> str:
    """
    Scale solo shot to full width by scaling up and cropping.
    Input: 480x480 square
    Output: 1280x720 landscape (crops top/bottom)
    """
    # Scale to fill width, then crop height
    # 480x480 -> scale to 1280x1280 -> crop to 1280x720
    cmd = [
        'ffmpeg', '-y',
        '-i', input_video,
        '-vf', f'scale={width}:-1,crop={width}:{height}',
        '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
        '-c:a', 'aac', '-b:a', '192k',
        output_path
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return output_path


def stitch_videos(video_paths: list[str], output_path: str) -> str:
    """Concatenate videos into final output."""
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


async def generate_podcast_parallel(
    script_text: str,
    output_dir: str,
    hosts_dir: str,
    num_pods: int = 2,
    gpu_type: str = "A40",
    existing_pods: list[Pod] = None,
    keep_pods: bool = True
) -> str:
    """
    Main pipeline with parallel pod generation.
    
    Args:
        script_text: Script with speaker tags
        output_dir: Where to save outputs
        hosts_dir: Directory with host images
        num_pods: Number of pods to spin up
        gpu_type: GPU type (A40, RTX4090, etc.)
        existing_pods: Use existing pods instead of creating new
        keep_pods: Keep pods running after generation
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    hosts_dir = Path(hosts_dir)
    
    # Parse script
    segments = parse_script(script_text)
    print(f"\n📝 Parsed {len(segments)} segments:")
    for seg in segments:
        print(f"   {seg.index+1}. [{seg.speaker.upper()}] {seg.layout} - {seg.text[:40]}...")
    
    # Count jobs (split_screen = 2 jobs)
    total_jobs = sum(2 if s.layout == 'split_screen' else 1 for s in segments)
    
    # Estimate
    est = estimate_cost(total_jobs, num_pods, gpu_type)
    print(f"\n📊 Estimate: ~{est['estimated_minutes']} mins, ~${est['estimated_cost_usd']}")
    
    # === PHASE 1: Generate all TTS ===
    print(f"\n🎤 Generating TTS for {len(segments)} segments...")
    for seg in segments:
        audio_path = output_dir / f"segment_{seg.index:03d}_{seg.speaker}.mp3"
        generate_tts(seg.text, str(audio_path), speaker=seg.speaker)
        seg.audio_path = str(audio_path)
        print(f"  ✓ Segment {seg.index+1}: {audio_path.name}")
    
    # === PHASE 2: Spin up pods ===
    if existing_pods:
        pods = existing_pods
        print(f"\n♻️  Using {len(pods)} existing pods")
    else:
        orch = PodOrchestrator(num_pods=num_pods, gpu_type=gpu_type)
        pods = orch.spin_up_pool()
        
        if not pods:
            raise Exception("Failed to start any pods!")
    
    # === PHASE 3: Build job list ===
    # SIMPLIFIED: Always side-by-side. Generate video for speaker only.
    jobs = []
    
    for seg in segments:
        speaker = seg.speaker
        image_path = hosts_dir / HOSTS[speaker]["image"]  # 480x480 square
        output_path = output_dir / f"segment_{seg.index:03d}_{speaker}_speaking.mp4"
        jobs.append({
            "audio": seg.audio_path,
            "image": str(image_path),
            "output": str(output_path),
            "segment": seg,
            "host": speaker
        })
    
    print(f"\n🎬 {len(jobs)} generation jobs across {len(pods)} pods")
    
    # === PHASE 4: Generate videos ===
    generator = ParallelVideoGenerator(pods)
    
    if len(pods) == 1:
        # Single pod: process sequentially to avoid queue backup
        print("   (Single pod - processing sequentially)")
        results = []
        for i, job in enumerate(jobs):
            # Resume logic: skip segments that already have video
            output_file = Path(job["output"])
            if output_file.exists() and output_file.stat().st_size > 10000:
                print(f"\n⏭️  Job {i+1}/{len(jobs)} - SKIPPING (video exists: {output_file.name})")
                results.append(str(output_file))
                continue
            print(f"\n🎬 Job {i+1}/{len(jobs)}")
            result = await generator.generate_segment_async(
                pod=pods[0],
                segment_idx=i,
                audio_path=job["audio"],
                image_path=job["image"],
                output_path=job["output"]
            )
            results.append(result[2] if result[1] else "")
    else:
        # Multiple pods: distribute in parallel
        job_inputs = [{"audio": j["audio"], "image": j["image"], "output": j["output"]} for j in jobs]
        results = await generator.generate_all_parallel(job_inputs)
    
    # === PHASE 5: Post-process videos ===
    # SIMPLIFIED: Always side-by-side (Nick left, Jessica right)
    print("\n🎞️ Compositing side-by-side segments...")
    print("   (Nick always left, Jessica always right, listener loops)")
    
    final_segment_videos = {}  # {segment_index: video_path}
    
    for seg in segments:
        speaker = seg.speaker
        other_host = "jessica" if speaker == "nick" else "nick"
        speaker_side = "left" if speaker == "nick" else "right"
        
        raw_video = output_dir / f"segment_{seg.index:03d}_{speaker}_speaking.mp4"
        listener_loop = hosts_dir / HOSTS[other_host]["loop"]
        composite_path = output_dir / f"segment_{seg.index:03d}_final.mp4"
        
        if raw_video.exists():
            composite_split_screen(
                speaker_video=str(raw_video),
                listener_loop=str(listener_loop),
                output_path=str(composite_path),
                speaker_side=speaker_side
            )
            final_segment_videos[seg.index] = str(composite_path)
            print(f"  ✓ Segment {seg.index+1}: {speaker} speaking, {other_host} listening")
        else:
            print(f"  ✗ Missing video for segment {seg.index+1}")
    
    # === PHASE 6: Stitch final video ===
    print("\n🎬 Stitching final video...")
    
    ordered_videos = [final_segment_videos[i] for i in sorted(final_segment_videos.keys())]
    final_path = output_dir / "podcast_final.mp4"
    stitch_videos(ordered_videos, str(final_path))
    
    print(f"\n✅ Final video: {final_path}")
    
    # === PHASE 7: Cleanup ===
    if not keep_pods and not existing_pods:
        orch.shutdown_pool(terminate=False)
        print("🛑 Pods stopped (can restart later)")
    
    return str(final_path)


# === SAMPLE SCRIPT ===
SAMPLE_SCRIPT = """
[BOTH] Welcome to the GVT AI Podcast! I'm Nick Halstead.

[JESSICA] And I'm Jessica! We've got some exciting AI news this week.

[NICK] Let's dive in. OpenAI just announced their latest model with video understanding.

[JESSICA] The demos are incredible - real-time video analysis with natural language responses.

[NICK:split] What excites me most is the potential for accessibility. Imagine real-time video descriptions for the visually impaired.

[JESSICA] And the business applications - automated video analysis, content moderation, security.

[NICK] Meanwhile Google DeepMind published their adaptive reasoning paper.

[JESSICA] Right - AI that knows when to think harder. More compute for complex problems, less for simple ones.

[BOTH] That's all for today! Thanks for watching.

[JESSICA] Subscribe and we'll see you next time!
"""


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate AI video podcast with parallel scaling")
    parser.add_argument("--script", "-s", help="Script file path")
    parser.add_argument("--sample", action="store_true", help="Use sample script")
    parser.add_argument("--output", "-o", default="episodes/parallel_test", help="Output directory")
    parser.add_argument("--hosts", help="Host images directory")
    parser.add_argument("--pods", "-n", type=int, default=2, help="Number of pods")
    parser.add_argument("--gpu", choices=["A40", "RTX4090", "A100-40"], default="A40")
    parser.add_argument("--keep-pods", action="store_true", help="Keep pods running after")
    parser.add_argument("--use-existing", action="store_true", help="Use existing running pods")
    parser.add_argument("--dedicated-pod", action="store_true", help="Use the dedicated pod (okzrfdtlyvcf57)")
    parser.add_argument("--pod-id", default=None, help="Managed pod ID (auto start/stop)")
    parser.add_argument("--estimate-only", action="store_true", help="Just show cost estimate")
    
    args = parser.parse_args()
    
    # Load script
    if args.sample:
        script = SAMPLE_SCRIPT
    elif args.script:
        with open(args.script) as f:
            script = f.read()
    else:
        print("Usage: python generate_podcast_parallel.py --sample")
        print("       python generate_podcast_parallel.py --script episode.txt")
        sys.exit(1)
    
    # Paths
    project_root = Path(__file__).parent.parent
    output_dir = project_root / args.output
    hosts_dir = Path(args.hosts) if args.hosts else project_root / "hosts" / "reference"
    
    # Parse and estimate
    segments = parse_script(script)
    total_jobs = sum(2 if s.layout == 'split_screen' else 1 for s in segments)
    
    if args.estimate_only:
        est = estimate_cost(total_jobs, args.pods, args.gpu)
        print(f"\n📊 Estimate for {len(segments)} segments ({total_jobs} jobs):")
        print(f"   Pods: {est['pods']} × {est['gpu']} @ ${est['price_per_pod_hour']}/hr")
        print(f"   Time: ~{est['estimated_minutes']} minutes")
        print(f"   Cost: ~${est['estimated_cost_usd']}")
        sys.exit(0)
    
    # Get existing pods if requested
    managed_pod_id = None
    existing_pods = None
    if args.pod_id:
        managed_pod_id = args.pod_id
        orch = PodOrchestrator()
        comfyui_url = orch.start_and_wait(args.pod_id)
        if not comfyui_url:
            print(f"❌ Failed to start pod {args.pod_id}")
            sys.exit(1)
        pod = Pod(id=args.pod_id, name=args.pod_id, status='READY')
        pod.comfyui_url = comfyui_url
        existing_pods = [pod]
        print(f"✅ Using managed pod: {comfyui_url}")
    elif args.dedicated_pod:
        # Use the known dedicated pod directly (no API call needed)
        DEDICATED_POD_ID = "okzrfdtlyvcf57"
        DEDICATED_POD_URL = f"https://{DEDICATED_POD_ID}-8188.proxy.runpod.net"
        
        # Verify it's accessible
        try:
            resp = requests.get(f"{DEDICATED_POD_URL}/system_stats", 
                              headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
            if resp.status_code == 200:
                pod = Pod(id=DEDICATED_POD_ID, name="accessible_purple_fish", status='READY')
                pod.comfyui_url = DEDICATED_POD_URL
                existing_pods = [pod]
                print(f"✅ Using dedicated pod: {DEDICATED_POD_URL}")
            else:
                print(f"❌ Dedicated pod not responding (status {resp.status_code})")
                sys.exit(1)
        except Exception as e:
            print(f"❌ Cannot reach dedicated pod: {e}")
            sys.exit(1)
    elif args.use_existing:
        orch = PodOrchestrator()
        pod_list = orch.list_my_pods()
        existing_pods = []
        for p in pod_list:
            if p['desiredStatus'] == 'RUNNING':
                pod = Pod(id=p['id'], name=p['name'], status='RUNNING')
                url = orch.get_comfyui_url(p['id'])
                if url:
                    pod.comfyui_url = url
                    pod.status = 'READY'
                    existing_pods.append(pod)
        
        if not existing_pods:
            print("No running pods found! Remove --use-existing to create new ones.")
            sys.exit(1)
        
        print(f"Found {len(existing_pods)} running pods")
    
    # Run
    try:
        asyncio.run(generate_podcast_parallel(
            script_text=script,
            output_dir=str(output_dir),
            hosts_dir=str(hosts_dir),
            num_pods=args.pods,
            gpu_type=args.gpu,
            existing_pods=existing_pods,
            keep_pods=args.keep_pods
        ))
    finally:
        if managed_pod_id and not args.keep_pods:
            print(f"\n🛑 Stopping managed pod {managed_pod_id}...")
            try:
                orch.stop_pod(managed_pod_id)
                print(f"   ✓ Pod stopped")
            except Exception as e:
                print(f"   ✗ Failed to stop pod: {e}")
