#!/bin/bash
# InfiniteTalk Pod Setup Script
# Run this on a fresh RunPod pod with ComfyUI template to recreate our environment
# Template: im6qi46cgv (Alchemist-ComfyUI-Oneclick-Infinitetalk)

set -e

COMFYUI_DIR="/workspace/ComfyUI"
cd "$COMFYUI_DIR"

echo "=== Installing Custom Nodes ==="
cd custom_nodes

# Core InfiniteTalk nodes
git clone https://github.com/kijai/ComfyUI-KJNodes.git
git clone https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git
git clone https://github.com/Kosinkadink/ComfyUI-Advanced-ControlNet.git
git clone https://github.com/ltdrdata/ComfyUI-Manager.git
git clone https://github.com/cubiq/ComfyUI_IPAdapter_plus.git
git clone https://github.com/Fannovel16/comfyui_controlnet_aux.git
git clone https://github.com/WASasquatch/was-node-suite-comfyui.git
git clone https://github.com/pythongosssss/ComfyUI-Custom-Scripts.git
git clone https://github.com/rgthree/rgthree-comfy.git
git clone https://github.com/jags111/efficiency-nodes-comfyui.git

# NOTE: The exact list of 26 custom nodes needs to be captured from the running pod
# The above are the most commonly needed ones. Check custom_nodes.txt for the full list.

echo "=== Installing Python Dependencies ==="
cd "$COMFYUI_DIR"
pip install -r requirements.txt

echo "=== Downloading Models ==="
cd models

# T5 Model (CRITICAL: must be bf16, NOT fp8)
echo "Downloading T5 umt5-xxl-enc-bf16..."
# wget -O text_encoders/umt5-xxl-enc-bf16.safetensors <URL>
# NOTE: Exact download URLs need to be captured. HuggingFace or direct links.

echo "=== Model List ==="
echo "The following 10 models need to be present:"
echo "See models.txt for the full list with paths."
echo ""
echo "CRITICAL: umt5-xxl-enc-bf16.safetensors (NOT fp8 version)"

echo "=== Configuration ==="
echo "Attention mode: sdpa (NOT sageattn)"
echo "Input resolution: 480x480"

echo "=== Done ==="
echo "Start ComfyUI and verify all nodes load without errors."
