"""
ComfyUI API Client for RunPod Dedicated Pod

Interacts with ComfyUI running on a RunPod dedicated pod for InfiniteTalk video generation.
"""

import os
import json
import time
import uuid
import httpx
import websocket
from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class ComfyUIResult:
    """Result from ComfyUI video generation"""
    output_files: list
    processing_time: float
    local_path: Optional[Path] = None


class ComfyUIClient:
    """Client for ComfyUI API on RunPod dedicated pod"""
    
    def __init__(
        self,
        pod_url: Optional[str] = None,
        timeout: int = 600  # 10 minute default timeout
    ):
        """
        Initialize ComfyUI client.
        
        Args:
            pod_url: Base URL of ComfyUI (e.g., https://xxx-8188.proxy.runpod.net)
            timeout: Maximum time to wait for generation (seconds)
        """
        self.pod_url = (pod_url or os.environ.get("COMFYUI_POD_URL", "")).rstrip("/")
        if not self.pod_url:
            raise ValueError("COMFYUI_POD_URL environment variable or pod_url required")
        
        self.timeout = timeout
        self.client_id = str(uuid.uuid4())
        
        # Derive websocket URL
        self.ws_url = self.pod_url.replace("https://", "wss://").replace("http://", "ws://")
    
    def check_connection(self) -> bool:
        """Check if ComfyUI is reachable"""
        try:
            response = httpx.get(f"{self.pod_url}/system_stats", timeout=10)
            return response.status_code == 200
        except Exception:
            return False
    
    def get_system_stats(self) -> Dict[str, Any]:
        """Get system stats from ComfyUI"""
        response = httpx.get(f"{self.pod_url}/system_stats", timeout=10)
        response.raise_for_status()
        return response.json()
    
    def upload_file(self, file_path: Path, subfolder: str = "", file_type: str = "input") -> str:
        """
        Upload a file to ComfyUI.
        
        Args:
            file_path: Local path to file
            subfolder: Subfolder in ComfyUI input directory
            file_type: Type of file (input, temp, output)
            
        Returns:
            Filename as stored in ComfyUI
        """
        file_path = Path(file_path)
        
        with open(file_path, "rb") as f:
            files = {
                "image": (file_path.name, f, self._get_mime_type(file_path))
            }
            data = {
                "type": file_type,
                "overwrite": "true"
            }
            if subfolder:
                data["subfolder"] = subfolder
            
            response = httpx.post(
                f"{self.pod_url}/upload/image",
                files=files,
                data=data,
                timeout=120
            )
            response.raise_for_status()
            result = response.json()
            return result.get("name", file_path.name)
    
    def _get_mime_type(self, file_path: Path) -> str:
        """Get MIME type from file extension"""
        ext = file_path.suffix.lower()
        mime_types = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".gif": "image/gif",
            ".webp": "image/webp",
            ".mp3": "audio/mpeg",
            ".wav": "audio/wav",
            ".mp4": "video/mp4",
            ".webm": "video/webm"
        }
        return mime_types.get(ext, "application/octet-stream")
    
    def queue_prompt(self, workflow: Dict[str, Any]) -> str:
        """
        Queue a workflow for execution.
        
        Args:
            workflow: ComfyUI workflow JSON (prompt format)
            
        Returns:
            Prompt ID for tracking
        """
        payload = {
            "prompt": workflow,
            "client_id": self.client_id
        }
        
        response = httpx.post(
            f"{self.pod_url}/prompt",
            json=payload,
            timeout=30
        )
        response.raise_for_status()
        result = response.json()
        return result.get("prompt_id")
    
    def get_history(self, prompt_id: str) -> Dict[str, Any]:
        """Get execution history for a prompt"""
        response = httpx.get(
            f"{self.pod_url}/history/{prompt_id}",
            timeout=30
        )
        response.raise_for_status()
        return response.json()
    
    def wait_for_completion(self, prompt_id: str, poll_interval: float = 2.0) -> Dict[str, Any]:
        """
        Wait for a prompt to complete using polling.
        
        Args:
            prompt_id: ID of the queued prompt
            poll_interval: Seconds between polls
            
        Returns:
            Execution result with outputs
        """
        start_time = time.time()
        print(f"Waiting for prompt {prompt_id[:8]}...", end="", flush=True)
        
        while time.time() - start_time < self.timeout:
            time.sleep(poll_interval)
            
            history = self.get_history(prompt_id)
            
            if prompt_id in history:
                result = history[prompt_id]
                status = result.get("status", {})
                
                if status.get("completed"):
                    print(" Done!")
                    return result
                elif status.get("status_str") == "error":
                    error_msg = status.get("messages", [["", "Unknown error"]])
                    raise RuntimeError(f"Execution failed: {error_msg}")
            
            print(".", end="", flush=True)
        
        raise TimeoutError(f"Prompt {prompt_id} timed out after {self.timeout}s")
    
    def download_output(self, filename: str, subfolder: str = "", output_path: Path = None) -> Path:
        """
        Download an output file from ComfyUI.
        
        Args:
            filename: Name of the file
            subfolder: Subfolder in outputs
            output_path: Local path to save to
            
        Returns:
            Path to downloaded file
        """
        params = {"filename": filename, "type": "output"}
        if subfolder:
            params["subfolder"] = subfolder
        
        response = httpx.get(
            f"{self.pod_url}/view",
            params=params,
            timeout=300
        )
        response.raise_for_status()
        
        if output_path is None:
            output_path = Path(f"/tmp/{filename}")
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(response.content)
        return output_path
    
    def get_output_files(self, result: Dict[str, Any]) -> list:
        """Extract output file info from execution result"""
        outputs = result.get("outputs", {})
        files = []
        
        for node_id, node_output in outputs.items():
            # Check for video outputs
            if "gifs" in node_output:
                for gif in node_output["gifs"]:
                    files.append({
                        "type": "video",
                        "filename": gif.get("filename"),
                        "subfolder": gif.get("subfolder", ""),
                        "node_id": node_id
                    })
            # Check for image outputs
            if "images" in node_output:
                for img in node_output["images"]:
                    files.append({
                        "type": "image",
                        "filename": img.get("filename"),
                        "subfolder": img.get("subfolder", ""),
                        "node_id": node_id
                    })
        
        return files


