"""
ChatterboxReader Export Module for The Qyr Interstellar Network.

Generates TTS-optimized text files formatted for ChatterboxReader,
with pacing cues, scene markers, and Anchor-Unit 72's vocal style.

V2 Enhancement: Per-scene export for individual TTS files.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .qyr_translator import BroadcastScript, Scene

logger = logging.getLogger(__name__)

# Default ChatterboxReader location (legacy copy-to-examples path).
DEFAULT_CHATTERBOX_PATH = Path(r"E:\AI\ChatterboxReader")

# ChatterboxReader TTS generation paths and preset.
DEFAULT_CHATTERBOX_READER_PATH = Path(r"E:\AI\chatterboxreader")
DEFAULT_VOICE_REF = Path(
    r"C:\Users\rescu\OneDrive\Documents\Sound recordings\my_narrator.wav"
)
# "Audiobook - High Quality" preset
TTS_PRESET = {
    "temperature": 0.7,
    "top_p": 0.95,
    "top_k": 1000,
    "repetition_penalty": 1.3,
    "norm_loudness": True,
}


@dataclass
class ChatterboxExportConfig:
    """Configuration for ChatterboxReader export."""

    # Path to ChatterboxReader installation.
    chatterbox_reader_path: Path = DEFAULT_CHATTERBOX_PATH

    # Insert pause markers between scenes (ChatterboxReader respects paragraph breaks).
    insert_scene_breaks: bool = True

    # Add vocal direction hints (e.g., "[deadpan]", "[dry]") — stripped before TTS.
    include_vocal_hints: bool = False

    # Copy output to ChatterboxReader's examples folder for easy loading.
    copy_to_examples: bool = True

    # Filename template (date will be inserted).
    filename_template: str = "qin_entropy_stream_{date}.txt"


@dataclass
class SceneExportResult:
    """Result of exporting a single scene."""

    scene_id: str
    dialogue_path: Path
    word_count: int
    estimated_duration_seconds: float


@dataclass
class TTSResult:
    """Result of TTS synthesis for a single scene."""

    scene_id: str
    wav_path: Optional[Path]
    success: bool
    duration_seconds: float
    error: Optional[str] = None


class ChatterboxExporter:
    """
    Formats BroadcastScript dialogue for optimal Chatterbox TTS synthesis.

    Optimizations:
    - Normalizes punctuation for natural TTS pacing.
    - Inserts paragraph breaks between scenes (creates natural pauses).
    - Expands abbreviations that TTS might mispronounce.
    - Removes or converts symbols that cause TTS artifacts.
    """

    # Abbreviation expansions for cleaner TTS output.
    EXPANSIONS = {
        r"\bQIN\b": "Q.I.N.",
        r"\bAI\b": "A.I.",
        r"\bUI\b": "U.I.",
        r"\bAPI\b": "A.P.I.",
        r"\bCPU\b": "C.P.U.",
        r"\bGPU\b": "G.P.U.",
        r"\bUSA\b": "U.S.A.",
        r"\bUK\b": "U.K.",
        r"\bEU\b": "E.U.",
        r"\bUN\b": "U.N.",
        r"\bNASA\b": "NASA",  # Keep as-is, widely recognized.
        r"\bDNA\b": "D.N.A.",
        r"\bRNA\b": "R.N.A.",
        r"Sector 7G": "Sector Seven G",
    }

    # Symbols to strip or replace.
    SYMBOL_REPLACEMENTS = {
        "—": ", ",       # Em dash → comma pause.
        "–": ", ",       # En dash → comma pause.
        "…": ".",        # Ellipsis → period.
        """: '"',
        """: '"',
        "'": "'",
        "'": "'",
        "*": "",         # Remove asterisks (markdown emphasis).
        "_": "",         # Remove underscores.
        "#": "",         # Remove hash symbols.
        "[": "",         # Remove brackets (stage directions if included).
        "]": "",
    }

    def __init__(self, config: Optional[ChatterboxExportConfig] = None):
        self.config = config or ChatterboxExportConfig()

    # ------------------------------------------------------------------
    # Text Processing
    # ------------------------------------------------------------------

    def _expand_abbreviations(self, text: str) -> str:
        """Expand abbreviations for cleaner TTS pronunciation."""
        for pattern, replacement in self.EXPANSIONS.items():
            text = re.sub(pattern, replacement, text)
        return text

    def _normalize_symbols(self, text: str) -> str:
        """Replace or remove symbols that cause TTS artifacts."""
        for symbol, replacement in self.SYMBOL_REPLACEMENTS.items():
            text = text.replace(symbol, replacement)
        return text

    def _normalize_whitespace(self, text: str) -> str:
        """Collapse excessive whitespace while preserving paragraph breaks."""
        # Normalize line endings.
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        # Collapse multiple spaces.
        text = re.sub(r"[ \t]+", " ", text)
        # Collapse 3+ newlines to exactly 2 (paragraph break).
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def _add_pacing(self, text: str) -> str:
        """
        Add subtle pacing cues for more natural speech.

        - Ensures sentences end with proper punctuation.
        - Adds commas before conjunctions in long sentences.
        """
        # Ensure all sentences end with punctuation.
        text = re.sub(r"([a-zA-Z])\s*\n", r"\1.\n", text)

        # Add comma before "and", "but", "or" in sentences > 80 chars.
        def add_conjunction_comma(match):
            sentence = match.group(0)
            if len(sentence) > 80:
                sentence = re.sub(r"\s+(and|but|or)\s+", r", \1 ", sentence)
            return sentence

        text = re.sub(r"[^.!?]+[.!?]", add_conjunction_comma, text)
        return text

    def _format_scene(self, scene: Scene, include_header: bool = True) -> str:
        """
        Format a single scene's dialogue for TTS.

        Args:
            scene: The Scene object.
            include_header: Whether to include a scene header comment.

        Returns:
            Formatted dialogue text.
        """
        lines = []

        if include_header and self.config.insert_scene_breaks:
            # Scene header as a brief spoken intro (optional).
            # We keep it subtle so it doesn't interrupt flow.
            pass  # Removed headers for cleaner audio.

        dialogue = scene.anchor_dialogue.strip()

        # Apply all text normalizations.
        dialogue = self._expand_abbreviations(dialogue)
        dialogue = self._normalize_symbols(dialogue)
        dialogue = self._add_pacing(dialogue)
        dialogue = self._normalize_whitespace(dialogue)

        lines.append(dialogue)
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Per-Scene Export Methods (V2)
    # ------------------------------------------------------------------

    def export_scene(
        self,
        scene: Scene,
        output_dir: Path,
    ) -> SceneExportResult:
        """
        Export a single scene's dialogue to its own file.

        Creates: {output_dir}/scenes/{scene_id}/{scene_id}_dialogue.txt

        Args:
            scene: The Scene object to export.
            output_dir: Base output directory.

        Returns:
            SceneExportResult with path and stats.
        """
        # Create scene-specific directory
        scene_dir = output_dir / "scenes" / scene.scene_id
        scene_dir.mkdir(parents=True, exist_ok=True)

        # Format the dialogue
        formatted = self._format_scene(scene, include_header=False)

        # Write to file
        filepath = scene_dir / f"{scene.scene_id}_dialogue.txt"
        filepath.write_text(formatted, encoding="utf-8")

        # Calculate stats
        word_count = len(formatted.split())
        estimated_duration = (word_count / 150) * 60  # ~150 words/minute

        logger.info("Exported scene %s dialogue to %s (%d words)",
                   scene.scene_id, filepath, word_count)

        return SceneExportResult(
            scene_id=scene.scene_id,
            dialogue_path=filepath,
            word_count=word_count,
            estimated_duration_seconds=estimated_duration,
        )

    def export_all_scenes(
        self,
        script: BroadcastScript,
        output_dir: Path,
    ) -> List[SceneExportResult]:
        """
        Export each scene to its own file, plus a combined version.

        Creates:
        - {output_dir}/scenes/{scene_id}/{scene_id}_dialogue.txt (per scene)
        - {output_dir}/combined/full_broadcast_dialogue.txt (combined)

        Args:
            script: The BroadcastScript to export.
            output_dir: Base output directory.

        Returns:
            List of SceneExportResult objects.
        """
        results: List[SceneExportResult] = []

        # Export each scene individually
        for scene in script.scenes:
            result = self.export_scene(scene, output_dir)
            results.append(result)

        # Also export combined version
        combined_dir = output_dir / "combined"
        combined_dir.mkdir(parents=True, exist_ok=True)

        combined_text = self.format_for_chatterbox(script)
        combined_path = combined_dir / "full_broadcast_dialogue.txt"
        combined_path.write_text(combined_text, encoding="utf-8")

        logger.info("Exported combined dialogue to %s", combined_path)

        # Copy to ChatterboxReader examples if configured
        if self.config.copy_to_examples:
            examples_dir = self.config.chatterbox_reader_path / "examples"
            if examples_dir.exists():
                today = datetime.now().strftime("%Y-%m-%d")
                dest_filename = self.config.filename_template.format(date=today)
                dest_path = examples_dir / dest_filename
                shutil.copy2(combined_path, dest_path)
                logger.info("Copied to ChatterboxReader: %s", dest_path)

        return results

    # ------------------------------------------------------------------
    # ChatterboxReader TTS Audio Generation (V2)
    # ------------------------------------------------------------------

    def run_tts_for_scene(
        self,
        scene_id: str,
        dialogue_txt: Path,
        output_dir: Path,
        chatterbox_reader_path: Path = DEFAULT_CHATTERBOX_READER_PATH,
        voice_ref: Path = DEFAULT_VOICE_REF,
        tts_params: dict = None,
    ) -> TTSResult:
        """
        Synthesize a scene's dialogue WAV using ChatterboxReader TTS.

        Runs a subprocess using the current Python interpreter (same
        environment as QIN) with a thin inline script that imports
        ChatterboxReader's TTSEngine, applies the Audiobook-HQ preset
        and voice reference, then saves the WAV to:
          {output_dir}/scenes/{scene_id}/{scene_id}_dialogue.wav

        Args:
            scene_id: Scene identifier for logging.
            dialogue_txt: Path to the pre-written .txt file.
            output_dir: Base run output directory.
            chatterbox_reader_path: Root of ChatterboxReader install.
            voice_ref: Path to narrator reference WAV for cloning.
            tts_params: Generation parameters (defaults to TTS_PRESET).

        Returns:
            TTSResult with success flag and wav_path.
        """
        if tts_params is None:
            tts_params = TTS_PRESET.copy()

        start = time.time()
        wav_out = output_dir / "scenes" / scene_id / f"{scene_id}_dialogue.wav"
        wav_out.parent.mkdir(parents=True, exist_ok=True)

        # Inline script run as subprocess — avoids importing heavy GPU deps
        # into the main process while allowing full parameter control.
        helper_script = r"""
