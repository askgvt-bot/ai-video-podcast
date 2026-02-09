"""
OmniHuman Video Generation via fal.ai

Generates lip-synced video from a single image + audio using ByteDance's OmniHuman model.
Max audio duration: 30 seconds per request.
Cost: $0.14 per second of output.
"""

import os
import time
import httpx
from pathlib import Path
from typing import Optional
from dataclasses import dataclass


@dataclass
class OmniHumanResult:
    """Result from OmniHuman video generation"""
    video_url: str
    duration: float
    cost: float  # Estimated cost at $0.14/sec
    local_path: Optional[Path] = None


class OmniHumanClient:
    """Client for fal.ai OmniHuman API"""
    
    BASE_URL = "https://queue.fal.run/fal-ai/bytedance/omnihuman"
    COST_PER_SECOND = 0.14
    MAX_AUDIO_DURATION = 30  # seconds
    
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("FAL_KEY")
        if not self.api_key:
            raise ValueError("FAL_KEY environment variable or api_key required")
        
        self.headers = {
            "Authorization": f"Key {self.api_key}",
            "Content-Type": "application/json"
        }
    
    def upload_file(self, file_path: Path) -> str:
        """Upload a local file to fal.ai storage and return URL"""
        upload_url = "https://fal.run/fal-ai/upload"
        
        with open(file_path, "rb") as f:
            files = {"file": (file_path.name, f)}
            response = httpx.post(
                upload_url,
                headers={"Authorization": f"Key {self.api_key}"},
                files=files,
                timeout=60
            )
            response.raise_for_status()
            return response.json()["url"]
    
    def generate(
        self,
        image_path: Path,
        audio_path: Path,
        output_path: Optional[Path] = None,
        use_v1_5: bool = True
    ) -> OmniHumanResult:
        """
        Generate video from image + audio.
        
        Args:
            image_path: Path to host portrait image
            audio_path: Path to audio file (max 30 seconds)
            output_path: Optional path to save video locally
            use_v1_5: Use OmniHuman v1.5 (improved quality, same price)
            
        Returns:
            OmniHumanResult with video URL and metadata
        """
        # Upload files to fal.ai storage
        print(f"Uploading image: {image_path.name}")
        image_url = self.upload_file(image_path)
        
        print(f"Uploading audio: {audio_path.name}")
        audio_url = self.upload_file(audio_path)
        
        # Submit request
        endpoint = f"{self.BASE_URL}/v1.5" if use_v1_5 else self.BASE_URL
        
        print("Submitting to OmniHuman...")
        response = httpx.post(
            endpoint,
            headers=self.headers,
            json={
                "image_url": image_url,
                "audio_url": audio_url
            },
            timeout=30
        )
        response.raise_for_status()
        request_data = response.json()
        request_id = request_data.get("request_id")
        
        if not request_id:
            raise RuntimeError(f"No request_id in response: {request_data}")
        
        # Poll for completion
        status_url = f"{endpoint}/requests/{request_id}/status"
        result_url = f"{endpoint}/requests/{request_id}"
        
        print(f"Request ID: {request_id}")
        print("Waiting for video generation", end="", flush=True)
        
        while True:
            time.sleep(2)
            print(".", end="", flush=True)
            
            status_response = httpx.get(
                status_url,
                headers=self.headers,
                timeout=30
            )
            status_response.raise_for_status()
            status = status_response.json()
            
            if status.get("status") == "COMPLETED":
                print(" Done!")
                break
            elif status.get("status") == "FAILED":
                raise RuntimeError(f"Generation failed: {status}")
        
        # Get result
        result_response = httpx.get(
            result_url,
            headers=self.headers,
            timeout=30
        )
        result_response.raise_for_status()
        result = result_response.json()
        
        video_url = result["video"]["url"]
        duration = result.get("duration", 0)
        cost = duration * self.COST_PER_SECOND
        
        print(f"Video URL: {video_url}")
        print(f"Duration: {duration:.1f}s | Est. cost: ${cost:.2f}")
        
        # Download if output path specified
        local_path = None
        if output_path:
            print(f"Downloading to: {output_path}")
            video_response = httpx.get(video_url, timeout=120)
            video_response.raise_for_status()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(video_response.content)
            local_path = output_path
        
        return OmniHumanResult(
            video_url=video_url,
            duration=duration,
            cost=cost,
            local_path=local_path
        )


def main():
    """Test OmniHuman with sample files"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate video with OmniHuman")
    parser.add_argument("image", type=Path, help="Path to portrait image")
    parser.add_argument("audio", type=Path, help="Path to audio file")
    parser.add_argument("-o", "--output", type=Path, help="Output video path")
    parser.add_argument("--v1", action="store_true", help="Use v1 instead of v1.5")
    args = parser.parse_args()
    
    client = OmniHumanClient()
    result = client.generate(
        image_path=args.image,
        audio_path=args.audio,
        output_path=args.output,
        use_v1_5=not args.v1
    )
    
    print(f"\n✅ Generated: {result.video_url}")
    print(f"Duration: {result.duration:.1f}s")
    print(f"Cost: ${result.cost:.2f}")


if __name__ == "__main__":
    main()
