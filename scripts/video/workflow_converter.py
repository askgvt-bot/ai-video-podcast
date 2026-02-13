#!/usr/bin/env python3
"""
Convert ComfyUI UI workflow to API format.

Handles the InfiniteTalk workflow conversion and parameter updates.
"""

import json
from pathlib import Path
from typing import Dict, Any, Optional


def load_ui_workflow(path: Path) -> dict:
    """Load UI format workflow JSON"""
    with open(path) as f:
        return json.load(f)


def convert_to_api_format(
    ui_workflow: dict,
    audio_file: Optional[str] = None,
    video_file: Optional[str] = None
) -> dict:
    """
    Convert UI workflow to API prompt format.
    
    Args:
        ui_workflow: The UI workflow dict
        audio_file: Audio filename (in ComfyUI input folder)
        video_file: Video/image filename (in ComfyUI input folder)
    
    Returns:
        API-format prompt dict
    """
    
    # Build link mapping: link_id -> (source_node_id, source_slot)
    links = {}
    for link in ui_workflow.get('links', []):
        link_id = link[0]
        source_node_id = str(link[1])
        source_slot = link[2]
        links[link_id] = (source_node_id, source_slot)
    
    # Build node ID -> node mapping for GetNode resolution
    nodes_by_id = {}
    for node in ui_workflow.get('nodes', []):
        nodes_by_id[str(node.get('id'))] = node
    
    # SetNode titles map to their values
    set_nodes = {}  # title -> (node_id, output_slot)
    for node in ui_workflow.get('nodes', []):
        if node.get('type') == 'SetNode':
            title = node.get('title', '')
            if title.startswith('Set_'):
                name = title[4:]  # Remove "Set_" prefix
                node_id = str(node.get('id'))
                # Get the input link to this SetNode
                inputs = node.get('inputs', [])
                if inputs and inputs[0].get('link'):
                    link_id = inputs[0]['link']
                    if link_id in links:
                        set_nodes[name] = links[link_id]
    
    # Convert nodes to API format
    api_prompt = {}
    
    for node in ui_workflow.get('nodes', []):
        node_id = str(node.get('id'))
        node_type = node.get('class_type', node.get('type'))
        mode = node.get('mode', 0)
        
        # Skip muted nodes (mode == 2 or 4)
        if mode in [2, 4]:
            continue
        
        # Skip visual-only nodes
        if node_type in ['Note', 'MarkdownNote', 'Reroute', 'SetNode', 'PreviewAny']:
            continue
        
        # Handle GetNode - resolve to the SetNode's source
        if node_type == 'GetNode':
            continue  # GetNodes are resolved through their outputs
        
        api_node = {
            'class_type': node_type,
            'inputs': {}
        }
        
        # Get widget values
        widgets = node.get('widgets_values', [])
        
        # Process linked inputs
        node_inputs = node.get('inputs', [])
        for inp in node_inputs:
            inp_name = inp.get('name')
            link_id = inp.get('link')
            
            if link_id and link_id in links:
                source_node_id, source_slot = links[link_id]
                
                # Check if source is a GetNode - resolve it
                source_node = nodes_by_id.get(source_node_id)
                if source_node and source_node.get('type') == 'GetNode':
                    # Get the name from widgets
                    get_name = source_node.get('widgets_values', [''])[0]
                    if get_name in set_nodes:
                        source_node_id, source_slot = set_nodes[get_name]
                
                api_node['inputs'][inp_name] = [source_node_id, source_slot]
        
        # Add widget values based on node type
        if node_type == 'LoadAudio':
            # widgets_values[0] is the audio filename
            if isinstance(widgets, list) and widgets:
                api_node['inputs']['audio'] = audio_file or widgets[0]
        
        elif node_type == 'VHS_LoadVideo':
            # Handle both dict and list format
            if isinstance(widgets, dict):
                api_node['inputs']['video'] = video_file or widgets.get('video', '')
                api_node['inputs']['force_rate'] = widgets.get('force_rate', 0)
                api_node['inputs']['frame_load_cap'] = widgets.get('frame_load_cap', 0)
                api_node['inputs']['skip_first_frames'] = widgets.get('skip_first_frames', 0)
                api_node['inputs']['select_every_nth'] = widgets.get('select_every_nth', 1)
                if 'format' in widgets:
                    api_node['inputs']['format'] = widgets.get('format')
            else:
                # List format - parse by position
                api_node['inputs']['video'] = video_file or (widgets[0] if widgets else '')
        
        elif node_type == 'MultiTalkModelLoader':
            if isinstance(widgets, list) and widgets:
                api_node['inputs']['model'] = widgets[0]
        
        elif node_type == 'WanVideoVAELoader':
            if isinstance(widgets, list) and len(widgets) >= 2:
                api_node['inputs']['vae'] = widgets[0]
                api_node['inputs']['dtype'] = widgets[1]
        
        elif node_type == 'WanVideoModelLoader':
            if isinstance(widgets, list) and len(widgets) >= 3:
                api_node['inputs']['model'] = widgets[0]
                api_node['inputs']['dtype'] = widgets[1]
                api_node['inputs']['fp8_mode'] = widgets[2]
        
        elif node_type == 'WanVideoTextEncodeCached':
            if isinstance(widgets, list) and len(widgets) >= 2:
                api_node['inputs']['clip'] = widgets[0]
                api_node['inputs']['prompt'] = widgets[1]
        
        elif node_type == 'WanVideoLoraSelect':
            if isinstance(widgets, list) and len(widgets) >= 2:
                api_node['inputs']['lora_name'] = widgets[0]
                api_node['inputs']['strength'] = widgets[1]
        
        elif node_type == 'WanVideoBlockSwap':
            if isinstance(widgets, list) and len(widgets) >= 3:
                api_node['inputs']['offload'] = widgets[0]
                api_node['inputs']['blocks_to_swap'] = widgets[1]
                api_node['inputs']['swap_vram_threshold'] = widgets[2]
        
        elif node_type == 'MultiTalkWav2VecEmbeds':
            if isinstance(widgets, list) and len(widgets) >= 5:
                api_node['inputs']['normalize_loudness'] = widgets[0]
                api_node['inputs']['fps'] = widgets[1]
                api_node['inputs']['audio_scale'] = widgets[2]
                api_node['inputs']['audio_cfg_scale'] = widgets[3]
                api_node['inputs']['multi_audio_type'] = widgets[4]
        
        elif node_type == 'WanVideoImageToVideoMultiTalk':
            if isinstance(widgets, list) and len(widgets) >= 4:
                api_node['inputs']['frame_window_size'] = widgets[0]
                api_node['inputs']['motion_frame'] = widgets[1]
                api_node['inputs']['force_offload'] = widgets[2]
                api_node['inputs']['colormatch'] = widgets[3]
        
        elif node_type == 'WanVideoSampler':
            if isinstance(widgets, list) and len(widgets) >= 6:
                api_node['inputs']['seed'] = widgets[0]
                api_node['inputs']['steps'] = widgets[1]
                api_node['inputs']['cfg'] = widgets[2]
                api_node['inputs']['shift'] = widgets[3]
                api_node['inputs']['reverse_ode'] = widgets[4]
                api_node['inputs']['solver'] = widgets[5]
        
        elif node_type == 'VHS_VideoCombine':
            if isinstance(widgets, dict):
                api_node['inputs']['frame_rate'] = widgets.get('frame_rate', 25)
                api_node['inputs']['loop_count'] = widgets.get('loop_count', 0)
                api_node['inputs']['filename_prefix'] = widgets.get('filename_prefix', 'output')
                api_node['inputs']['format'] = widgets.get('format', 'video/h264-mp4')
                api_node['inputs']['pix_fmt'] = widgets.get('pix_fmt', 'yuv420p')
                api_node['inputs']['crf'] = widgets.get('crf', 19)
                api_node['inputs']['save_metadata'] = widgets.get('save_metadata', True)
                api_node['inputs']['trim_to_audio'] = widgets.get('trim_to_audio', False)
                api_node['inputs']['pingpong'] = widgets.get('pingpong', False)
                api_node['inputs']['save_output'] = widgets.get('save_output', True)
        
        # Add more node types as needed...
        
        api_prompt[node_id] = api_node
    
    return api_prompt


