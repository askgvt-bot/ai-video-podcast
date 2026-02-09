"""
RunPod InfiniteTalk Client

Calls the InfiniteTalk RunPod serverless endpoint for video generation.
Much cheaper than fal.ai OmniHuman (~60-70x cheaper).
"""

import os
import time
import httpx
from pathlib import Path
from typing import Optional
from dataclasses import dataclass


@dataclass
class InfiniteTalkResult:
    """Result from InfiniteTalk video generation"""
    video_url: str
    duration: float
    processing_time: float
    local_path: Optional[Path] = None


class RunPodInfiniteTalkClient:
    """Client for RunPod InfiniteTalk serverless endpoint"""
    
    def __init__(
        self,
        endpoint_id: Optional[str] = None,
        api_key: Optional[str] = None
    ):
        self.endpoint_id = endpoint_id or os.environ.get("RUNPOD_ENDPOINT_ID")
        self.api_key = api_key or os.environ.get("RUNPOD_API_KEY")
        
        if not self.endpoint_id:
            raise ValueError("RUNPOD_ENDPOINT_ID environment variable or endpoint_id required")
        if not self.api_key:
            raise ValueError("RUNPOD_API_KEY environment variable or api_key required")
        
        self.base_url = f"https://api.runpod.ai/v2/{self.endpoint_id}"
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
    
    def upload_to_presigned(self, file_path: Path, presigned_url: str) -> str:
        """Upload file to presigned S3 URL"""
        with open(file_path, 'rb') as f:
            response = httpx.put(presigned_url, content=f.read(), timeout=120)
            response.raise_for_status()
        return presigned_url.split('?')[0]  # Return clean URL
    
    def generate(
        self,
        image_url: str,
        audio_url: str,
        output_bucket: Optional[str] = None,
        output_key: Optional[str] = None,
        resolution: str = "480",
        low_vram: bool = True,
        sample_steps: int = 40,
        audio_cfg: float = 4.0,
        output_path: Optional[Path] = None
    ) -> InfiniteTalkResult:
        """
        Generate video from image + audio via RunPod.
        
        Args:
            image_url: URL to source portrait image
            audio_url: URL to audio file
            output_bucket: S3 bucket for output (optional)
            output_key: S3 key for output (optional)
            resolution: "480" or "720"
            low_vram: Use low VRAM mode
            sample_steps: Inference steps
            audio_cfg: Audio guidance scale
            output_path: Local path to save video
            
        Returns:
            InfiniteTalkResult with video URL and metadata
        """
        # Submit job
        payload = {
            "input": {
                "image_url": image_url,
                "audio_url": audio_url,
                "resolution": resolution,
                "low_vram": low_vram,
                "sample_steps": sample_steps,
                "audio_cfg": audio_cfg
            }
        }
        
        if output_bucket:
            payload["input"]["output_bucket"] = output_bucket
            if output_key:
                payload["input"]["output_key"] = output_key
        
        print(f"Submitting job to RunPod endpoint: {self.endpoint_id}")
        response = httpx.post(
            f"{self.base_url}/run",
            headers=self.headers,
            json=payload,
            timeout=30
        )
        response.raise_for_status()
        job_data = response.json()
        job_id = job_data.get("id")
        
        if not job_id:
            raise RuntimeError(f"No job ID in response: {job_data}")
        
        print(f"Job ID: {job_id}")
        print("Waiting for completion", end="", flush=True)
        
        # Poll for completion
        while True:
            time.sleep(5)
            print(".", end="", flush=True)
            
            status_response = httpx.get(
                f"{self.base_url}/status/{job_id}",
                headers=self.headers,
                timeout=30
            )
            status_response.raise_for_status()
            status = status_response.json()
            
            if status.get("status") == "COMPLETED":
                print(" Done!")
                break
            elif status.get("status") in ["FAILED", "CANCELLED"]:
                error = status.get("error", "Unknown error")
                raise RuntimeError(f"Job failed: {error}")
            elif status.get("status") == "IN_QUEUE":
                print("q", end="", flush=True)  # Queued
            # IN_PROGRESS continues polling
        
        # Get result
        output = status.get("output", {})
        
        if "error" in output:
            raise RuntimeError(f"Generation error: {output['error']}")
        
        video_url = output.get("video_url", "")
        duration = output.get("duration_seconds", 0)
        processing_time = output.get("processing_time_seconds", 0)
        
        print(f"Video URL: {video_url}")
        print(f"Duration: {duration:.1f}s | Processing: {processing_time:.1f}s")
        
        # Download if output path specified
        local_path = None
        if output_path and video_url:
            print(f"Downloading to: {output_path}")
            video_response = httpx.get(video_url, timeout=300)
            video_response.raise_for_status()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(video_response.content)
            local_path = output_path
        
        return InfiniteTalkResult(
            video_url=video_url,
            duration=duration,
            processing_time=processing_time,
            local_path=local_path
        )


def main():
    """Test RunPod InfiniteTalk client"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate video with RunPod InfiniteTalk")
    parser.add_argument("image_url", help="URL to portrait image")
    parser.add_argument("audio_url", help="URL to audio file")
    parser.add_argument("-o", "--output", type=Path, help="Output video path")
    parser.add_argument("--resolution", default="480", choices=["480", "720"])
    parser.add_argument("--steps", type=int, default=40)
    parser.add_argument("--bucket", help="S3 bucket for output")
    args = parser.parse_args()
    
    client = RunPodInfiniteTalkClient()
    result = client.generate(
        image_url=args.image_url,
        audio_url=args.audio_url,
        output_path=args.output,
        resolution=args.resolution,
        sample_steps=args.steps,
        output_bucket=args.bucket
    )
    
    print(f"\n✅ Generated: {result.video_url}")
    print(f"Duration: {result.duration:.1f}s")
    print(f"Processing: {result.processing_time:.1f}s")


if __name__ == "__main__":
    main()
