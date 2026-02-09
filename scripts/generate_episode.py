#!/usr/bin/env python3
"""
Full Video Podcast Episode Generation Pipeline

1. Fetch AI news (Brave API)
2. Generate conversation script (Claude API)
3. Render TTS audio segments (ElevenLabs)
4. Generate video segments (OmniHuman via fal.ai)
5. Stitch into final episode (ffmpeg)
"""

import os
import json
import httpx
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass
from typing import List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

# Local imports
from video.omnihuman import OmniHumanClient
from video.stitch import stitch_podcast_episode, get_video_duration


@dataclass 
class DialogueLine:
    """A single line of dialogue"""
    host: str  # 'alex' or 'jessica'
    text: str
    audio_path: Optional[Path] = None
    video_path: Optional[Path] = None


@dataclass
class EpisodeConfig:
    """Configuration for episode generation"""
    hosts_dir: Path
    output_dir: Path
    date: str
    alex_voice_id: str = "TX3LPaxmHKxFdv7VOQHJ"  # Liam
    jessica_voice_id: str = "cgSgspJ2msm6clMCkdW9"  # Jessica
    max_segment_duration: float = 30.0  # OmniHuman limit


class EpisodeGenerator:
    """Generates full video podcast episodes"""
    
    def __init__(self, config: EpisodeConfig):
        self.config = config
        self.eleven_api_key = os.environ.get("ELEVEN_API_KEY")
        self.omnihuman = OmniHumanClient()
        
        # Ensure directories exist
        self.episode_dir = config.output_dir / config.date
        self.audio_dir = self.episode_dir / "audio"
        self.video_dir = self.episode_dir / "video"
        
        for d in [self.audio_dir, self.video_dir]:
            d.mkdir(parents=True, exist_ok=True)
    
    def render_tts(self, line: DialogueLine, index: int) -> Path:
        """Render a dialogue line to audio using ElevenLabs"""
        voice_id = (
            self.config.alex_voice_id if line.host == "alex" 
            else self.config.jessica_voice_id
        )
        
        output_path = self.audio_dir / f"{index:03d}_{line.host}.mp3"
        
        if output_path.exists():
            print(f"  Audio exists: {output_path.name}")
            return output_path
        
        print(f"  Rendering TTS: {line.host} - {line.text[:50]}...")
        
        response = httpx.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
            headers={
                "xi-api-key": self.eleven_api_key,
                "Content-Type": "application/json"
            },
            json={
                "text": line.text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {
                    "stability": 0.5,
                    "similarity_boost": 0.75
                }
            },
            timeout=60
        )
        response.raise_for_status()
        
        output_path.write_bytes(response.content)
        line.audio_path = output_path
        return output_path
    
    def render_video(self, line: DialogueLine, index: int) -> Path:
        """Render a dialogue line to video using OmniHuman"""
        host_image = self.config.hosts_dir / f"{line.host}.png"
        if not host_image.exists():
            host_image = self.config.hosts_dir / f"{line.host}.jpg"
        
        if not host_image.exists():
            raise FileNotFoundError(f"Host image not found: {line.host}")
        
        if not line.audio_path:
            raise ValueError(f"Audio not rendered for line {index}")
        
        output_path = self.video_dir / f"{index:03d}_{line.host}.mp4"
        
        if output_path.exists():
            print(f"  Video exists: {output_path.name}")
            return output_path
        
        print(f"  Generating video: {output_path.name}")
        
        result = self.omnihuman.generate(
            image_path=host_image,
            audio_path=line.audio_path,
            output_path=output_path
        )
        
        line.video_path = output_path
        return output_path
    
    def generate(self, script: List[DialogueLine]) -> Path:
        """
        Generate full episode from script.
        
        Returns path to final video file.
        """
        print(f"\n{'='*60}")
        print(f"Generating Episode: {self.config.date}")
        print(f"{'='*60}")
        print(f"Lines: {len(script)}")
        print(f"Output: {self.episode_dir}")
        
        # Save script
        script_path = self.episode_dir / "script.json"
        with open(script_path, 'w') as f:
            json.dump([{"host": l.host, "text": l.text} for l in script], f, indent=2)
        
        # Phase 1: Render all audio
        print(f"\n📢 Phase 1: TTS Audio Generation")
        print("-" * 40)
        for i, line in enumerate(script):
            self.render_tts(line, i)
        
        # Phase 2: Generate all videos
        print(f"\n🎬 Phase 2: Video Generation (OmniHuman)")
        print("-" * 40)
        total_cost = 0.0
        
        for i, line in enumerate(script):
            self.render_video(line, i)
            # Estimate cost from audio duration (approximation)
            duration = get_video_duration(line.video_path) if line.video_path else 0
            total_cost += duration * 0.14
        
        print(f"\nEstimated video generation cost: ${total_cost:.2f}")
        
        # Phase 3: Stitch final video
        print(f"\n🎞️ Phase 3: Video Stitching")
        print("-" * 40)
        
        final_path = stitch_podcast_episode(
            self.episode_dir,
            use_transitions=True,
            verbose=True
        )
        
        final_duration = get_video_duration(final_path)
        
        print(f"\n{'='*60}")
        print(f"✅ Episode Complete!")
        print(f"{'='*60}")
        print(f"Duration: {final_duration/60:.1f} minutes")
        print(f"Output: {final_path}")
        print(f"Est. Cost: ${total_cost:.2f}")
        
        return final_path


def load_script_from_file(script_path: Path) -> List[DialogueLine]:
    """Load script from JSON or text file"""
    if script_path.suffix == '.json':
        with open(script_path) as f:
            data = json.load(f)
        return [DialogueLine(host=d['host'], text=d['text']) for d in data]
    else:
        # Parse text format: "ALEX: text" or "JESSICA: text"
        lines = []
        with open(script_path) as f:
            for line in f:
                line = line.strip()
                if line.startswith("ALEX:"):
                    lines.append(DialogueLine(host="alex", text=line[5:].strip()))
                elif line.startswith("JESSICA:"):
                    lines.append(DialogueLine(host="jessica", text=line[8:].strip()))
        return lines


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate video podcast episode")
    parser.add_argument("script", type=Path, help="Path to script file (JSON or text)")
    parser.add_argument("--hosts-dir", type=Path, default=Path("hosts"), 
                       help="Directory containing host images")
    parser.add_argument("--output-dir", type=Path, default=Path("episodes"),
                       help="Output directory for episodes")
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"),
                       help="Episode date (default: today)")
    args = parser.parse_args()
    
    # Load script
    script = load_script_from_file(args.script)
    print(f"Loaded {len(script)} dialogue lines")
    
    # Generate episode
    config = EpisodeConfig(
        hosts_dir=args.hosts_dir.absolute(),
        output_dir=args.output_dir.absolute(),
        date=args.date
    )
    
    generator = EpisodeGenerator(config)
    final_path = generator.generate(script)
    
    print(f"\n🎉 Done! Video saved to: {final_path}")


if __name__ == "__main__":
    main()
