"""Class-service clients for the AI Jukebox.

One client per service (all server-side), built on a shared retrying base:
- Qwen 3.6 (9001):      text generation  -> services/qwen.py
- FLUX.2 klein (9006):  cover art images -> services/flux.py
- ACE-Step 1.5 (9007):  music generation -> services/acestep.py
- Chatterbox V3 (9008): speech + cloning -> services/chatterbox.py
"""
from services.errors import AppError
from services.qwen import QwenClient, strip_thinking
from services.flux import FluxClient
from services.acestep import AceStepClient
from services.chatterbox import ChatterboxClient

__all__ = [
    "AppError",
    "QwenClient",
    "FluxClient",
    "AceStepClient",
    "ChatterboxClient",
    "strip_thinking",
]
