#!/usr/bin/env python3
"""
AI Video Podcast - Full Episode Generator

End-to-end pipeline:
1. Load research/news content
2. Generate script using LLM (based on show config)
3. Generate video using parallel pod rendering
4. (Optional) Upload to YouTube

Usage:
    # From research file
    python generate_episode.py --research news.md
    
    # From pre-written script
    python generate_episode.py --script episode_script.txt
    
    # Full auto with news aggregation
    python generate_episode.py --auto-news --upload
"""

import os
import sys
import yaml
import asyncio
import argparse
from pathlib import Path
from datetime import datetime

# Force unbuffered output
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Add scripts to path
sys.path.insert(0, str(Path(__file__).parent))

from generate_script import generate_script, generate_script_openai, load_config
from generate_podcast_parallel import generate_podcast_parallel, parse_script
from pod_orchestrator import PodOrchestrator, Pod, estimate_cost


def resolve_image_paths(config: dict, project_root: Path) -> dict:
    """Resolve relative image paths in config to absolute paths."""
    hosts = config.get("hosts", {})
    
    for host_id, host in hosts.items():
        images = host.get("images", {})
        for img_type, img_path in images.items():
            if not Path(img_path).is_absolute():
                images[img_type] = str(project_root / img_path)
    
    return config


def get_existing_pods() -> list[Pod]:
    """Get list of running pods ready for use."""
    orch = PodOrchestrator()
    pod_list = orch.list_my_pods()
    
    existing = []
    for p in pod_list:
        if p['desiredStatus'] == 'RUNNING':
            pod = Pod(id=p['id'], name=p['name'], status='RUNNING')
            url = orch.get_comfyui_url(p['id'])
            if url:
                # Verify connectivity
                import requests
                try:
                    r = requests.get(
                        f"{url}/system_stats",
                        headers={'User-Agent': 'GVT-Podcast/1.0'},
                        timeout=10
                    )
                    if r.status_code == 200:
                        pod.comfyui_url = url
                        pod.status = 'READY'
                        existing.append(pod)
                except:
                    pass
    
    return existing


