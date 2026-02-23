"""
main.py — The QIN Pipeline Orchestrator (V2).

Runs the full daily broadcast pipeline with 9-scene structure:
  1. Fetch categorized real-world news via RSS.
  2. Translate them into a 9-scene Qyr Entropy Stream script via Ollama.
  3. Generate ComfyUI-ready visual prompts.
  4. (Optional) Generate per-scene images via local ComfyUI.
  5. Export per-scene TTS-optimized scripts for ChatterboxReader.
  6. (Optional) Synthesize per-scene audio via Coqui TTS.
  7. Write all artifacts into organized per-scene directories.
  8. (Optional) Assemble final broadcast MP4 via FFmpeg.

Usage:
    python main.py
    python main.py --model llama3.2
    python main.py --comfyui             # Generate images via ComfyUI
    python main.py --no-chatterbox       # Skip ChatterboxReader export
    python main.py --coqui-tts           # Also generate Coqui TTS audio
    python main.py --sadtalker           # Generate talking-head videos
    python main.py --sadtalker --no-assemble  # Sadtalker but skip final assembly

Output Structure:
    outputs/YYYY-MM-DD/
    ├── broadcast_script.json
    ├── comfyui_prompts.json
    ├── metadata.json
    ├── broadcast_final.mp4          ← assembled broadcast (Step 8)
    ├── scenes/
    │   ├── INTRO/
    │   │   ├── INTRO_graphic_plate.png
    │   │   ├── INTRO_dialogue.txt
    │   │   └── INTRO_audio.wav
    │   ├── GLOBAL/
    │   │   └── ...
    │   └── ... (9 scene folders)
    ├── sadtalker/
    │   ├── INTRO/INTRO_anchor.mp4
    │   └── ... (9 scene MP4s + final/ flat copies)
    └── combined/
        └── full_broadcast_dialogue.txt
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Pipeline modules
# ---------------------------------------------------------------------------
from modules.news_fetcher import NewsFetcher
from modules.qyr_translator import QyrTranslator, BroadcastScript, Scene
from modules.script_editor import ScriptEditor
from modules.visual_engineer import VisualEngineer
from modules.chatterbox_exporter import ChatterboxExporter, ChatterboxExportConfig
from modules.comfyui_client import ComfyUIConfig
from modules.comfyui_generator import ComfyUIGenerator
from modules.visual_resizer import resize_scene_graphic
from modules.sadtalker_runner import SadTalkerRunner, SadTalkerConfig, SadTalkerResult
from modules.video_assembler import VideoAssembler

logger = logging.getLogger("qin_pipeline")

PROJECT_ROOT = Path(__file__).resolve().parent
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DEFAULT_CHATTERBOX_PATH = Path(r"E:\AI\ChatterboxReader")
DEFAULT_COMFYUI_URL = "http://127.0.0.1:8188"
DEFAULT_CHATTERBOX_READER_PATH = Path(r"E:\AI\chatterboxreader")
DEFAULT_VOICE_REF = Path(r"C:\Users\rescu\OneDrive\Documents\Sound recordings\my_narrator.wav")
DEFAULT_SADTALKER_DIR = Path(r"E:\AI\sadtalker\SadTalker")
DEFAULT_OPENING_SEQUENCE = PROJECT_ROOT / "Cinematic_Sci_Fi_News_Opening_Sequence.mp4"
DEFAULT_CLOSING_SEQUENCE = PROJECT_ROOT / "QINClose.mp4"


# ---------------------------------------------------------------------------
# TTS helper — wraps Coqui TTS (optional fallback)
# ---------------------------------------------------------------------------

def generate_coqui_audio(
    text: str,
    output_path: Path,
    tts_model: str = "tts_models/en/ljspeech/tacotron2-DDC",
) -> Path:
    """
    Synthesize *text* to a .wav file using Coqui TTS.

    Falls back to writing a plain-text script file if TTS is unavailable.
    The .wav is formatted at 22 050 Hz mono — suitable for SadTalker input.

    NOTE: For higher quality, use ChatterboxReader instead.
    """
    try:
        from TTS.api import TTS

        logger.info("Initialising Coqui TTS model: %s", tts_model)
        tts = TTS(model_name=tts_model, progress_bar=False)
        tts.tts_to_file(text=text, file_path=str(output_path))
        logger.info("Coqui audio written to %s", output_path)
        return output_path

    except ImportError:
        logger.warning(
            "Coqui TTS is not installed (pip install TTS). "
            "Skipping Coqui audio generation."
        )
        return None

    except Exception:
        logger.exception("Coqui TTS synthesis failed.")
        return None


def generate_scene_audio(
    scene: Scene,
    output_dir: Path,
    tts_model: str = "tts_models/en/ljspeech/tacotron2-DDC",
) -> Path:
    """
    Generate audio for a single scene.

    Creates: {output_dir}/scenes/{scene_id}/{scene_id}_audio.wav
    """
    scene_dir = output_dir / "scenes" / scene.scene_id
    scene_dir.mkdir(parents=True, exist_ok=True)

    audio_path = scene_dir / f"{scene.scene_id}_audio.wav"
    result = generate_coqui_audio(scene.anchor_dialogue, audio_path, tts_model)

    if result:
        logger.info("Generated audio for scene %s", scene.scene_id)
    return result


# ---------------------------------------------------------------------------
# Metadata writer
# ---------------------------------------------------------------------------

def write_metadata(
    output_dir: Path,
    script: BroadcastScript,
    artefacts: dict,
    stats: dict = None,
    comfyui_result: dict = None,
    scene_assets: dict = None,
) -> Path:
    """Dump a metadata.json summarising the run."""
    meta = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "broadcast_title": script.broadcast_title,
        "scene_count": len(script.scenes),
        "scene_ids": [s.scene_id for s in script.scenes],
        "raw_news_count": len(script.raw_news),
        "artefacts": {k: str(v) for k, v in artefacts.items() if v is not None},
    }
    if stats:
        meta["chatterbox_stats"] = stats
    if comfyui_result:
        meta["comfyui_generation"] = comfyui_result
    if scene_assets:
        meta["scene_assets"] = scene_assets

    path = output_dir / "metadata.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2, ensure_ascii=False)
    logger.info("Metadata written to %s", path)
    return path


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run_pipeline(
    model: str = "llama3.1",
    ollama_url: str = "http://localhost:11434",
    max_items_per_category: int = 3,
    skip_editor: bool = False,
    enable_chatterbox: bool = True,
    chatterbox_path: Path = DEFAULT_CHATTERBOX_PATH,
    enable_coqui: bool = False,
    tts_model: str = "tts_models/en/ljspeech/tacotron2-DDC",
    enable_comfyui: bool = False,
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    use_refiner_workflow: bool = True,
    generate_subject_plates: bool = True,
    generate_graphic_plates: bool = True,
    enable_resize_visuals: bool = False,
    enable_chatterbox_tts: bool = False,
    chatterbox_reader_path: Path = DEFAULT_CHATTERBOX_READER_PATH,
    voice_ref: Path = DEFAULT_VOICE_REF,
    enable_sadtalker: bool = False,
    sadtalker_dir: Path = DEFAULT_SADTALKER_DIR,
    enable_assemble: bool = True,
    opening_sequence: Path = DEFAULT_OPENING_SEQUENCE,
    closing_sequence: Optional[Path] = DEFAULT_CLOSING_SEQUENCE,
) -> Path:
    """
    Execute the full QIN daily broadcast pipeline.

    Returns the path to the dated output directory.
    """
    today = datetime.now().strftime("%Y-%m-%d")
    output_dir = OUTPUTS_DIR / today
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Output directory: %s", output_dir)

    # Track per-scene assets
    scene_assets = {}

    # ---- Step 1: Fetch categorized news ----------------------------------
    logger.info("=== STEP 1: Categorized News Ingestion ===")
    fetcher = NewsFetcher(max_items_per_category=max_items_per_category)
    categorized_news = fetcher.fetch_all_categorized()

    total_items = sum(len(items) for items in categorized_news.values())
    if total_items < 5:
        logger.error(
            "Only fetched %d headline(s); need at least 5. Aborting.", total_items
        )
        sys.exit(1)

    logger.info("Fetched %d headlines across %d categories.",
               total_items, len(categorized_news))

    for category, items in categorized_news.items():
        logger.info("  %s: %d items", category, len(items))

    # ---- Step 2: Qyr Translation -----------------------------------------
    logger.info("=== STEP 2: Qyr Translation Engine (9-Scene) ===")
    translator = QyrTranslator(ollama_url=ollama_url, model=model)
    script: BroadcastScript = translator.translate_categorized(categorized_news)
    logger.info("Broadcast title: %s", script.broadcast_title)
    logger.info("Generated %d scenes", len(script.scenes))

    # Save script JSON.
    script_path = output_dir / "broadcast_script.json"
    with open(script_path, "w", encoding="utf-8") as fh:
        json.dump(script.to_dict(), fh, indent=2, ensure_ascii=False)
    logger.info("Script saved to %s", script_path)

    # Initialize scene assets tracking
    for scene in script.scenes:
        scene_assets[scene.scene_id] = {
            "dialogue_txt": None,
            "audio_wav": None,
            "graphic_plate": None,
            "sadtalker_mp4": None,
        }

    # ---- Step 2b: Script Editor ------------------------------------------
    if not skip_editor:
        logger.info("=== STEP 2b: Script Editor (Quality Pass) ===")
        editor = ScriptEditor(
            ollama_url=ollama_url,
            model=model,
            lore=translator.lore,
        )
        script, edit_count = editor.edit_script(script)
        if edit_count > 0:
            # Overwrite saved script with the edited version
            with open(script_path, "w", encoding="utf-8") as fh:
                json.dump(script.to_dict(), fh, indent=2, ensure_ascii=False)
            logger.info("Editor made %d change(s); script updated at %s", edit_count, script_path)
            print(f"\n  [Editor] {edit_count} change(s) applied and saved.")
        else:
            logger.info("Editor: no changes needed.")
            print("\n  [Editor] Script passed quality check — no changes.")
    else:
        logger.info("=== STEP 2b: Script Editor (SKIPPED) ===")

    # ---- Step 3: Visual Prompts ------------------------------------------
    logger.info("=== STEP 3: Visual Engineering ===")
    engineer = VisualEngineer()
    prompt_pairs = engineer.generate_prompts(script)
    prompts_path = engineer.save_prompts(prompt_pairs, output_dir)

    # ---- Step 4: ComfyUI Image Generation (per-scene) --------------------
    comfyui_result = None

    if enable_comfyui:
        logger.info("=== STEP 4: ComfyUI Image Generation (Per-Scene) ===")

        comfyui_config = ComfyUIConfig(
            api_url=comfyui_url,
            use_refiner_workflow=use_refiner_workflow,
            width=1344,
            height=768,   # 16:9 letterbox for OTS news graphic (SDXL native bucket)
            steps=25,
            cfg_scale=8.0,
        )

        generator = ComfyUIGenerator(
            config=comfyui_config,
            generate_subject_plates=generate_subject_plates,
            generate_graphic_plates=generate_graphic_plates,
        )

        if generator.is_available():
            # Validate checkpoints before starting generation.
            if not generator.validate_checkpoint():
                print(f"\n  [ComfyUI] ERROR: Required checkpoint(s) not found!")
                print("            Run with -v flag to see available checkpoints.")
                print("            Skipping image generation.\n")
            else:
                def progress_callback(scene_id: str, current: int, total: int):
                    print(f"  [{current}/{total}] Generating {scene_id}...")

                result = generator.generate_all(
                    script=script,
                    output_dir=output_dir,
                    progress_callback=progress_callback,
                    use_per_scene_dirs=True,  # Save to scenes/{id}/ directories
                )

                comfyui_result = result.to_dict()

                # Update scene assets tracking
                for img in result.images:
                    if img.scene_id in scene_assets:
                        if img.plate_type == "graphic":
                            scene_assets[img.scene_id]["graphic_plate"] = str(img.file_path)

                logger.info(
                    "ComfyUI generation complete: %d images in %.1f seconds",
                    result.images_generated,
                    result.total_time,
                )

                if result.errors:
                    for error in result.errors:
                        logger.warning("ComfyUI error: %s", error)

                print(f"\n  [ComfyUI] Generated {result.images_generated} images")
                print(f"            Time: {result.total_time:.1f} seconds")
                if result.errors:
                    print(f"            Errors: {len(result.errors)}")
        else:
            logger.warning(
                "ComfyUI not available at %s — skipping image generation",
                comfyui_url,
            )
            print(f"\n  [ComfyUI] Not available at {comfyui_url}")
        # Release ComfyUI GPU memory so SadTalker gets full VRAM
        logger.info("Releasing ComfyUI GPU memory...")
        generator.client.free_gpu_memory()
        print("  [ComfyUI] GPU memory released — VRAM free for SadTalker")
    else:
        logger.info("=== STEP 4: ComfyUI Image Generation (SKIPPED) ===")

    # ---- Step 4b: Resize ComfyUI Visuals to 1280x720 ---------------------
    if enable_resize_visuals:
        if enable_comfyui and comfyui_result:
            logger.info("=== STEP 4b: Letterbox Visuals to 1280x720 ===")
            resize_count = 0
            for scene in script.scenes:
                resized = resize_scene_graphic(scene.scene_id, output_dir)
                if resized:
                    resize_count += 1
                    if scene.scene_id in scene_assets:
                        scene_assets[scene.scene_id]["graphic_plate"] = str(resized)
            print(f"\n  [Resize] Letterboxed {resize_count} graphic plates to 1280x720")
        else:
            logger.info("=== STEP 4b: Resize Visuals (SKIPPED — ComfyUI not run) ===")

    # ---- Step 5: ChatterboxReader Export (per-scene) ---------------------
    chatterbox_stats = None

    if enable_chatterbox:
        logger.info("=== STEP 5: ChatterboxReader Export (Per-Scene) ===")
        config = ChatterboxExportConfig(
            chatterbox_reader_path=chatterbox_path,
            copy_to_examples=chatterbox_path.exists(),
        )
        exporter = ChatterboxExporter(config)

        # Export each scene individually
        scene_results = exporter.export_all_scenes(script, output_dir)

        # Update scene assets tracking
        for result in scene_results:
            if result.scene_id in scene_assets:
                scene_assets[result.scene_id]["dialogue_txt"] = str(result.dialogue_path)

        # Get stats for metadata.
        formatted_text = exporter.format_for_chatterbox(script)
        chatterbox_stats = exporter.get_stats(formatted_text)
        logger.info(
            "ChatterboxReader export: %d words, ~%.1f minutes estimated",
            chatterbox_stats["word_count"],
            chatterbox_stats["estimated_duration_minutes"],
        )

        print(f"\n  [ChatterboxReader] Exported {len(scene_results)} scene files")
        if config.copy_to_examples and chatterbox_path.exists():
            print(f"  [ChatterboxReader] Combined script copied to: {chatterbox_path / 'examples'}")
    else:
        logger.info("=== STEP 5: ChatterboxReader Export (SKIPPED) ===")

    # ---- Step 5b: ChatterboxReader TTS Audio (per-scene WAVs) ------------
    tts_wav_results = []

    if enable_chatterbox_tts:
        if enable_chatterbox and chatterbox_stats:
            logger.info("=== STEP 5b: ChatterboxReader TTS Synthesis ===")

            tts_wav_results = exporter.run_tts_all_scenes(
                scene_results=scene_results,
                output_dir=output_dir,
                chatterbox_reader_path=chatterbox_reader_path,
                voice_ref=voice_ref,
            )

            tts_success = sum(1 for r in tts_wav_results if r.success)
            print(f"\n  [ChatterboxTTS] {tts_success}/{len(tts_wav_results)} WAVs generated")

            for tts_result in tts_wav_results:
                if tts_result.success and tts_result.scene_id in scene_assets:
                    scene_assets[tts_result.scene_id]["audio_wav"] = str(tts_result.wav_path)
        else:
            logger.info("=== STEP 5b: ChatterboxTTS (SKIPPED — text export not run) ===")
    else:
        logger.info("=== STEP 5b: ChatterboxReader TTS (SKIPPED — use --chatterbox-tts) ===")

    # ---- Step 6: Coqui TTS Audio (per-scene) -----------------------------
    if enable_coqui:
        logger.info("=== STEP 6: Coqui TTS Audio (Per-Scene) ===")

        audio_count = 0
        for scene in script.scenes:
            audio_path = generate_scene_audio(scene, output_dir, tts_model)
            if audio_path:
                scene_assets[scene.scene_id]["audio_wav"] = str(audio_path)
                audio_count += 1

        print(f"\n  [Coqui TTS] Generated {audio_count} audio files")
    else:
        logger.info("=== STEP 6: Coqui TTS Audio (SKIPPED — use ChatterboxReader) ===")

    # ---- Step 6b: SadTalker Talking-Head Video (per-scene) ---------------
    if enable_sadtalker:
        logger.info("=== STEP 6b: SadTalker Talking-Head Generation ===")

        sadtalker_config = SadTalkerConfig(
            sadtalker_dir=sadtalker_dir,
            python_exe=sadtalker_dir / "venv" / "Scripts" / "python.exe",
            source_image=sadtalker_dir / "src" / "Anchor72.png",
            checkpoint_dir=sadtalker_dir / "checkpoints",
        )

        if not sadtalker_config.is_available():
            print("\n  [SadTalker] Not available — check paths in log above")
        else:
            runner = SadTalkerRunner(sadtalker_config)

            scene_wav_pairs = []
            for scene in script.scenes:
                wav_path = (
                    output_dir / "scenes" / scene.scene_id
                    / f"{scene.scene_id}_dialogue.wav"
                )
                if wav_path.exists():
                    scene_wav_pairs.append((scene.scene_id, wav_path))
                else:
                    logger.warning(
                        "No WAV for scene %s — skipping SadTalker for this scene",
                        scene.scene_id,
                    )

            if not scene_wav_pairs:
                print("\n  [SadTalker] No WAV files found — run with --chatterbox-tts first")
            else:
                # Run each scene as its own subprocess so:
                #   - Each gets fresh VRAM (no accumulation across 7 scenes)
                #   - Each has an independent 60-min timeout (vs one 110-min ceiling)
                #   - A slow scene doesn't eat the budget for remaining scenes
                #   - Already-done scenes are skipped on reruns
                runner.check_safetensors()
                st_results = []
                for scene_id, wav_path in scene_wav_pairs:
                    # Skip scenes already completed (resilience on reruns / partial failures)
                    canonical = output_dir / "sadtalker" / scene_id / f"{scene_id}_anchor.mp4"
                    if canonical.exists() and canonical.stat().st_size > 1_000_000:
                        print(f"  [SadTalker] {scene_id}: already done — skipping")
                        st_results.append(SadTalkerResult(
                            scene_id=scene_id,
                            success=True,
                            output_mp4=canonical,
                            duration_seconds=0.0,
                        ))
                        continue
                    result = runner.run_scene(
                        scene_id=scene_id,
                        audio_path=wav_path,
                        output_dir=output_dir,
                    )
                    st_results.append(result)
                    if result.success:
                        print(
                            f"  [SadTalker] {scene_id}: done in "
                            f"{result.duration_seconds:.0f}s -> {result.output_mp4.name}"
                        )
                    else:
                        print(f"  [SadTalker] {scene_id}: FAILED — {result.error}")

                st_success = sum(1 for r in st_results if r.success)
                print(f"\n  [SadTalker] {st_success}/{len(st_results)} anchor videos generated")

                # Copy all MP4s into a flat folder for easy import into Kdenlive
                flat_dir = output_dir / "sadtalker" / "final"
                flat_dir.mkdir(parents=True, exist_ok=True)

                for st_result in st_results:
                    if st_result.success and st_result.scene_id in scene_assets:
                        scene_assets[st_result.scene_id]["sadtalker_mp4"] = str(
                            st_result.output_mp4
                        )
                        dest = flat_dir / st_result.output_mp4.name
                        shutil.copy2(str(st_result.output_mp4), str(dest))

                print(f"  [SadTalker] Flat copies → {flat_dir}")

                # ---- Step 8: Final Broadcast Assembly ----------------------------
                if enable_assemble:
                    logger.info("=== STEP 8: Final Broadcast Assembly (FFmpeg) ===")
                    _backdrop = PROJECT_ROOT / "backdrop.png"
                    assembler = VideoAssembler(
                        opening_sequence=opening_sequence,
                        closing_sequence=closing_sequence,
                        output_dir=output_dir,
                        backdrop_image=_backdrop if _backdrop.exists() else None,
                    )
                    final_mp4 = assembler.assemble()
                    if final_mp4:
                        scene_assets["_broadcast_final"] = str(final_mp4)
                else:
                    logger.info("=== STEP 8: Final Broadcast Assembly (SKIPPED — use --no-assemble to suppress) ===")
    else:
        logger.info("=== STEP 6b: SadTalker (SKIPPED — use --sadtalker) ===")

    # ---- Step 7: Metadata ------------------------------------------------
    logger.info("=== STEP 7: Writing Metadata ===")
    artefacts = {
        "script": script_path,
        "comfyui_prompts": prompts_path,
    }
    write_metadata(
        output_dir, script, artefacts,
        chatterbox_stats, comfyui_result, scene_assets
    )

    # ---- Done ------------------------------------------------------------
    logger.info("Pipeline complete. All artefacts in: %s", output_dir)
    print(f"\n{'='*60}")
    print(f"  THE ENTROPY STREAM — {script.broadcast_title}")
    print(f"{'='*60}")
    for scene in script.scenes:
        print(f"\n[{scene.scene_id}] {scene.scene_title}")
        dialogue_preview = scene.anchor_dialogue[:150]
        if len(scene.anchor_dialogue) > 150:
            dialogue_preview += "..."
        print(f"  {dialogue_preview}")
    print(f"\n{'='*60}")
    print(f"  Output directory: {output_dir}")
    print(f"  Scenes generated: {len(script.scenes)}")
    if chatterbox_stats:
        print(f"  Estimated duration: ~{chatterbox_stats['estimated_duration_minutes']} minutes")
    if comfyui_result:
        print(f"  Images generated: {comfyui_result['images_generated']}")
    final_mp4 = output_dir / "broadcast_final.mp4"
    if final_mp4.exists():
        size_mb = final_mp4.stat().st_size / (1024 * 1024)
        print(f"  Broadcast MP4:    {final_mp4.name} ({size_mb:.1f} MB)")
    if comfyui_result:
        print(f"  Images generated: {comfyui_result['images_generated']}")
    print(f"{'='*60}")
    print("\n  NEXT STEPS:")
    if final_mp4.exists():
        print(f"    1. Final broadcast ready: {final_mp4}")
    else:
        print(f"    1. Scene assets in: {output_dir / 'scenes'}")
        print("       Run with --sadtalker to generate videos, then assembly runs automatically.")
    if enable_chatterbox:
        print("    2. Load individual scene dialogues in ChatterboxReader")
    if enable_comfyui and comfyui_result and comfyui_result['images_generated'] > 0:
        print("    3. Per-scene images ready for video composition")
    print(f"{'='*60}\n")

    return output_dir


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="QIN Pipeline V2 — The Qyr Interstellar Network 9-scene broadcast generator."
    )
    parser.add_argument(
        "--model",
        default="llama3.1",
        help="Ollama model name (default: llama3.1).",
    )
    parser.add_argument(
        "--ollama-url",
        default="http://localhost:11434",
        help="Base URL for the Ollama API (default: http://localhost:11434).",
    )
    parser.add_argument(
        "--items-per-category",
        type=int,
        default=3,
        help="Max news items to fetch per category (default: 3).",
    )

    # ChatterboxReader options.
    parser.add_argument(
        "--no-chatterbox",
        action="store_true",
        help="Skip ChatterboxReader export.",
    )
    parser.add_argument(
        "--chatterbox-path",
        type=Path,
        default=DEFAULT_CHATTERBOX_PATH,
        help=f"Path to ChatterboxReader (default: {DEFAULT_CHATTERBOX_PATH}).",
    )

    # ComfyUI options.
    parser.add_argument(
        "--comfyui",
        action="store_true",
        help="Generate images via local ComfyUI instance.",
    )
    parser.add_argument(
        "--comfyui-url",
        default=DEFAULT_COMFYUI_URL,
        help=f"ComfyUI API URL (default: {DEFAULT_COMFYUI_URL}).",
    )
    parser.add_argument(
        "--no-refiner",
        action="store_true",
        help="Use simple SDXL workflow instead of SDXL+Refiner.",
    )
    parser.add_argument(
        "--subject-plates-only",
        action="store_true",
        help="Only generate subject plates (Anchor-Unit 72), skip graphics.",
    )
    parser.add_argument(
        "--graphic-plates-only",
        action="store_true",
        help="Only generate graphic plates, skip subject images.",
    )

    # Coqui TTS options (fallback).
    parser.add_argument(
        "--coqui-tts",
        action="store_true",
        help="Generate per-scene audio via Coqui TTS.",
    )
    parser.add_argument(
        "--tts-model",
        default="tts_models/en/ljspeech/tacotron2-DDC",
        help="Coqui TTS model identifier (only used with --coqui-tts).",
    )

    # Script editor options.
    parser.add_argument(
        "--skip-editor",
        action="store_true",
        help="Skip the post-translation script editor (quality pass).",
    )

    # Visual resize options.
    parser.add_argument(
        "--resize-visuals",
        action="store_true",
        help="Scale ComfyUI 1344x768 images to 1280x720 HD (16:9).",
    )

    # ChatterboxReader TTS generation options.
    parser.add_argument(
        "--chatterbox-tts",
        action="store_true",
        help="Run ChatterboxReader TTS to generate per-scene WAV files.",
    )
    parser.add_argument(
        "--chatterbox-reader-path",
        type=Path,
        default=DEFAULT_CHATTERBOX_READER_PATH,
        help=f"Path to ChatterboxReader (default: {DEFAULT_CHATTERBOX_READER_PATH}).",
    )
    parser.add_argument(
        "--voice-ref",
        type=Path,
        default=DEFAULT_VOICE_REF,
        help="Path to narrator reference WAV for voice cloning.",
    )

    # SadTalker options.
    parser.add_argument(
        "--sadtalker",
        action="store_true",
        help="Generate per-scene talking-head anchor videos via SadTalker.",
    )
    parser.add_argument(
        "--sadtalker-dir",
        type=Path,
        default=DEFAULT_SADTALKER_DIR,
        help=f"Path to SadTalker installation (default: {DEFAULT_SADTALKER_DIR}).",
    )

    # Final broadcast assembly options.
    parser.add_argument(
        "--no-assemble",
        action="store_true",
        help=(
            "Skip final broadcast assembly (FFmpeg concatenation). "
            "Assembly normally runs automatically after SadTalker."
        ),
    )
    parser.add_argument(
        "--opening-sequence",
        type=Path,
        default=DEFAULT_OPENING_SEQUENCE,
        help=(
            f"Path to the broadcast opening sequence MP4 "
            f"(default: {DEFAULT_OPENING_SEQUENCE})."
        ),
    )
    parser.add_argument(
        "--closing-sequence",
        type=Path,
        default=DEFAULT_CLOSING_SEQUENCE,
        help=(
            f"Path to the broadcast closing sequence MP4 appended after all scenes "
            f"(default: {DEFAULT_CLOSING_SEQUENCE}). "
            f"Pass an empty string to disable."
        ),
    )

    # Assemble-only mode — skip the full pipeline, just composite + assemble.
    parser.add_argument(
        "--assemble-only",
        action="store_true",
        help=(
            "Skip the full pipeline and run ONLY OTS graphic-plate compositing + "
            "final broadcast assembly on an existing output directory. "
            "Requires --output-dir."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help=(
            "Path to an existing pipeline output directory to (re-)assemble. "
            "Required with --assemble-only. "
            "Example: outputs/2026-02-22"
        ),
    )

    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug-level logging.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s | %(name)-20s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    )

    # ------------------------------------------------------------------
    # Assemble-only mode: skip full pipeline, just composite + concat.
    # ------------------------------------------------------------------
    if args.assemble_only:
        if not args.output_dir:
            print(
                "ERROR: --assemble-only requires --output-dir.\n"
                "  Example: python main.py --assemble-only --output-dir outputs/2026-02-22"
            )
            sys.exit(1)

        output_dir = args.output_dir.resolve()
        if not output_dir.exists():
            print(f"ERROR: Output directory not found: {output_dir}")
            sys.exit(1)

        print(f"\n  [Assemble-Only] Target: {output_dir}")
        _backdrop = PROJECT_ROOT / "backdrop.png"
        assembler = VideoAssembler(
            opening_sequence=args.opening_sequence,
            closing_sequence=args.closing_sequence or None,
            output_dir=output_dir,
            backdrop_image=_backdrop if _backdrop.exists() else None,
        )
        final_mp4 = assembler.assemble()
        if final_mp4 and final_mp4.exists():
            size_mb = final_mp4.stat().st_size / (1024 * 1024)
            print(f"\n  [Assemble-Only] ✓ {final_mp4.name} ({size_mb:.1f} MB)")
            print(f"  [Assemble-Only]   {final_mp4}")
        else:
            print("\n  [Assemble-Only] Assembly did not produce a final MP4 — check logs above.")
            sys.exit(1)
        return

    # Determine plate generation flags.
    generate_subject = True
    generate_graphic = True
    if args.subject_plates_only:
        generate_graphic = False
    if args.graphic_plates_only:
        generate_subject = False

    run_pipeline(
        model=args.model,
        ollama_url=args.ollama_url,
        max_items_per_category=args.items_per_category,
        skip_editor=args.skip_editor,
        enable_chatterbox=not args.no_chatterbox,
        chatterbox_path=args.chatterbox_path,
        enable_coqui=args.coqui_tts,
        tts_model=args.tts_model,
        enable_comfyui=args.comfyui,
        comfyui_url=args.comfyui_url,
        use_refiner_workflow=not args.no_refiner,
        generate_subject_plates=generate_subject,
        generate_graphic_plates=generate_graphic,
        enable_resize_visuals=args.resize_visuals,
        enable_chatterbox_tts=args.chatterbox_tts,
        chatterbox_reader_path=args.chatterbox_reader_path,
        voice_ref=args.voice_ref,
        enable_sadtalker=args.sadtalker,
        sadtalker_dir=args.sadtalker_dir,
        enable_assemble=not args.no_assemble,
        opening_sequence=args.opening_sequence,
        closing_sequence=args.closing_sequence or None,
    )


if __name__ == "__main__":
    main()
