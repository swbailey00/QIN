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
    "sharp clean lines, high detail, vintage science fiction illustration quality, "
    "retro science fiction magazine art"
)

NEGATIVE_PROMPT = (
    "blurry, low quality, deformed, extra limbs, bad anatomy, "
    "watermark, cropped, out of frame, duplicate, "
    "low resolution, jpeg artifacts, 3D render, "
    "modern digital art, gritty, horror, "
    "Jetsons cartoon, Hanna-Barbera cartoon, Saturday morning cartoon, chibi, "
    "green tint on subject, green cast, green contamination on foreground"
)

# ---------------------------------------------------------------
# Category-Specific Visual Themes — Retro Sci-Fi Cel Animation
# ---------------------------------------------------------------
CATEGORY_VISUAL_THEMES = {
    "INTRO": (
        "QIN network broadcast title card, alien network emblem on dark control panel, "
        "entropy dial gauges with glowing amber indicators, scrolling alien glyph ticker"
    ),
    "GLOBAL": (
        "alien broadcast panel border with Qyr data readout sidebar, "
        "blinking sector indicator lights, Qyr geographic overlay frame"
    ),
    "US_NEWS": (
        "alien broadcast regional dispatch panel border, "
        "Qyr scanning readout frame with blinking location marker"
    ),
    "US_POLITICS": (
        "alien broadcast politics panel frame, Recursive Stupidity Index gauge in corner, "
        "Qyr bureaucracy diagram overlay border"
    ),
    "WAR_SPORTS": (
        "alien sports broadcast scoreboard overlay border, "
        "KINETIC SPORT MATCH STATS sidebar panel, faction color indicators"
    ),
    "FLUFF": (
        "alien specimen observation panel border, "
        "Qyr scientific measurement gauges in corners, circular viewport frame"
    ),
    "LOCAL_OZARKS": (
        "alien micro-sector field report panel border, "
        "Qyr topographic survey overlay frame, blinking beacon indicators"
    ),
    "SPONSOR": (
        "alien infomercial panel border, Paper Faith currency symbol indicator, "
        "blinking SPONSORED TRANSMISSION indicator light"
    ),
    "OUTRO": (
        "QIN broadcast sign-off panel, alien network logo, "
        "blinking TRANSMISSION ENDED indicator, starfield through porthole"
    ),
    # Legacy scene IDs for backward compatibility
    "STORY_1": "alien broadcast information panel border, Qyr data readout frame",
    "STORY_2": "alien broadcast information panel border, Qyr data readout frame",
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
        Composed for 1344x768 (16:9) frame with anchor on the left side,
        leaving the right side open for OTS graphic overlays in post.
        """
        positive = (
            f"medium close-up shot of {ANCHOR_APPEARANCE}, "
            f"positioned on the LEFT side of the 16:9 widescreen frame, "
            f"right side of frame is empty broadcast studio background, "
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
            "notes": "MASTER ANCHOR PLATE: 16:9 frame, anchor left, OTS zone right. Generate once per episode."
        }

    @staticmethod
    def _dialogue_excerpt(dialogue: str, max_chars: int = 250) -> str:
        """Return a trimmed excerpt of dialogue at a sentence boundary."""
        if not dialogue or len(dialogue) <= max_chars:
            return dialogue.strip()
        truncated = dialogue[:max_chars]
        last_period = truncated.rfind(".")
        return (truncated[:last_period + 1] if last_period > 50 else truncated).strip()

    def _graphic_prompt(self, scene: Scene) -> Dict[str, str]:
        """
        Build unique Graphic Plate prompts for news stories.

        Story content is the PRIMARY visual subject — matching what the anchor
        is actually telling is more important than style.

        Priority order for story context:
          1. image_focus (now story-specific, generated from actual dialogue)
          2. anchor_dialogue excerpt (direct fallback — always story-relevant)
          3. stage_direction / scene_title (last resort)

        Art style is applied as a secondary modifier at reduced weight.
        Composition is wide landscape (16:9 OTS format, 1344x768).
        """
        # Get category-specific style theme (secondary modifier only)
        category_theme = CATEGORY_VISUAL_THEMES.get(scene.scene_id, "")

        # Determine story context — what is the anchor actually talking about?
        image_focus = getattr(scene, "image_focus", "") or ""
        dialogue_excerpt = self._dialogue_excerpt(scene.anchor_dialogue or "")

        if image_focus and len(image_focus) > 20:
            # Primary: story-specific image_focus from the improved LLM call
            story_context = image_focus
            source = "image_focus"
        elif dialogue_excerpt:
            # Fallback: use the actual dialogue — always story-relevant
            story_context = dialogue_excerpt
            source = "anchor_dialogue"
        elif scene.stage_direction:
            story_context = scene.stage_direction
            source = "stage_direction"
        else:
            story_context = scene.scene_title
            source = "scene_title"

        logger.debug(
            "Graphic prompt for %s using %s: %s",
            scene.scene_id, source, story_context[:80],
        )

        # When image_focus is primary, add the first sentence of anchor_dialogue as a
        # low-weight supplement so SDXL sees the actual story subject even if image_focus
        # is slightly generic.
        dialogue_supplement = ""
        if source == "image_focus" and scene.anchor_dialogue:
            first_sentence = scene.anchor_dialogue.split(".")[0].strip()
            if len(first_sentence) > 20:
                dialogue_supplement = f"(story: {first_sentence[:140]}:0.9). "

        # Art style — Qyr visual identity from almanac, applied at moderate weight
        base_style = (
            "1970s retro science fiction illustration style, "
            "vintage sci-fi magazine cover painting aesthetic, "
            "NASA concept art retro-futurist design, "
            "Qyr alien broadcast visual identity: deep purple amber gold cyan blue dark slate, "
            "flat matte color fills, clean precise line illustration, "
            "limited sophisticated color palette, "
            "alien instrument panels with bioluminescent amber and cyan indicator lights, "
            "geometric alien architecture, retro-futurist design language"
        )

        # Story content LEADS at highest weight — style and UI framing follow
        if category_theme:
            positive = (
                f"({story_context}:1.5). "
                f"{dialogue_supplement}"
                f"QIN alien broadcast graphic plate. "
                f"({base_style}:1.0). "
                f"UI frame elements: {category_theme}. "
                f"(matte flat illustration, clean precise artwork:1.1). "
                f"Wide landscape 16:9 composition, "
                f"deep space dark background with subtle alien control room ambient lighting. "
                f"No realistic human faces. Illustrated style only. "
                f"{QUALITY_SUFFIX}"
            )
        else:
            positive = (
                f"({story_context}:1.5). "
                f"{dialogue_supplement}"
                f"QIN alien broadcast graphic plate. "
                f"({base_style}:1.0). "
                f"(matte flat illustration, clean precise artwork:1.1). "
                f"Wide landscape 16:9 composition, "
                f"deep space dark background with subtle alien control room ambient lighting. "
                f"No realistic human faces. Illustrated style only. "
                f"{QUALITY_SUFFIX}"
            )

        return {
            "positive": positive,
            "negative": (
                "blurry, low quality, deformed, extra limbs, bad anatomy, "
                "watermark, cropped, out of frame, duplicate, "
                "low resolution, jpeg artifacts, 3D render, modern digital art, horror, "
                "Jetsons cartoon, Saturday morning cartoon, Hanna-Barbera, chibi, flat vector, "
                "green screen, neon green, bright green background, "
                "green tint on subject, green cast on foreground, "
                "perspective distortion, cluttered background, "
                "cinematic lighting, lens flare, bokeh, photorealistic"
            ),
            "notes": (
                f"16:9 QIN broadcast graphic for scene {scene.scene_id}. "
                f"Story source: {source}."
            ),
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
