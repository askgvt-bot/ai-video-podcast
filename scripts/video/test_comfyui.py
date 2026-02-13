#!/usr/bin/env python3
"""
Test ComfyUI InfiniteTalk workflow via API

This script tests the ComfyUI connection using only standard library.
"""

import os
import json
import time
import uuid
import urllib.request
import urllib.parse
from pathlib import Path


COMFYUI_URL = os.environ.get("COMFYUI_POD_URL", "https://okzrfdtlyvcf57-8188.proxy.runpod.net")


def api_get(endpoint: str) -> dict:
    """GET request to ComfyUI API"""
    url = f"{COMFYUI_URL}{endpoint}"
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36')
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode())


def api_post_json(endpoint: str, data: dict) -> dict:
    """POST JSON to ComfyUI API"""
    url = f"{COMFYUI_URL}{endpoint}"
    body = json.dumps(data).encode('utf-8')
    req = urllib.request.Request(url, data=body)
    req.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode())


def upload_file(file_path: Path) -> str:
    """Upload a file to ComfyUI input folder using multipart form"""
    import mimetypes
    
    boundary = f"----WebKitFormBoundary{uuid.uuid4().hex[:16]}"
    
    with open(file_path, "rb") as f:
        file_data = f.read()
    
    content_type = mimetypes.guess_type(file_path.name)[0] or 'application/octet-stream'
    
    body = (
        f'--{boundary}\r\n'
        f'Content-Disposition: form-data; name="image"; filename="{file_path.name}"\r\n'
        f'Content-Type: {content_type}\r\n\r\n'
    ).encode('utf-8') + file_data + (
        f'\r\n--{boundary}\r\n'
        f'Content-Disposition: form-data; name="type"\r\n\r\n'
        f'input\r\n'
        f'--{boundary}\r\n'
        f'Content-Disposition: form-data; name="overwrite"\r\n\r\n'
        f'true\r\n'
        f'--{boundary}--\r\n'
    ).encode('utf-8')
    
    url = f"{COMFYUI_URL}/upload/image"
    req = urllib.request.Request(url, data=body)
    req.add_header('Content-Type', f'multipart/form-data; boundary={boundary}')
    req.add_header('User-Agent', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36')
    
    with urllib.request.urlopen(req, timeout=120) as response:
        result = json.loads(response.read().decode())
        print(f"Uploaded: {file_path.name} -> {result.get('name')}")
        return result.get("name")


def check_connection():
    """Check if ComfyUI is reachable"""
    try:
        stats = api_get("/system_stats")
        print(f"✅ Connected to ComfyUI")
        devices = stats.get('devices', [{}])
        if devices:
            print(f"   GPU: {devices[0].get('name', 'Unknown')}")
            vram = devices[0].get('vram_total', 0)
            print(f"   VRAM: {vram / 1e9:.1f}GB")
        return True
    except Exception as e:
        print(f"❌ Cannot connect to ComfyUI: {e}")
        return False


def get_object_info() -> dict:
    """Get available node types"""
    return api_get("/object_info")


def find_infinitetalk_nodes():
    """Find InfiniteTalk-related nodes"""
    info = get_object_info()
    
    infinitetalk_nodes = []
    for node_name in info.keys():
        if 'talk' in node_name.lower() or 'infinit' in node_name.lower() or 'multi' in node_name.lower():
            infinitetalk_nodes.append(node_name)
    
    return sorted(infinitetalk_nodes)


def main():
    print("=" * 60)
    print("ComfyUI InfiniteTalk Test")
    print("=" * 60)
    
    # Check connection
    if not check_connection():
        return
    
    # Find InfiniteTalk nodes
    print("\n📦 InfiniteTalk-related nodes:")
    nodes = find_infinitetalk_nodes()
    for node in nodes:
        print(f"   - {node}")
    
    # Check uploads
    print("\n📤 Test file uploads:")
    project_dir = Path(__file__).parent.parent.parent
    
    audio_path = project_dir / "test_output" / "test_audio.mp3"
    image_path = project_dir / "hosts" / "reference" / "female_host_1.jpg"
    
    if audio_path.exists():
        upload_file(audio_path)
    else:
        print(f"   ⚠️ Audio not found: {audio_path}")
    
    if image_path.exists():
        upload_file(image_path)
    else:
        print(f"   ⚠️ Image not found: {image_path}")
    
    # Get node info for InfiniteTalk sampler
    print("\n📋 WanInfiniteTalkSampler inputs:")
    info = get_object_info()
    if "WanInfiniteTalkSampler" in info:
        sampler_info = info["WanInfiniteTalkSampler"]
        required = sampler_info.get("input", {}).get("required", {})
        optional = sampler_info.get("input", {}).get("optional", {})
        
        print("   Required:")
        for name, spec in required.items():
            print(f"     - {name}: {spec[0] if isinstance(spec, list) else spec}")
        
        if optional:
            print("   Optional:")
            for name, spec in list(optional.items())[:5]:
                print(f"     - {name}: {spec[0] if isinstance(spec, list) else spec}")
    
    print("\n✅ ComfyUI is ready for InfiniteTalk!")
    print("\nNext: Run manual test in browser to verify workflow works")


if __name__ == "__main__":
    main()
