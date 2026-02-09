"""
InfiniteTalk RunPod Handler

Generates lip-synced video from image + audio using MeiGen-AI/InfiniteTalk.
Supports unlimited video length - perfect for podcasts.
"""

import os
import sys
import json
import time
import base64
import tempfile
import subprocess
from pathlib import Path
from typing import Optional
import httpx
import runpod

# Add InfiniteTalk to path
sys.path.insert(0, '/app/InfiniteTalk')

# Global model instance (loaded once, reused)
MODEL = None
WEIGHTS_DIR = Path('/app/InfiniteTalk/weights')


def download_models():
    """Download model weights if not present"""
    from huggingface_hub import snapshot_download, hf_hub_download
    
    # Base model
    base_model = WEIGHTS_DIR / 'Wan2.1-I2V-14B-480P'
    if not base_model.exists():
        print("Downloading Wan2.1-I2V-14B-480P...")
        snapshot_download(
            'Wan-AI/Wan2.1-I2V-14B-480P',
            local_dir=str(base_model),
            local_dir_use_symlinks=False
        )
    
    # Audio encoder
    wav2vec = WEIGHTS_DIR / 'chinese-wav2vec2-base'
    if not wav2vec.exists():
        print("Downloading chinese-wav2vec2-base...")
        snapshot_download(
            'TencentGameMate/chinese-wav2vec2-base',
            local_dir=str(wav2vec),
            local_dir_use_symlinks=False
        )
        # Get the safetensors version
        hf_hub_download(
            'TencentGameMate/chinese-wav2vec2-base',
            'model.safetensors',
            revision='refs/pr/1',
            local_dir=str(wav2vec)
        )
    
    # InfiniteTalk weights
    infinitetalk = WEIGHTS_DIR / 'InfiniteTalk'
    if not infinitetalk.exists():
        print("Downloading InfiniteTalk weights...")
        snapshot_download(
            'MeiGen-AI/InfiniteTalk',
            local_dir=str(infinitetalk),
            local_dir_use_symlinks=False
        )
    
    print("All models ready!")


def download_file(url: str, dest: Path) -> Path:
    """Download a file from URL"""
    print(f"Downloading: {url}")
    response = httpx.get(url, follow_redirects=True, timeout=300)
    response.raise_for_status()
    dest.write_bytes(response.content)
    return dest


def upload_to_s3(file_path: Path, bucket: str, key: str) -> str:
    """Upload file to S3 and return URL (if configured)"""
    import boto3
    
    s3 = boto3.client('s3')
    s3.upload_file(str(file_path), bucket, key)
    return f"https://{bucket}.s3.amazonaws.com/{key}"


def generate_video(
    image_path: Path,
    audio_path: Path,
    output_path: Path,
    resolution: str = '480',
    low_vram: bool = True,
    sample_steps: int = 40,
    audio_cfg: float = 4.0,
    text_cfg: float = 5.0,
    use_quantization: bool = False
) -> Path:
    """
    Generate lip-synced video using InfiniteTalk.
    
    Args:
        image_path: Path to source image
        audio_path: Path to audio file
        output_path: Where to save the video
        resolution: '480' or '720'
        low_vram: Use low VRAM mode
        sample_steps: Inference steps (more = better quality, slower)
        audio_cfg: Audio guidance scale (3-5 optimal)
        text_cfg: Text guidance scale
        use_quantization: Use FP8 quantization for even lower VRAM
    """
    # Create input JSON for InfiniteTalk
    input_config = {
        "source_image": str(image_path),
        "audio_path": str(audio_path),
        "prompt": "A person talking naturally with expressive facial movements"
    }
    
    input_json = output_path.parent / 'input.json'
    with open(input_json, 'w') as f:
        json.dump([input_config], f)
    
    # Build command
    cmd = [
        'python', '/app/InfiniteTalk/generate_infinitetalk.py',
        '--ckpt_dir', str(WEIGHTS_DIR / 'Wan2.1-I2V-14B-480P'),
        '--wav2vec_dir', str(WEIGHTS_DIR / 'chinese-wav2vec2-base'),
        '--infinitetalk_dir', str(WEIGHTS_DIR / 'InfiniteTalk/single/infinitetalk.safetensors'),
        '--input_json', str(input_json),
        '--size', f'infinitetalk-{resolution}',
        '--sample_steps', str(sample_steps),
        '--sample_audio_guide_scale', str(audio_cfg),
        '--sample_text_guide_scale', str(text_cfg),
        '--mode', 'streaming',
        '--motion_frame', '9',
        '--save_file', str(output_path.parent / 'output')
    ]
    
    if low_vram:
        cmd.extend(['--num_persistent_param_in_dit', '0'])
    
    if use_quantization:
        cmd.extend([
            '--quant', 'fp8',
            '--quant_dir', str(WEIGHTS_DIR / 'InfiniteTalk/quant_models/infinitetalk_single_fp8.safetensors')
        ])
    
    print(f"Running: {' '.join(cmd[:5])}...")
    
    # Run generation
    start_time = time.time()
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd='/app/InfiniteTalk'
    )
    
    elapsed = time.time() - start_time
    print(f"Generation took {elapsed:.1f}s")
    
    if result.returncode != 0:
        print(f"STDOUT: {result.stdout}")
        print(f"STDERR: {result.stderr}")
        raise RuntimeError(f"InfiniteTalk failed: {result.stderr}")
    
    # Find output file
    output_dir = output_path.parent / 'output'
    video_files = list(output_dir.glob('*.mp4'))
    if not video_files:
        raise FileNotFoundError(f"No output video found in {output_dir}")
    
    # Move to final location
    video_files[0].rename(output_path)
    
    return output_path