class InfiniteTalkGenerator:
    """High-level InfiniteTalk video generator using ComfyUI"""
    
    # Workflow template - will be loaded from file
    WORKFLOW_TEMPLATE = None
    
    def __init__(self, pod_url: Optional[str] = None):
        self.client = ComfyUIClient(pod_url=pod_url)
        self._load_workflow_template()
    
    def _load_workflow_template(self):
        """Load the InfiniteTalk workflow template"""
        template_path = Path(__file__).parent / "infinitetalk_workflow.json"
        if template_path.exists():
            with open(template_path) as f:
                self.WORKFLOW_TEMPLATE = json.load(f)
        else:
            print(f"Warning: Workflow template not found at {template_path}")
            self.WORKFLOW_TEMPLATE = {}
    
    def generate(
        self,
        image_path: Path,
        audio_path: Path,
        output_path: Optional[Path] = None,
        num_frames: int = 81,
        fps: int = 24,
        audio_scale: float = 1.0,
        audio_cfg: float = 1.0
    ) -> ComfyUIResult:
        """
        Generate lip-synced video from image and audio.
        
        Args:
            image_path: Path to portrait image
            audio_path: Path to audio file
            output_path: Where to save the output video
            num_frames: Maximum frames to generate
            fps: Output framerate
            audio_scale: Audio influence scale
            audio_cfg: Audio CFG scale
            
        Returns:
            ComfyUIResult with output files
        """
        start_time = time.time()
        
        # Check connection
        if not self.client.check_connection():
            raise ConnectionError(f"Cannot connect to ComfyUI at {self.client.pod_url}")
        
        print(f"Connected to ComfyUI")
        
        # Upload files
        print(f"Uploading image: {image_path.name}")
        image_name = self.client.upload_file(image_path)
        
        print(f"Uploading audio: {audio_path.name}")
        audio_name = self.client.upload_file(audio_path)
        
        # Build workflow
        workflow = self._build_workflow(
            image_filename=image_name,
            audio_filename=audio_name,
            num_frames=num_frames,
            fps=fps,
            audio_scale=audio_scale,
            audio_cfg=audio_cfg
        )
        
        # Queue and wait
        print("Queuing workflow...")
        prompt_id = self.client.queue_prompt(workflow)
        
        result = self.client.wait_for_completion(prompt_id)
        
        # Get outputs
        output_files = self.client.get_output_files(result)
        processing_time = time.time() - start_time
        
        print(f"Processing time: {processing_time:.1f}s")
        print(f"Output files: {[f['filename'] for f in output_files]}")
        
        # Download video if output path specified
        local_path = None
        if output_path and output_files:
            video_file = next((f for f in output_files if f["type"] == "video"), None)
            if video_file:
                print(f"Downloading: {video_file['filename']}")
                local_path = self.client.download_output(
                    filename=video_file["filename"],
                    subfolder=video_file.get("subfolder", ""),
                    output_path=output_path
                )
                print(f"Saved to: {local_path}")
        
        return ComfyUIResult(
            output_files=output_files,
            processing_time=processing_time,
            local_path=local_path
        )
    
    def _build_workflow(
        self,
        image_filename: str,
        audio_filename: str,
        num_frames: int = 81,
        fps: int = 24,
        audio_scale: float = 1.0,
        audio_cfg: float = 1.0
    ) -> Dict[str, Any]:
        """Build workflow JSON with parameters"""
        
        if not self.WORKFLOW_TEMPLATE:
            raise RuntimeError("Workflow template not loaded")
        
        # Deep copy template
        workflow = json.loads(json.dumps(self.WORKFLOW_TEMPLATE))
        
        # Find and update relevant nodes
        # This will need to be customized based on the actual workflow structure
        for node_id, node in workflow.items():
            class_type = node.get("class_type", "")
            inputs = node.get("inputs", {})
            
            # Update Load Audio node
            if class_type == "LoadAudio" or "audio" in class_type.lower():
                if "audio" in inputs:
                    inputs["audio"] = audio_filename
            
            # Update Load Video/Image node
            if "LoadVideo" in class_type or "LoadImage" in class_type:
                if "video" in inputs:
                    inputs["video"] = image_filename
                if "image" in inputs:
                    inputs["image"] = image_filename
            
            # Update InfiniteTalk parameters
            if "InfiniteTalk" in class_type:
                if "num_frames" in inputs:
                    inputs["num_frames"] = num_frames
                if "audio_scale" in inputs:
                    inputs["audio_scale"] = audio_scale
                if "audio_cfg_scale" in inputs:
                    inputs["audio_cfg_scale"] = audio_cfg
        
        return workflow


def main():
    """Test ComfyUI InfiniteTalk generation"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate video with ComfyUI InfiniteTalk")
    parser.add_argument("image", type=Path, help="Path to portrait image")
    parser.add_argument("audio", type=Path, help="Path to audio file")
    parser.add_argument("-o", "--output", type=Path, help="Output video path")
    parser.add_argument("--frames", type=int, default=81, help="Max frames")
    parser.add_argument("--fps", type=int, default=24, help="Output FPS")
    parser.add_argument("--url", help="ComfyUI pod URL")
    args = parser.parse_args()
    
    generator = InfiniteTalkGenerator(pod_url=args.url)
    result = generator.generate(
        image_path=args.image,
        audio_path=args.audio,
        output_path=args.output,
        num_frames=args.frames,
        fps=args.fps
    )
    
    print(f"\n✅ Generated {len(result.output_files)} files")
    print(f"Processing time: {result.processing_time:.1f}s")
    if result.local_path:
        print(f"Saved to: {result.local_path}")


if __name__ == "__main__":
    main()
