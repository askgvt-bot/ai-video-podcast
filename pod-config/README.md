# InfiniteTalk Pod Configuration Backup

## Original Pod
- **Pod ID:** okzrfdtlyvcf57
- **Pod Name:** accessible_purple_fish
- **GPU:** NVIDIA A40 (48GB VRAM)
- **Cost:** $0.42/hr
- **Template ID:** im6qi46cgv
- **ComfyUI Version:** v0.12.3

## Critical Settings
- **T5 Model:** umt5-xxl-enc-bf16.safetensors (NOT fp8 - incompatible)
- **Attention:** sdpa (NOT sageattn - Triton compilation fails)
- **Input Resolution:** 480x480 (model is trained on 480p)

## Files
- `custom_nodes.txt` — List of installed custom nodes (to be captured when pod runs)
- `models.txt` — List of downloaded models (to be captured when pod runs)
- `setup.sh` — Script to recreate the environment from scratch
- `requirements.txt` — Python dependencies
- `workflow.json` — Symlink to ../scripts/video/infinitetalk_api_workflow.json

## To Capture (when pod is running)
Run this on the pod to dump installed nodes and models:
```bash
# Custom nodes
ls -la /workspace/ComfyUI/custom_nodes/ > /tmp/custom_nodes.txt

# Models
find /workspace/ComfyUI/models/ -type f -name "*.safetensors" -o -name "*.ckpt" -o -name "*.pt" > /tmp/models.txt

# ComfyUI version
cd /workspace/ComfyUI && git log --oneline -1 > /tmp/comfyui_version.txt
```

## Rebuild from Scratch
See `setup.sh` for full recreation steps.