def handler(job):
    """
    RunPod handler function.
    
    Input format:
    {
        "image_url": "https://...",       # URL to source image
        "audio_url": "https://...",       # URL to audio file
        "resolution": "480",              # Optional: 480 or 720
        "low_vram": true,                 # Optional: use low VRAM mode
        "sample_steps": 40,               # Optional: inference steps
        "audio_cfg": 4.0,                 # Optional: audio guidance
        "output_bucket": "my-bucket",     # Optional: S3 bucket for output
        "output_key": "videos/out.mp4"    # Optional: S3 key
    }
    
    Output:
    {
        "video_url": "https://...",       # If S3 configured
        "video_base64": "...",            # If no S3 (fallback)
        "duration_seconds": 120,
        "processing_time_seconds": 45.5
    }
    """
    start_time = time.time()
    
    job_input = job['input']
    
    # Validate input
    if 'image_url' not in job_input:
        return {"error": "image_url is required"}
    if 'audio_url' not in job_input:
        return {"error": "audio_url is required"}
    
    # Create temp directory for this job
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        
        # Download inputs
        image_path = download_file(job_input['image_url'], tmpdir / 'input.jpg')
        audio_path = download_file(job_input['audio_url'], tmpdir / 'input.mp3')
        output_path = tmpdir / 'output.mp4'
        
        # Generate video
        try:
            generate_video(
                image_path=image_path,
                audio_path=audio_path,
                output_path=output_path,
                resolution=job_input.get('resolution', '480'),
                low_vram=job_input.get('low_vram', True),
                sample_steps=job_input.get('sample_steps', 40),
                audio_cfg=job_input.get('audio_cfg', 4.0),
                text_cfg=job_input.get('text_cfg', 5.0),
                use_quantization=job_input.get('use_quantization', False)
            )
        except Exception as e:
            return {"error": str(e)}
        
        # Get video duration
        import subprocess
        probe = subprocess.run([
            'ffprobe', '-v', 'error',
            '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            str(output_path)
        ], capture_output=True, text=True)
        duration = float(probe.stdout.strip()) if probe.stdout.strip() else 0
        
        processing_time = time.time() - start_time
        
        # Upload or return base64
        if job_input.get('output_bucket'):
            video_url = upload_to_s3(
                output_path,
                job_input['output_bucket'],
                job_input.get('output_key', f'infinitetalk/{job["id"]}.mp4')
            )
            return {
                "video_url": video_url,
                "duration_seconds": duration,
                "processing_time_seconds": processing_time
            }
        else:
            # Return as base64 (not recommended for large files)
            video_bytes = output_path.read_bytes()
            video_b64 = base64.b64encode(video_bytes).decode('utf-8')
            return {
                "video_base64": video_b64,
                "duration_seconds": duration,
                "processing_time_seconds": processing_time
            }


# Download models on startup
print("Checking models...")
download_models()

# Start RunPod serverless
runpod.serverless.start({"handler": handler})
