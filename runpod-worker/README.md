# InfiniteTalk RunPod Worker

Serverless RunPod worker for generating unlimited-length lip-synced videos using MeiGen-AI's InfiniteTalk model.

## Features

- **Unlimited video length** - Perfect for podcasts and long-form content
- **Image-to-video** - Single portrait image + audio = talking video
- **Low VRAM mode** - Can run on consumer GPUs
- **S3 output** - Direct upload to S3/R2 bucket

## Recommended GPUs

| GPU | VRAM | Mode | Est. Speed | Cost/hr |
|-----|------|------|------------|---------|
| A100 80GB | 80GB | Normal | 1x | $1.39 |
| L40S | 48GB | Normal | 0.8x | $0.79 |
| RTX 4090 | 24GB | Low VRAM | 0.5x | $0.44 |
| RTX 3090 | 24GB | Low VRAM + Quant | 0.3x | $0.31 |

## Build & Deploy

### 1. Build Docker Image

```bash
# From runpod-worker directory
docker build -t your-dockerhub/infinitetalk-worker:latest .

# Push to Docker Hub
docker push your-dockerhub/infinitetalk-worker:latest
```

### 2. Create RunPod Endpoint

1. Go to [RunPod Serverless](https://www.runpod.io/console/serverless)
2. Click "New Endpoint"
3. Select your GPU tier (A100 recommended for best speed)
4. Enter container image: `your-dockerhub/infinitetalk-worker:latest`
5. Set environment variables:
   - `AWS_ACCESS_KEY_ID` (for S3 upload)
   - `AWS_SECRET_ACCESS_KEY`
6. Deploy!

### 3. Call the API

```bash
curl -X POST "https://api.runpod.ai/v2/{endpoint_id}/run" \
  -H "Authorization: Bearer ${RUNPOD_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{
    "input": {
      "image_url": "https://your-bucket.s3.amazonaws.com/host.jpg",
      "audio_url": "https://your-bucket.s3.amazonaws.com/audio.mp3",
      "resolution": "480",
      "low_vram": true,
      "output_bucket": "your-bucket",
      "output_key": "videos/episode-001.mp4"
    }
  }'
```

## Input Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `image_url` | string | required | URL to source portrait image |
| `audio_url` | string | required | URL to audio file |
| `resolution` | string | "480" | Output resolution: "480" or "720" |
| `low_vram` | bool | true | Enable low VRAM mode |
| `sample_steps` | int | 40 | Inference steps (more = better, slower) |
| `audio_cfg` | float | 4.0 | Audio guidance scale (3-5 optimal) |
| `text_cfg` | float | 5.0 | Text guidance scale |
| `use_quantization` | bool | false | Use FP8 quantization |
| `output_bucket` | string | null | S3 bucket for output |
| `output_key` | string | auto | S3 key for output |

## Output

```json
{
  "video_url": "https://bucket.s3.amazonaws.com/videos/episode.mp4",
  "duration_seconds": 120.5,
  "processing_time_seconds": 45.3
}
```

## Cost Estimate

For a 20-minute podcast episode:
- **fal.ai OmniHuman**: ~$168
- **RunPod A100 (2hr)**: ~$2.80
- **RunPod L40S (3hr)**: ~$2.40

**~60-70x cheaper than commercial APIs!**

## Tips

1. **First run is slow** - Models download on first request (~30GB)
2. **Use network volumes** - Mount models to avoid re-downloading
3. **Batch segments** - Generate 30s clips and stitch for long videos
4. **Low VRAM mode** - Trade speed for VRAM, works on 24GB cards

## License

InfiniteTalk: Apache 2.0
This worker: MIT