import sys, os, json

chatterbox_reader = os.environ["QIN_CBR_PATH"]
chatterbox_model  = r"E:\AI\Chatterbox\chatterbox\src"
for p in [chatterbox_reader, chatterbox_model]:
    if p not in sys.path:
        sys.path.insert(0, p)

from src.core import TextProcessor, TTSEngine, AudioManager

params     = json.loads(os.environ["QIN_TTS_PARAMS"])
voice_ref  = os.environ.get("QIN_VOICE_REF", "")
txt_path   = os.environ["QIN_DIALOGUE_TXT"]
wav_path   = os.environ["QIN_WAV_OUT"]

tp = TextProcessor()
te = TTSEngine()
am = AudioManager()

print("Loading TTS model...")
te.load_model()
te.set_voice(voice_ref if voice_ref else None)
te.set_parameters(**params)

text   = tp.load_file(txt_path)
chunks = tp.split_into_chunks(text)
print(f"Generating {len(chunks)} chunk(s)...")
audios = te.generate_batch(chunks, progress_callback=lambda c, t: print(f"  chunk {c}/{t}"))
audio  = am.concatenate_chunks(audios)
am.save_wav(audio, wav_path, te.sample_rate)
print(f"TTS_OK: {wav_path}")
"""

        env = os.environ.copy()
        env["QIN_CBR_PATH"]      = str(chatterbox_reader_path)
        env["QIN_TTS_PARAMS"]    = json.dumps(tts_params)
        env["QIN_VOICE_REF"]     = str(voice_ref) if (voice_ref and voice_ref.exists()) else ""
        env["QIN_DIALOGUE_TXT"]  = str(dialogue_txt)
        env["QIN_WAV_OUT"]       = str(wav_out)

        if env["QIN_VOICE_REF"] == "" and voice_ref:
            logger.warning("Voice ref not found: %s — TTS will use default voice.", voice_ref)

        try:
            proc = subprocess.run(
                [sys.executable, "-c", helper_script],
                capture_output=True,
                text=True,
                timeout=600,
                env=env,
            )

            duration = time.time() - start

            if proc.returncode != 0:
                logger.error(
                    "TTS subprocess failed for %s (exit %d):\n%s",
                    scene_id, proc.returncode, proc.stderr[-2000:],
                )
                return TTSResult(
                    scene_id=scene_id,
                    wav_path=None,
                    success=False,
                    duration_seconds=duration,
                    error=f"Exit {proc.returncode}: {proc.stderr[-500:]}",
                )

            if not wav_out.exists():
                return TTSResult(
                    scene_id=scene_id,
                    wav_path=None,
                    success=False,
                    duration_seconds=duration,
                    error="Subprocess exited 0 but WAV not found",
                )

            logger.info("TTS complete for %s: %s (%.1fs)", scene_id, wav_out.name, duration)
            return TTSResult(
                scene_id=scene_id,
                wav_path=wav_out,
                success=True,
                duration_seconds=duration,
            )

        except subprocess.TimeoutExpired:
            duration = time.time() - start
            logger.error("TTS timed out for %s after 600s", scene_id)
            return TTSResult(
                scene_id=scene_id,
                wav_path=None,
                success=False,
                duration_seconds=duration,
                error="Timeout after 600s",
            )
        except Exception as exc:
            duration = time.time() - start
            logger.exception("Unexpected TTS error for scene %s", scene_id)
            return TTSResult(
                scene_id=scene_id,
                wav_path=None,
                success=False,
                duration_seconds=duration,
                error=str(exc),
            )

    def run_tts_all_scenes(
        self,
        scene_results: List[SceneExportResult],
        output_dir: Path,
        chatterbox_reader_path: Path = DEFAULT_CHATTERBOX_READER_PATH,
        voice_ref: Path = DEFAULT_VOICE_REF,
        tts_params: dict = None,
    ) -> List[TTSResult]:
        """
        Run TTS synthesis for all exported scenes sequentially.

        Args:
            scene_results: List of SceneExportResult from export_all_scenes().
            output_dir: Base run output directory.
            chatterbox_reader_path: Root of ChatterboxReader install.
            voice_ref: Path to narrator reference WAV.
            tts_params: Generation parameters (defaults to TTS_PRESET).

        Returns:
            List of TTSResult objects.
        """
        if tts_params is None:
            tts_params = TTS_PRESET.copy()

        results = []
        total = len(scene_results)

        for idx, export_result in enumerate(scene_results, 1):
            scene_id = export_result.scene_id
            print(f"  [{idx}/{total}] ChatterboxTTS: {scene_id} ...")

            result = self.run_tts_for_scene(
                scene_id=scene_id,
                dialogue_txt=export_result.dialogue_path,
                output_dir=output_dir,
                chatterbox_reader_path=chatterbox_reader_path,
                voice_ref=voice_ref,
                tts_params=tts_params,
            )
            results.append(result)

            if result.success:
                print(f"    -> {result.wav_path.name} ({result.duration_seconds:.1f}s)")
            else:
                print(f"    -> FAILED: {result.error}")

        return results

    # ------------------------------------------------------------------
    # Legacy Export Methods
    # ------------------------------------------------------------------

    def format_for_chatterbox(self, script: BroadcastScript) -> str:
        """
        Convert a BroadcastScript into a single TTS-optimized text block.

        Scenes are separated by double newlines, which ChatterboxReader
        interprets as natural pauses during synthesis.

        Args:
            script: The BroadcastScript to format.

        Returns:
            Formatted text string ready for ChatterboxReader.
        """
        formatted_scenes = []

        for scene in script.scenes:
            formatted = self._format_scene(scene)
            if formatted:
                formatted_scenes.append(formatted)

        # Join with double newlines for paragraph-break pacing.
        full_text = "\n\n".join(formatted_scenes)

        # Final cleanup pass.
        full_text = self._normalize_whitespace(full_text)

        return full_text

    def export(
        self,
        script: BroadcastScript,
        output_dir: Path,
    ) -> Path:
        """
        Export the broadcast script to a ChatterboxReader-compatible file.

        Creates:
        - {output_dir}/anchor_dialogue_chatterbox.txt — the TTS-ready script.
        - Optionally copies to ChatterboxReader/examples/ for easy loading.

        Args:
            script: The BroadcastScript to export.
            output_dir: Directory to write the file.

        Returns:
            Path to the exported file.
        """
        output_dir.mkdir(parents=True, exist_ok=True)

        # Generate formatted text.
        formatted_text = self.format_for_chatterbox(script)

        # Write to QIN output directory.
        today = datetime.now().strftime("%Y-%m-%d")
        filename = self.config.filename_template.format(date=today)
        qin_output_path = output_dir / "anchor_dialogue_chatterbox.txt"

        qin_output_path.write_text(formatted_text, encoding="utf-8")
        logger.info("Exported Chatterbox script to: %s", qin_output_path)

        # Optionally copy to ChatterboxReader examples.
        if self.config.copy_to_examples:
            examples_dir = self.config.chatterbox_reader_path / "examples"
            if examples_dir.exists():
                dest_path = examples_dir / filename
                shutil.copy2(qin_output_path, dest_path)
                logger.info("Copied to ChatterboxReader: %s", dest_path)
            else:
                logger.warning(
                    "ChatterboxReader examples directory not found: %s",
                    examples_dir,
                )

        return qin_output_path

    def get_stats(self, text: str) -> dict:
        """
        Return statistics about the formatted text.

        Useful for estimating ChatterboxReader processing time.
        """
        words = len(text.split())
        chars = len(text)
        sentences = len(re.findall(r"[.!?]+", text))
        paragraphs = len(text.split("\n\n"))

        # Rough estimate: Chatterbox generates ~150 words/minute.
        estimated_duration_sec = (words / 150) * 60

        return {
            "word_count": words,
            "character_count": chars,
            "sentence_count": sentences,
            "paragraph_count": paragraphs,
            "estimated_duration_seconds": round(estimated_duration_sec, 1),
            "estimated_duration_minutes": round(estimated_duration_sec / 60, 2),
        }
