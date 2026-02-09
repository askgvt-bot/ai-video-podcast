"""Video generation and stitching modules"""

from .omnihuman import OmniHumanClient, OmniHumanResult
from .runpod_client import RunPodInfiniteTalkClient, InfiniteTalkResult
from .stitch import stitch_simple, stitch_with_transitions, stitch_podcast_episode

__all__ = [
    # RunPod InfiniteTalk (recommended - 30x cheaper)
    'RunPodInfiniteTalkClient',
    'InfiniteTalkResult',
    # fal.ai OmniHuman (fallback)
    'OmniHumanClient',
    'OmniHumanResult', 
    # Stitching
    'stitch_simple',
    'stitch_with_transitions',
    'stitch_podcast_episode'
]
