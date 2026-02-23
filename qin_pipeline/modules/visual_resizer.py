"""
visual_resizer.py — Scale/confirm images to 1344x768 (16:9 OTS format).

Confirms ComfyUI 1344x768 output is at the correct size and scales if needed.
Replaces the old 1024x1024 → 1280x720 letterbox step.

1344x768 is the SDXL native near-16:9 bucket used for over-the-shoulder
news graphic plates in the QIN broadcast pipeline.

Used by the QIN pipeline as Step 4b after ComfyUI generation.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image

logger = logging.getLogger(__name__)

TARGET_W = 1344
TARGET_H = 768
TARGET_SIZE = (TARGET_W, TARGET_H)
PAD_COLOR = (0, 0, 0)


def letterbox_image(
    source_path: Path,
    dest_path: Optional[Path] = None,
    target_size: Tuple[int, int] = TARGET_SIZE,
    pad_color: Tuple[int, int, int] = PAD_COLOR,
) -> Path:
    """
    Scale an image to target_size without distortion.

    Scales source to fit within target_size (preserving aspect ratio),
    then pastes centered on a canvas of target_size.
    When source is already 1344x768, this is a no-op (fast copy).

    Args:
        source_path: Input image path (e.g. 1344x768 PNG).
        dest_path: Output path. If None, overwrites source_path in place.
        target_size: (width, height) of output canvas.
        pad_color: RGB tuple for letterbox bar fill.

    Returns:
        Path to the saved letterboxed image.

    Raises:
        FileNotFoundError: If source_path does not exist.
        RuntimeError: On Pillow processing failure.
    """
    if not source_path.exists():
        raise FileNotFoundError(f"Source image not found: {source_path}")

    if dest_path is None:
        dest_path = source_path

    target_w, target_h = target_size

    try:
        with Image.open(source_path) as img:
            src_w, src_h = img.size

            if (src_w, src_h) == (target_w, target_h):
                if dest_path != source_path:
                    import shutil
                    shutil.copy2(source_path, dest_path)
                logger.debug("Image already %dx%d, no resize needed.", target_w, target_h)
                return dest_path

            scale = min(target_w / src_w, target_h / src_h)
            scaled_w = int(src_w * scale)
            scaled_h = int(src_h * scale)

            scaled_img = img.resize((scaled_w, scaled_h), Image.LANCZOS)

            canvas = Image.new("RGB", (target_w, target_h), pad_color)

            paste_x = (target_w - scaled_w) // 2
            paste_y = (target_h - scaled_h) // 2
            canvas.paste(scaled_img, (paste_x, paste_y))

            dest_path.parent.mkdir(parents=True, exist_ok=True)
            canvas.save(str(dest_path), format="PNG")

        logger.info(
            "Letterboxed %s: %dx%d -> %dx%d (scale=%.3f, pad=%d,%d) -> %s",
            source_path.name, src_w, src_h, target_w, target_h,
            scale, paste_x, paste_y, dest_path,
        )
        return dest_path

    except Exception as exc:
        raise RuntimeError(f"Failed to letterbox image {source_path}: {exc}") from exc


def resize_scene_graphic(
    scene_id: str,
    output_dir: Path,
    target_size: Tuple[int, int] = TARGET_SIZE,
) -> Optional[Path]:
    """
    Locate and letterbox a scene's graphic plate in-place.

    Looks for: {output_dir}/scenes/{scene_id}/{scene_id}_graphic_plate.png

    Args:
        scene_id: Scene identifier (e.g. "INTRO").
        output_dir: Base output directory for the run.
        target_size: Target canvas size.

    Returns:
        Path to the resized image, or None if source not found or on error.
    """
    source = output_dir / "scenes" / scene_id / f"{scene_id}_graphic_plate.png"
    if not source.exists():
        logger.warning("Graphic plate not found for scene %s: %s", scene_id, source)
        return None

    try:
        return letterbox_image(source, dest_path=source, target_size=target_size)
    except Exception:
        logger.exception("Failed to resize graphic plate for scene %s", scene_id)
        return None
