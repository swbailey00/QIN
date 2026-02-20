"""
ComfyUI Visual Generator for The Qyr Interstellar Network.

Orchestrates image generation for all broadcast scenes using the
ComfyUI client and visual prompts from VisualEngineer.

V2 Enhancement: Per-scene output directories for organized asset management.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from .comfyui_client import ComfyUIClient, ComfyUIConfig, GeneratedImage
from .visual_engineer import VisualEngineer, PromptPair
from .qyr_translator import BroadcastScript, Scene

logger = logging.getLogger(__name__)


@dataclass
class GenerationResult:
    """Results from a full broadcast generation run."""

    scenes_generated: int
    images_generated: int
    total_time: float
    images: List[GeneratedImage]
    errors: List[str]

    def to_dict(self) -> dict:
        return {
            "scenes_generated": self.scenes_generated,
            "images_generated": self.images_generated,
            "total_time": round(self.total_time, 2),
            "images": [img.to_dict() for img in self.images],
            "errors": self.errors,
        }


class ComfyUIGenerator:
    """
    High-level generator that produces all visual assets for a broadcast.

    For each scene, generates:
    - Subject Plate: Anchor-Unit 72 on green screen (only for INTRO)
    - Graphic Plate: Holographic news graphic (for all scenes)

    V2: Images are saved to per-scene directories:
        output_dir/scenes/{scene_id}/{scene_id}_graphic_plate.png
    """

    def __init__(
        self,
        config: Optional[ComfyUIConfig] = None,
        generate_subject_plates: bool = True,
        generate_graphic_plates: bool = True,
    ):
        """
        Initialize the generator.

        Args:
            config: ComfyUI configuration.
            generate_subject_plates: Whether to generate anchor images.
            generate_graphic_plates: Whether to generate graphic overlays.
        """
        self.config = config or ComfyUIConfig()
        self.client = ComfyUIClient(self.config)
        self.engineer = VisualEngineer()
        self.generate_subject_plates = generate_subject_plates
        self.generate_graphic_plates = generate_graphic_plates

    def is_available(self) -> bool:
        """Check if ComfyUI is available."""
        return self.client.is_available()

    def validate_checkpoint(self) -> bool:
        """Check if the configured checkpoints exist in ComfyUI."""
        models = self.client.get_models()

        # Check base checkpoint for refiner workflow
        if self.config.use_refiner_workflow:
            if self.config.base_checkpoint not in models:
                logger.error(
                    "Base checkpoint '%s' not found in ComfyUI. Available: %s",
                    self.config.base_checkpoint,
                    ", ".join(models[:5]) + ("..." if len(models) > 5 else ""),
                )
                return False
            if self.config.refiner_checkpoint not in models:
                logger.error(
                    "Refiner checkpoint '%s' not found in ComfyUI. Available: %s",
                    self.config.refiner_checkpoint,
                    ", ".join(models[:5]) + ("..." if len(models) > 5 else ""),
                )
                return False
            return True
        else:
            # Check simple workflow checkpoint
            if self.config.checkpoint in models:
                return True
            logger.error(
                "Checkpoint '%s' not found in ComfyUI. Available: %s",
                self.config.checkpoint,
                ", ".join(models[:5]) + ("..." if len(models) > 5 else ""),
            )
            return False

    def generate_scene_image(
        self,
        scene: Scene,
        output_dir: Path,
        seed: Optional[int] = None,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> Optional[GeneratedImage]:
        """
        Generate the graphic plate image for a single scene.

        Saves to: {output_dir}/scenes/{scene_id}/{scene_id}_graphic_plate.png

        Args:
            scene: The Scene to generate an image for.
            output_dir: Base output directory.
            seed: Optional random seed.
            progress_callback: Optional progress callback.

        Returns:
            GeneratedImage or None on failure.
        """
        # Create scene-specific directory
        scene_dir = output_dir / "scenes" / scene.scene_id
        scene_dir.mkdir(parents=True, exist_ok=True)

        # Generate prompt for this scene
        prompt_pairs = self.engineer.generate_prompts_for_scene(scene)

        if not prompt_pairs or not prompt_pairs.graphic_plate:
            logger.error("No graphic plate prompt for scene %s", scene.scene_id)
            return None

        logger.info("Generating graphic plate for scene %s", scene.scene_id)

        try:
            result = self.client.generate_image(
                positive_prompt=prompt_pairs.graphic_plate["positive"],
                negative_prompt=prompt_pairs.graphic_plate["negative"],
                output_dir=scene_dir,
                scene_id=scene.scene_id,
                plate_type="graphic",
                seed=seed,
            )
            if result:
                logger.info(
                    "Generated %s graphic plate in %.1fs",
                    scene.scene_id, result.generation_time
                )
            return result
        except Exception as e:
            logger.exception("Error generating graphic plate for %s", scene.scene_id)
            return None

    def generate_all(
        self,
        script: BroadcastScript,
        output_dir: Path,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
        seed: Optional[int] = None,
        use_per_scene_dirs: bool = True,
    ) -> GenerationResult:
        """
        Generate all visual assets for a broadcast script.

        Args:
            script: The broadcast script containing scenes.
            output_dir: Directory to save generated images.
            progress_callback: Optional callback(scene_id, current, total).
            seed: Base seed for deterministic generation.
            use_per_scene_dirs: If True, save to scenes/{id}/, else to images/.

        Returns:
            GenerationResult with all generated images and metadata.
        """
        import time
        start_time = time.time()

        # Generate prompts for all scenes.
        prompt_pairs = self.engineer.generate_prompts(script)

        # Calculate total images to generate.
        total_images = 0
        if self.generate_subject_plates:
            # Only count scenes that have subject plates
            total_images += sum(1 for p in prompt_pairs if p.subject_plate)
        if self.generate_graphic_plates:
            total_images += len(prompt_pairs)

        generated_images: List[GeneratedImage] = []
        errors: List[str] = []
        current_image = 0

        for i, pair in enumerate(prompt_pairs):
            scene_seed = (seed + i * 1000) if seed else None

            # Determine output directory
            if use_per_scene_dirs:
                images_dir = output_dir / "scenes" / pair.scene_id
            else:
                images_dir = output_dir / "images"
            images_dir.mkdir(parents=True, exist_ok=True)

            # Generate Subject Plate (only if it exists for this scene).
            if self.generate_subject_plates and pair.subject_plate:
                current_image += 1
                logger.info(
                    "Generating Subject Plate for %s (%d/%d)",
                    pair.scene_id, current_image, total_images
                )

                if progress_callback:
                    progress_callback(pair.scene_id, current_image, total_images)

                try:
                    result = self.client.generate_image(
                        positive_prompt=pair.subject_plate["positive"],
                        negative_prompt=pair.subject_plate["negative"],
                        output_dir=images_dir,
                        scene_id=pair.scene_id,
                        plate_type="subject",
                        seed=scene_seed,
                    )
                    if result:
                        generated_images.append(result)
                        logger.info(
                            "Generated %s subject plate in %.1fs",
                            pair.scene_id, result.generation_time
                        )
                    else:
                        errors.append(f"Failed to generate subject plate for {pair.scene_id}")
                except Exception as e:
                    logger.exception("Error generating subject plate for %s", pair.scene_id)
                    errors.append(f"Subject plate {pair.scene_id}: {str(e)}")

            # Generate Graphic Plate.
            if self.generate_graphic_plates and pair.graphic_plate:
                current_image += 1
                logger.info(
                    "Generating Graphic Plate for %s (%d/%d)",
                    pair.scene_id, current_image, total_images
                )

                if progress_callback:
                    progress_callback(pair.scene_id, current_image, total_images)

                try:
                    # Use different seed for graphic plate.
                    graphic_seed = (scene_seed + 500) if scene_seed else None

                    result = self.client.generate_image(
                        positive_prompt=pair.graphic_plate["positive"],
                        negative_prompt=pair.graphic_plate["negative"],
                        output_dir=images_dir,
                        scene_id=pair.scene_id,
                        plate_type="graphic",
                        seed=graphic_seed,
                    )
                    if result:
                        generated_images.append(result)
                        logger.info(
                            "Generated %s graphic plate in %.1fs",
                            pair.scene_id, result.generation_time
                        )
                    else:
                        errors.append(f"Failed to generate graphic plate for {pair.scene_id}")
                except Exception as e:
                    logger.exception("Error generating graphic plate for %s", pair.scene_id)
                    errors.append(f"Graphic plate {pair.scene_id}: {str(e)}")

        total_time = time.time() - start_time

        return GenerationResult(
            scenes_generated=len(prompt_pairs),
            images_generated=len(generated_images),
            total_time=total_time,
            images=generated_images,
            errors=errors,
        )

    def generate_single(
        self,
        prompt_pair: PromptPair,
        output_dir: Path,
        plate_type: str = "subject",
        seed: Optional[int] = None,
    ) -> Optional[GeneratedImage]:
        """
        Generate a single image from a prompt pair.

        Args:
            prompt_pair: The PromptPair containing prompts.
            output_dir: Directory to save the image.
            plate_type: "subject" or "graphic".
            seed: Optional random seed.

        Returns:
            GeneratedImage or None on failure.
        """
        images_dir = output_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

        if plate_type == "subject":
            prompts = prompt_pair.subject_plate
        else:
            prompts = prompt_pair.graphic_plate

        if not prompts:
            logger.error("No %s prompts in pair for %s", plate_type, prompt_pair.scene_id)
            return None

        return self.client.generate_image(
            positive_prompt=prompts["positive"],
            negative_prompt=prompts["negative"],
            output_dir=images_dir,
            scene_id=prompt_pair.scene_id,
            plate_type=plate_type,
            seed=seed,
        )
