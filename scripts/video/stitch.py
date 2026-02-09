"""
Video Stitching for Multi-Host Podcast

Combines multiple video segments into a single episode with transitions.
Uses ffmpeg for video concatenation and optional transition effects.
"""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional
from dataclasses import dataclass


@dataclass
class Segment:
    """A video segment with metadata"""
    path: Path
    host: str  # 'alex' or 'jessica'
    duration: float
    order: int


def get_video_duration(video_path: Path) -> float:
    """Get duration of video file using ffprobe"""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path)
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return float(result.stdout.strip())


def stitch_simple(
    segments: List[Path],
    output_path: Path,
    verbose: bool = False
) -> Path:
    """
    Simple concatenation of video segments (no transitions).
    All videos must have same resolution and codec.
    """
    if not segments:
        raise ValueError("No segments to stitch")
    
    # Create concat file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        for seg in segments:
            f.write(f"file '{seg.absolute()}'\n")
        concat_file = f.name
    
    try:
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", concat_file,
            "-c", "copy",
            str(output_path)
        ]
        
        if verbose:
            print(f"Running: {' '.join(cmd)}")
        
        result = subprocess.run(
            cmd,
            capture_output=not verbose,
            text=True
        )
        
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {result.stderr}")
        
        return output_path
        
    finally:
        os.unlink(concat_file)


def stitch_with_transitions(
    segments: List[Path],
    output_path: Path,
    transition_duration: float = 0.3,
    verbose: bool = False
) -> Path:
    """
    Stitch videos with crossfade transitions between segments.
    This re-encodes the video which takes longer but looks better.
    """
    if not segments:
        raise ValueError("No segments to stitch")
    
    if len(segments) == 1:
        # Just copy single segment
        subprocess.run(["cp", str(segments[0]), str(output_path)])
        return output_path
    
    # Build complex filter for xfade transitions
    filter_parts = []
    
    # Input labels
    for i in range(len(segments)):
        filter_parts.append(f"[{i}:v]")
    
    # Chain xfade filters
    # [0:v][1:v]xfade=transition=fade:duration=0.3[v01];
    # [v01][2:v]xfade=transition=fade:duration=0.3[v012]; etc.
    
    current_label = "0:v"
    durations = [get_video_duration(s) for s in segments]
    offset = 0
    
    filter_complex = []
    for i in range(1, len(segments)):
        offset += durations[i-1] - transition_duration
        next_label = f"v{i}" if i < len(segments) - 1 else "outv"
        filter_complex.append(
            f"[{current_label}][{i}:v]xfade=transition=fade:duration={transition_duration}:offset={offset:.3f}[{next_label}]"
        )
        current_label = next_label
    
    # Audio crossfade
    current_label = "0:a"
    offset = 0
    for i in range(1, len(segments)):
        offset += durations[i-1] - transition_duration
        next_label = f"a{i}" if i < len(segments) - 1 else "outa"
        filter_complex.append(
            f"[{current_label}][{i}:a]acrossfade=d={transition_duration}:c1=tri:c2=tri[{next_label}]"
        )
        current_label = next_label
    
    filter_str = ";".join(filter_complex)
    
    # Build ffmpeg command
    cmd = ["ffmpeg", "-y"]
    for seg in segments:
        cmd.extend(["-i", str(seg)])
    
    cmd.extend([
        "-filter_complex", filter_str,
        "-map", "[outv]",
        "-map", "[outa]",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-c:a", "aac",
        "-b:a", "192k",
        str(output_path)
    ])
    
    if verbose:
        print(f"Running: {' '.join(cmd[:10])}...")
    
    result = subprocess.run(
        cmd,
        capture_output=not verbose,
        text=True
    )
    
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr}")
    
    return output_path


def stitch_podcast_episode(
    episode_dir: Path,
    output_name: str = "final.mp4",
    use_transitions: bool = True,
    verbose: bool = False
) -> Path:
    """
    Stitch all video segments in an episode directory.
    
    Expects segments named like: 001_alex.mp4, 002_jessica.mp4, etc.
    """
    video_dir = episode_dir / "video"
    if not video_dir.exists():
        raise FileNotFoundError(f"Video directory not found: {video_dir}")
    
    # Find and sort segments
    segments = sorted(video_dir.glob("*.mp4"))
    if not segments:
        raise FileNotFoundError(f"No video segments found in {video_dir}")
    
    print(f"Found {len(segments)} segments to stitch")
    
    output_path = episode_dir / output_name
    
    if use_transitions:
        return stitch_with_transitions(segments, output_path, verbose=verbose)
    else:
        return stitch_simple(segments, output_path, verbose=verbose)


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Stitch video segments")
    parser.add_argument("episode_dir", type=Path, help="Episode directory")
    parser.add_argument("-o", "--output", default="final.mp4", help="Output filename")
    parser.add_argument("--no-transitions", action="store_true", help="Skip transitions")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    
    result = stitch_podcast_episode(
        args.episode_dir,
        output_name=args.output,
        use_transitions=not args.no_transitions,
        verbose=args.verbose
    )
    
    print(f"\n✅ Stitched episode: {result}")
    print(f"Duration: {get_video_duration(result):.1f}s")


if __name__ == "__main__":
    main()