async def generate_episode(
    research_path: str = None,
    script_path: str = None,
    script_text: str = None,
    config_path: str = "config/show.yaml",
    output_name: str = None,
    target_duration: int = 5,
    num_pods: int = 2,
    use_existing_pods: bool = True,
    keep_pods: bool = True,
    dry_run: bool = False,
    upload: bool = False,
    pod_id: str = None,
) -> dict:
    """
    Generate a complete podcast episode.
    
    Args:
        research_path: Path to research/news markdown file
        script_path: Path to pre-written script (skip generation)
        script_text: Script text directly (skip file loading)
        config_path: Path to show config YAML
        output_name: Episode name (default: date-based)
        target_duration: Target duration in minutes
        num_pods: Number of pods for parallel rendering
        use_existing_pods: Use already-running pods
        keep_pods: Keep pods running after completion
        dry_run: Just generate script, don't render video
        upload: Upload to YouTube after rendering
    
    Returns:
        dict with paths to generated files
    """
    project_root = Path(__file__).parent.parent
    
    # Generate output name if not provided
    if not output_name:
        output_name = datetime.now().strftime("%Y-%m-%d")
    
    output_dir = project_root / "episodes" / output_name
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"\n🎬 Generating episode: {output_name}")
    print(f"   Output: {output_dir}")
    
    # Load config
    config_full_path = project_root / config_path
    print(f"\n📋 Loading config: {config_full_path}")
    config = load_config(config_full_path)
    config = resolve_image_paths(config, project_root)
    
    # Get hosts directory from config
    hosts_dir = project_root / "hosts" / "reference"
    
    # === STEP 1: Get or generate script ===
    if script_text:
        script = script_text
        print(f"\n📝 Using provided script text")
    elif script_path:
        print(f"\n📝 Loading script: {script_path}")
        with open(script_path) as f:
            script = f.read()
    elif research_path:
        print(f"\n📰 Loading research: {research_path}")
        with open(research_path) as f:
            research = f.read()
        
        print(f"\n📝 Generating script ({target_duration} min target)...")
        try:
            script = generate_script(
                research=research,
                config=config,
                target_duration=target_duration
            )
        except Exception as e:
            print(f"   ⚠️  Anthropic failed ({e}), falling back to OpenAI...")
            script = generate_script_openai(
                research=research,
                config=config,
                target_duration=target_duration
            )
        
        # Save generated script
        script_file = output_dir / "script.txt"
        with open(script_file, 'w') as f:
            f.write(script)
        print(f"   ✓ Script saved: {script_file}")
    else:
        raise ValueError("Must provide --research, --script, or script_text")
    
    # Parse script to count segments
    segments = parse_script(script)
    total_jobs = sum(2 if s.layout == 'split_screen' else 1 for s in segments)
    
    print(f"\n📊 Script analysis:")
    print(f"   Segments: {len(segments)}")
    print(f"   Render jobs: {total_jobs} (split-screen = 2 jobs)")
    
    # Estimate
    est = estimate_cost(total_jobs, num_pods, "A40")
    print(f"   Estimated time: ~{est['estimated_minutes']} min with {num_pods} pods")
    print(f"   Estimated cost: ~${est['estimated_cost_usd']}")
    
    if dry_run:
        print("\n🏃 Dry run - skipping video generation")
        return {
            "script": script,
            "script_file": str(output_dir / "script.txt"),
            "segments": len(segments),
            "jobs": total_jobs,
        }
    
    # === STEP 2: Get pods ===
    orch = PodOrchestrator()
    managed_pod_id = pod_id  # Track for cleanup in finally block

    try:
        existing_pods = []
        if pod_id:
            print(f"\n🚀 Starting managed pod {pod_id}...")
            comfyui_url = orch.start_and_wait(pod_id)
            if not comfyui_url:
                raise Exception(f"Failed to start pod {pod_id}")
            pod = Pod(id=pod_id, name=pod_id, status="READY")
            pod.comfyui_url = comfyui_url
            existing_pods = [pod]
        elif use_existing_pods:
            print(f"\n🔍 Looking for existing pods...")
            existing_pods = get_existing_pods()
            print(f"   Found {len(existing_pods)} running pods")

        # === STEP 3: Generate video ===
        print(f"\n🎥 Starting video generation...")

        final_video = await generate_podcast_parallel(
            script_text=script,
            output_dir=str(output_dir),
            hosts_dir=str(hosts_dir),
            num_pods=num_pods,
            gpu_type="A40",
            existing_pods=existing_pods if existing_pods else None,
            keep_pods=keep_pods
        )

        print(f"\n✅ Episode complete!")
        print(f"   Video: {final_video}")

        result = {
            "script": script,
            "script_file": str(output_dir / "script.txt"),
            "video_file": final_video,
            "segments": len(segments),
            "jobs": total_jobs,
        }
    finally:
        if managed_pod_id:
            print(f"\n🛑 Stopping managed pod {managed_pod_id}...")
            try:
                orch.stop_pod(managed_pod_id)
                print(f"   ✓ Pod {managed_pod_id} stopped")
            except Exception as e:
                print(f"   ✗ Failed to stop pod: {e}")
    
    # === STEP 4: Upload to YouTube (optional) ===
    if upload:
        print(f"\n📤 Uploading to YouTube...")
        try:
            from youtube_upload import get_authenticated_service, upload_video
            
            youtube = get_authenticated_service()
            
            # Build title and description from date and config
            date_str = datetime.now().strftime("%B %d, %Y")
            show_name = config.get("show", {}).get("name", "GVT AI Podcast")
            title = f"{show_name} - {date_str}"
            
            # Build description from script (first few lines)
            script_lines = script.strip().split("\n")
            description_parts = [
                f"🤖 {show_name} — Daily AI News",
                f"📅 {date_str}",
                "",
                "Today's top AI stories, brought to you by Nick and Jessica.",
                "",
                "🔔 Subscribe for daily AI updates!",
                "",
                "#AI #ArtificialIntelligence #TechNews #AIPodcast",
            ]
            description = "\n".join(description_parts)
            
            tags = ["AI", "artificial intelligence", "tech news", "AI podcast", 
                    "machine learning", "daily news", "GVT"]
            
            video_id, video_url = upload_video(
                youtube,
                final_video,
                title=title,
                description=description,
                tags=tags,
                privacy="public",
            )
            
            result["youtube_id"] = video_id
            result["youtube_url"] = video_url
            print(f"   ✅ Uploaded: {video_url}")
        except Exception as e:
            print(f"   ❌ YouTube upload failed: {e}")
            result["youtube_error"] = str(e)
    
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Generate AI Video Podcast Episode",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # From research file
    python generate_episode.py --research news/2024-02-09.md
    
    # From pre-written script  
    python generate_episode.py --script scripts/episode1.txt
    
    # Dry run (script only, no video)
    python generate_episode.py --research news.md --dry-run
    
    # Full parallel rendering
    python generate_episode.py --research news.md --pods 4
        """
    )
    
    # Input options (mutually exclusive)
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--research", "-r", help="Research/news markdown file")
    input_group.add_argument("--script", "-s", help="Pre-written script file")
    
    # Config
    parser.add_argument("--config", "-c", default="config/show.yaml", help="Show config YAML")
    parser.add_argument("--output", "-o", help="Episode name/folder (default: date)")
    parser.add_argument("--duration", "-d", type=int, default=5, help="Target duration (minutes)")
    
    # Rendering options
    parser.add_argument("--pods", "-n", type=int, default=2, help="Number of pods for parallel rendering")
    parser.add_argument("--no-existing", action="store_true", help="Don't use existing running pods")
    parser.add_argument("--shutdown", action="store_true", help="Shutdown pods after completion")
    parser.add_argument("--dry-run", action="store_true", help="Generate script only, skip video")
    parser.add_argument("--pod-id", default=None, help="Managed pod ID (auto start/stop). Default: sh7mks7lgtbj9n")
    
    # Output options
    parser.add_argument("--upload", action="store_true", help="Upload to YouTube after rendering")
    
    args = parser.parse_args()
    
    # Run
    result = asyncio.run(generate_episode(
        research_path=args.research,
        script_path=args.script,
        config_path=args.config,
        output_name=args.output,
        target_duration=args.duration,
        num_pods=args.pods,
        use_existing_pods=not args.no_existing,
        keep_pods=not args.shutdown,
        dry_run=args.dry_run,
        upload=args.upload,
        pod_id=args.pod_id,
    ))
    
    print(f"\n📦 Result:")
    for key, value in result.items():
        if key != "script":  # Don't print full script
            print(f"   {key}: {value}")


if __name__ == "__main__":
    main()
