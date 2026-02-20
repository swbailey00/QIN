"""
Visual Generation Module for The Qyr Interstellar Network (QIN).

V2 Enhancement:
- Generates ONE Master Subject Plate for Anchor-Unit 72.
- Generates UNIQUE Graphic Plates for each news story using image_focus field.
- Category-specific visual themes for 7-scene structure.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

from .qyr_translator import BroadcastScript, Scene

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------
# Canonical Visual Constants
# ---------------------------------------------------------------
ANCHOR_APPEARANCE = (
    "Anchor-Unit 72, a tall imposing alien humanoid with deep purple "
    "iridescent armored skin, four luminous amber eyes arranged in a "
    "diamond pattern on the face, angular jaw, no visible nose, thin "
    "slit mouth, elongated skull with subtle cranial ridges, wearing a "
    "sleek matte-black broadcast uniform with glowing cyan trim lines "
    "and the Qyr Interstellar Network emblem on the left chest"
)

QUALITY_SUFFIX = (
    "sharp clean lines, high detail, cel animation quality, "
    "retro science fiction illustration"
)

NEGATIVE_PROMPT = (
    "blurry, low quality, deformed, extra limbs, bad anatomy, "
    "watermark, cropped, out of frame, duplicate, "
    "low resolution, jpeg artifacts, photorealistic, 3D render, "
    "modern digital art, gritty, dark, horror"
)

# ---------------------------------------------------------------
# Category-Specific Visual Themes — Retro Sci-Fi Cel Animation
# ---------------------------------------------------------------
CATEGORY_VISUAL_THEMES = {
    "INTRO": (
        "retro sci-fi network title card, space station control room display, "
        "alien glyphs on a clean geometric panel, Jetsons-style push-button console"
    ),
    "GLOBAL": (
        "retro sci-fi holographic globe on a clean pedestal, "
        "planet Earth with flat cel-shaded continents, blinking indicator lights, "
        "Star Trek animated series planet map style"
    ),
    "US_NEWS": (
        "retro sci-fi regional map display panel, flat geometric continent shapes, "
        "blinking location markers, Jetsons-style control room readout"
    ),
    "US_POLITICS": (
        "retro sci-fi flowchart on a glowing wall panel, "
        "clean geometric arrows and boxes, alien bureaucracy diagram, "
        "Star Trek animated series computer display style"
    ),
    "WAR_SPORTS": (
        "retro sci-fi tactical grid map, flat geometric unit tokens, "
        "scoreboard display with alien numerals, "
        "Star Trek animated series battle schematic style"
    ),
    "FLUFF": (
        "retro sci-fi specimen observation panel, "
        "cute Jetsons-style illustrated creature in a round viewport, "
        "clean pastel background with geometric border"
    ),
    "OUTRO": (
        "retro sci-fi broadcast sign-off screen, "
        "alien network logo on a clean geometric panel, "
        "Jetsons-style closing title card with stars"
    ),
    # Legacy scene IDs for backward compatibility
    "STORY_1": (
        "retro sci-fi information display panel, "
        "clean cel-shaded geometric graphic, Star Trek animated series style"
    ),
    "STORY_2": (
        "retro sci-fi information display panel, "
        "clean cel-shaded geometric graphic, Star Trek animated series style"
    ),
}


@dataclass
class PromptPair:
    """Pairing scene IDs with their specific required prompts."""

    scene_id: str
    subject_plate: Optional[Dict[str, str]] = None
    graphic_plate: Optional[Dict[str, str]] = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


class VisualEngineer:
    """Generates optimized ComfyUI prompt JSON for the QIN Entropy Stream."""

    def __init__(self) -> None:
        pass

    def _build_master_anchor_prompt(self) -> Dict[str, str]:
        """
        Build the ONE Master Subject Plate prompt.
        This serves as the driving video for all segments.
        """
        positive = (
            f"medium close-up shot of {ANCHOR_APPEARANCE}, "
            f"positioned on the LEFT side of frame (viewer's left), "
            f"direct eye contact with camera, all four eyes focused on viewer, "
            f"neutral authoritative expression, "
            f"bright solid green screen background (#00FF00 chroma key green), "
            f"sharp rim lighting along right side of face and shoulder, "
            f"key light from front-left illuminating face evenly, "
            f"broadcast studio setting, {QUALITY_SUFFIX}"
        )

        return {
            "positive": positive,
            "negative": NEGATIVE_PROMPT,
            "notes": "MASTER ANCHOR PLATE: Generate once per episode for character consistency."
        }

    def _graphic_prompt(self, scene: Scene) -> Dict[str, str]:
        """
        Build unique Graphic Plate prompts for news stories.

        Uses image_focus field (story-specific content description) if available,
        otherwise falls back to stage_direction for visual context.
        Incorporates category-specific visual themes.
        """
        # Get category-specific theme
        category_theme = CATEGORY_VISUAL_THEMES.get(scene.scene_id, "")

        # V2: Prefer image_focus (LLM-generated story-specific visual description)
        # Fall back to stage_direction for backward compatibility
        if hasattr(scene, 'image_focus') and scene.image_focus:
            story_context = scene.image_focus
            logger.debug("Using image_focus for %s: %s", scene.scene_id, story_context[:80])
        elif scene.stage_direction:
            story_context = scene.stage_direction
            logger.debug("Falling back to stage_direction for %s", scene.scene_id)
        else:
            story_context = scene.scene_title
            logger.debug("Using scene_title for %s", scene.scene_id)

        # Build the positive prompt with category theme integration
        base_style = (
            "1970s retro science fiction cel animation, "
            "Star Trek The Animated Series art style, The Jetsons cartoon aesthetic, "
            "flat cel shading, clean thick outlines, limited color palette, "
            "muted pastels of teal and coral and cream and mustard yellow, "
            "cheesy low-budget sci-fi charm, chunky geometric shapes, "
            "fake alien control panels with blinking indicator lights, "
            "round porthole windows, bubble helmets, retro-futurist design"
        )

        if category_theme:
            positive = (
                f"(retro sci-fi cel animation graphic panel:1.4) showing: {story_context}. "
                f"Category visual: {category_theme}. "
                f"Art style: ({base_style}:1.3). "
                f"The graphic is a (flat 2D animated illustration:1.3) that looks like a "
                f"screen readout or display panel from a 1970s animated science fiction TV show. "
                f"Composition: (perfectly centered, head-on flat view, no perspective distortion:1.5). "
                f"Background: (solid flat chroma-key green #00FF00:1.5). "
                f"No realistic humans or faces. Cartoon and illustrated only. "
                f"{QUALITY_SUFFIX}"
            )
        else:
            positive = (
                f"(retro sci-fi cel animation graphic panel:1.4) showing: {story_context}. "
                f"Art style: ({base_style}:1.3). "
                f"The graphic is a (flat 2D animated illustration:1.3) that looks like a "
                f"screen readout or display panel from a 1970s animated science fiction TV show. "
                f"Composition: (perfectly centered, head-on flat view, no perspective distortion:1.5). "
                f"Background: (solid flat chroma-key green #00FF00:1.5). "
                f"No realistic humans or faces. Cartoon and illustrated only. "
                f"{QUALITY_SUFFIX}"
            )

        return {
            "positive": positive,
            "negative": (
                f"{NEGATIVE_PROMPT}, realistic humans, realistic faces, perspective distortion, "
                "cluttered background, modern design, photorealism, dark background, black background, "
                "cinematic lighting, lens flare, bokeh"
            ),
            "notes": f"Retro sci-fi cel animation graphic panel for scene {scene.scene_id}."
        }

    def generate_prompts_for_scene(self, scene: Scene) -> PromptPair:
        """
        Generate prompts for a single scene.

        Args:
            scene: The Scene to generate prompts for.

        Returns:
            PromptPair with graphic_plate (and subject_plate for INTRO).
        """
        # Only INTRO gets a subject plate
        subject_plate = None
        if scene.scene_id == "INTRO":
            subject_plate = self._build_master_anchor_prompt()

        return PromptPair(
            scene_id=scene.scene_id,
            subject_plate=subject_plate,
            graphic_plate=self._graphic_prompt(scene),
        )

    def generate_prompts(self, script: BroadcastScript) -> List[PromptPair]:
        """Generate all visual prompts for a broadcast script.

        Returns one PromptPair per scene: the first scene gets the master
        anchor Subject Plate, and every scene gets a unique Graphic Plate.
        """
        master_anchor = self._build_master_anchor_prompt()
        pairs: List[PromptPair] = []

        for i, scene in enumerate(script.scenes):
            pair = PromptPair(
                scene_id=scene.scene_id,
                subject_plate=master_anchor if i == 0 else None,
                graphic_plate=self._graphic_prompt(scene),
            )
            pairs.append(pair)
            logger.debug("Prompts for %s: %s", scene.scene_id, pair.to_dict())

        logger.info("Generated %d prompt pair(s).", len(pairs))
        return pairs

    def save_prompts(self, pairs: List[PromptPair], output_dir: Path) -> Path:
        """Saves prompts to comfyui_prompts.json."""
        output_dir.mkdir(parents=True, exist_ok=True)
        filepath = output_dir / "comfyui_prompts.json"
        data = [p.to_dict() for p in pairs]
        with open(filepath, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        return filepath
