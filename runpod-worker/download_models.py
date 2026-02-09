#!/usr/bin/env python3
"""
Download InfiniteTalk models for baking into Docker image.
Run this during Docker build to avoid cold-start model downloads.
"""

from huggingface_hub import snapshot_download, hf_hub_download
from pathlib import Path

WEIGHTS_DIR = Path('/app/InfiniteTalk/weights')
WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)

print("Downloading Wan2.1-I2V-14B-480P base model...")
snapshot_download(
    'Wan-AI/Wan2.1-I2V-14B-480P',
    local_dir=str(WEIGHTS_DIR / 'Wan2.1-I2V-14B-480P'),
    local_dir_use_symlinks=False
)

print("Downloading chinese-wav2vec2-base audio encoder...")
snapshot_download(
    'TencentGameMate/chinese-wav2vec2-base',
    local_dir=str(WEIGHTS_DIR / 'chinese-wav2vec2-base'),
    local_dir_use_symlinks=False
)
hf_hub_download(
    'TencentGameMate/chinese-wav2vec2-base',
    'model.safetensors',
    revision='refs/pr/1',
    local_dir=str(WEIGHTS_DIR / 'chinese-wav2vec2-base')
)

print("Downloading InfiniteTalk weights...")
snapshot_download(
    'MeiGen-AI/InfiniteTalk',
    local_dir=str(WEIGHTS_DIR / 'InfiniteTalk'),
    local_dir_use_symlinks=False
)

print("✅ All models downloaded!")
