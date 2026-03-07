# AI Video Podcast

Automated video podcast generation with AI hosts using ByteDance OmniHuman for lip-sync video generation.

## Features

- **Multi-host conversations** - Alex & Jessica AI hosts discuss AI news
- **Voicebox TTS** - Local voice synthesis (Qwen3-TTS via MLX) for each host  
- **OmniHuman video generation** - Lip-synced video from still images via fal.ai
- **Automatic stitching** - Combines segments into full episode
- **RSS feed** - Podcast distribution ready

## Architecture

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  News Fetch  │────▶│ Script Gen   │────▶│  TTS Audio   │
│  (Brave API) │     │ (Claude)     │     │ (Voicebox) │
└──────────────┘     └──────────────┘     └──────────────┘
                                                   │
                                                   ▼
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  Final MP4   │◀────│ Video Stitch │◀────│ InfiniteTalk │
│  (ffmpeg)    │     │ (ffmpeg)     │     │  (RunPod)    │
└──────────────┘     └──────────────┘     └──────────────┘
```

## Video Generation Options

### 1. RunPod InfiniteTalk (Recommended)
- **Unlimited video length** - Perfect for long-form podcasts
- **Self-hosted** - Use your own RunPod account
- **~30x cheaper** than commercial APIs
- See `runpod-worker/README.md` for setup

### 2. fal.ai OmniHuman (Fallback)
- **Commercial API** - No setup required
- **30-second max** per request
- **Expensive** - $0.14/second

## Cost Estimate

### Option 1: RunPod Self-Hosted (Recommended) ✅

| Component | Cost | Per 20-min Episode |
|-----------|------|-------------------|
| RunPod A100 | $1.39/hr | ~$3 (2hr processing) |
| RunPod L40S | $0.79/hr | ~$2.40 (3hr processing) |
| Voicebox Pro | $0.30/1k chars | ~$3 |
| Brave API | Included | $0 |
| **Total** | | **~$5-6/episode** |

### Option 2: fal.ai OmniHuman (Expensive)

| Component | Cost | Per 20-min Episode |
|-----------|------|-------------------|
| OmniHuman | $0.14/sec | ~$168 |
| Voicebox Pro | $0.30/1k chars | ~$3 |
| **Total** | | **~$171/episode** |

> **RunPod is ~30x cheaper!** Use InfiniteTalk on RunPod for production.

## Setup

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables
export FAL_KEY="your_fal_api_key"
export ELEVEN_API_KEY="your_voicebox_key"
export BRAVE_API_KEY="your_brave_key"
```

## Usage

```bash
# Generate full episode
python scripts/generate_episode.py

# Generate video from existing audio
python scripts/video/render_video.py episodes/2026-02-08/

# Test single segment
python scripts/video/test_omnihuman.py hosts/alex.png audio/test.mp3
```

## Host Images

Place host portrait images in `hosts/`:
- `alex.png` - Male host (front-facing, neutral expression)
- `jessica.png` - Female host (front-facing, neutral expression)

Reference images from famous podcasters in `hosts/reference/` for style guidance.

## Project Structure

```
ai-video-podcast/
├── hosts/
│   ├── alex.png              # Male host image
│   ├── jessica.png           # Female host image
│   └── reference/            # Reference podcaster images
├── scripts/
│   ├── generate_episode.py   # Full pipeline
│   ├── video/
│   │   ├── render_video.py   # OmniHuman wrapper
│   │   └── stitch.py         # ffmpeg stitcher
│   └── render_multihost.py   # Audio-only (from ai-news-digest)
├── episodes/
│   └── YYYY-MM-DD/
│       ├── script.json       # Conversation script
│       ├── audio/            # TTS segments
│       ├── video/            # OmniHuman segments  
│       └── final.mp4         # Stitched episode
├── feed/
│   └── feed.xml              # RSS feed
└── outputs/                  # Final published episodes
```

## API References

- [fal.ai OmniHuman](https://fal.ai/models/fal-ai/bytedance/omnihuman) - Video generation
- [Voicebox](https://voicebox.io/docs) - Text-to-speech
- [Brave Search](https://brave.com/search/api/) - News aggregation

## License

Private - GVTLabs