def save_api_workflow(api_prompt: dict, path: Path):
    """Save API workflow to file"""
    with open(path, 'w') as f:
        json.dump(api_prompt, f, indent=2)


def main():
    """Convert the InfiniteTalk workflow"""
    script_dir = Path(__file__).parent
    
    ui_workflow_path = script_dir / "infinitetalk_workflow.json"
    api_workflow_path = script_dir / "infinitetalk_api_workflow.json"
    
    print(f"Loading UI workflow from: {ui_workflow_path}")
    ui_workflow = load_ui_workflow(ui_workflow_path)
    
    print("Converting to API format...")
    api_prompt = convert_to_api_format(
        ui_workflow,
        audio_file="test_audio.mp3",
        video_file="female_host_1.jpg"
    )
    
    print(f"Saving API workflow to: {api_workflow_path}")
    save_api_workflow(api_prompt, api_workflow_path)
    
    print(f"\nConverted {len(api_prompt)} nodes")
    print("\nKey nodes in API workflow:")
    for node_id, node in api_prompt.items():
        ct = node['class_type']
        if any(x in ct for x in ['LoadAudio', 'LoadVideo', 'VHS_', 'Talk', 'Sampler', 'Combine']):
            print(f"  {node_id}: {ct}")
            if node.get('inputs'):
                print(f"    {node['inputs']}")


if __name__ == "__main__":
    main()
