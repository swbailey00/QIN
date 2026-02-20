"""QIN Pipeline Modules — The Qyr Interstellar Network."""

from .news_fetcher import NewsFetcher, NewsItem
from .qyr_translator import QyrTranslator, BroadcastScript
from .visual_engineer import VisualEngineer
from .chatterbox_exporter import ChatterboxExporter, ChatterboxExportConfig, TTSResult
from .comfyui_client import ComfyUIClient, ComfyUIConfig, GeneratedImage
from .comfyui_generator import ComfyUIGenerator, GenerationResult
from .visual_resizer import letterbox_image, resize_scene_graphic
from .sadtalker_runner import SadTalkerRunner, SadTalkerConfig, SadTalkerResult

__all__ = [
    "NewsFetcher",
    "NewsItem",
    "QyrTranslator",
    "BroadcastScript",
    "VisualEngineer",
    "ChatterboxExporter",
    "ChatterboxExportConfig",
    "TTSResult",
    "ComfyUIClient",
    "ComfyUIConfig",
    "ComfyUIGenerator",
    "GeneratedImage",
    "GenerationResult",
    "letterbox_image",
    "resize_scene_graphic",
    "SadTalkerRunner",
    "SadTalkerConfig",
    "SadTalkerResult",
]
