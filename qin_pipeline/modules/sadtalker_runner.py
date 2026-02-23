"""
sadtalker_runner.py — SadTalker integration for QIN pipeline.

KEY ARCHITECTURE: All scenes are processed in a SINGLE subprocess call
via sadtalker_batch_wrapper.py. SadTalker's ~3.3 GB of models load ONCE
and are reused across all 7 scenes.

Prior timing data from batch_20260206_145037:
  - ~3 min/scene with GFPGAN on 1344x768 image
  - Cold model load: ~2 min (first scene only)
  - Expected 7-scene total: ~25 min (vs. 7 x 10 min = 70 min if called per-scene)

SadTalker output behavior (confirmed in inference.py lines 80-94):
  - Creates working dir: {result_dir}/{timestamp}/
  - Moves final MP4 to:  {result_dir}/{timestamp}.mp4  (NOT inside subdir)
  - Deletes working dir  (shutil.rmtree) when not using --verbose
  The runner globs result_dir/*.mp4 after batch completes and
  renames each to {SCENE_ID}_anchor.mp4.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)

DEFAULT_SADTALKER_DIR = Path(r"E:\AI\sadtalker\SadTalker")
DEFAULT_SADTALKER_PYTHON = DEFAULT_SADTALKER_DIR / "venv" / "Scripts" / "python.exe"
DEFAULT_ANCHOR_IMAGE = DEFAULT_SADTALKER_DIR / "src" / "Anchor72.png"
DEFAULT_CHECKPOINT_DIR = DEFAULT_SADTALKER_DIR / "checkpoints"

# Batch wrapper script (located alongside this module)
BATCH_WRAPPER = Path(__file__).resolve().parent / "sadtalker_batch_wrapper.py"

# Timeout budget:
#   Per-scene subprocess: ~30s model load (safetensors) + render time
#   Observed worst case: US_NEWS took 32.6 min — set to 60 min for 2x headroom.
#   Each scene runs as its own subprocess with this independent timeout;
#   a slow scene no longer eats the budget for remaining scenes.
BATCH_OVERHEAD_SECONDS = 300          # kept for run_all() fallback only
PER_SCENE_TIMEOUT_SECONDS = 3600      # 60 min — 2x worst observed (32.6 min)

# Newscast anchor: still pose, full-image preprocess, no GFPGAN enhancer.
# GFPGAN is intentionally disabled: it re-loads ~700 MB of model weights from
# disk on EVERY scene.  By scene 4, VRAM is fragmented enough that GFPGAN
# takes 10+ min per scene (vs <2 min when VRAM is fresh), consuming the entire
# timeout budget before FLUFF and OUTRO can run.  The _full.mp4 produced by
# preprocess='full' is already the pasted-back high-quality output; GFPGAN adds
# face super-resolution that is imperceptible at the 256px render size.
DEFAULT_FLAGS = [
    "--still",
    "--preprocess", "full",
    "--size", "256",
]


class SadTalkerConfig:
    """Configuration for SadTalker integration."""

    def __init__(
        self,
        sadtalker_dir: Path = DEFAULT_SADTALKER_DIR,
        python_exe: Path = DEFAULT_SADTALKER_PYTHON,
        source_image: Path = DEFAULT_ANCHOR_IMAGE,
        checkpoint_dir: Path = DEFAULT_CHECKPOINT_DIR,
        extra_flags: Optional[List[str]] = None,
    ):
        self.sadtalker_dir = sadtalker_dir
        self.python_exe = python_exe
        self.source_image = source_image
        self.checkpoint_dir = checkpoint_dir
        self.extra_flags = extra_flags if extra_flags is not None else DEFAULT_FLAGS[:]

    @property
    def inference_script(self) -> Path:
        return self.sadtalker_dir / "inference.py"

    def is_available(self) -> bool:
        """Return True if all required SadTalker paths exist."""
        checks = [
            (self.python_exe, "SadTalker venv Python"),
            (self.inference_script, "inference.py"),
            (self.source_image, "Anchor72.png"),
            (self.checkpoint_dir, "checkpoints directory"),
        ]
        ok = True
        for path, label in checks:
            if not path.exists():
                logger.warning("SadTalker unavailable — missing %s: %s", label, path)
                ok = False
        return ok

    def parse_flags(self) -> dict:
        """Parse extra_flags list into a named-param dict."""
        params = {
            "still": False,
            "preprocess": "full",
            "enhancer": "gfpgan",
            "size": "256",
        }
        flags = self.extra_flags[:]
        i = 0
        while i < len(flags):
            if flags[i] == "--still":
                params["still"] = True
                i += 1
            elif flags[i] in ("--preprocess", "--enhancer", "--size") and i + 1 < len(flags):
                key = flags[i].lstrip("-")
                params[key] = flags[i + 1]
                i += 2
            else:
                i += 1
        return params


class SadTalkerResult:
    """Result from a single SadTalker scene run."""

    def __init__(
        self,
        scene_id: str,
        success: bool,
        output_mp4: Optional[Path],
        duration_seconds: float,
        error: Optional[str] = None,
    ):
        self.scene_id = scene_id
        self.success = success
        self.output_mp4 = output_mp4
        self.duration_seconds = duration_seconds
        self.error = error


class SadTalkerRunner:
    """
    Runs SadTalker for all scenes in ONE subprocess (models load once).

    Uses sadtalker_batch_wrapper.py which is copied into SadTalker's
    directory, run with SadTalker's venv Python, and removed after use.
    """

    def __init__(self, config: Optional[SadTalkerConfig] = None):
        self.config = config or SadTalkerConfig()

    # ------------------------------------------------------------------
    # Safetensors checkpoint advisory
    # ------------------------------------------------------------------

    def check_safetensors(self) -> bool:
        """
        Warn if the fast safetensors checkpoint is missing.
        Returns True if safetensors is present (fast load path active).
        """
        params = self.config.parse_flags()
        size = params.get("size", "256")
        safetensor_path = self.config.checkpoint_dir / f"SadTalker_V0.0.2_{size}.safetensors"

        if safetensor_path.exists():
            logger.info("Safetensors checkpoint found (%s) — fast load active.", safetensor_path.name)
            return True

        logger.warning(
            "Safetensors checkpoint NOT found: %s\n"
            "  Running with 5 separate .pth files (~3.3 GB total — slow load).\n"
            "  Download: https://huggingface.co/vinthony/SadTalker/resolve/main/"
            "SadTalker_V0.0.2_%s.safetensors\n"
            "  Save to: %s",
            safetensor_path.name, size, self.config.checkpoint_dir,
        )
        print(
            f"\n  [SadTalker] TIP: Download SadTalker_V0.0.2_{size}.safetensors for ~2x faster model load.\n"
            f"              URL: https://huggingface.co/vinthony/SadTalker/resolve/main/"
            f"SadTalker_V0.0.2_{size}.safetensors\n"
            f"              Save to: {self.config.checkpoint_dir}\\\n"
        )
        return False

    # ------------------------------------------------------------------
    # Primary: batch run (all scenes, models loaded once)
    # ------------------------------------------------------------------

    def run_all(
        self,
        scene_wav_pairs: List[tuple],
        output_dir: Path,
        timeout_per_scene: int = PER_SCENE_TIMEOUT_SECONDS,
    ) -> List[SadTalkerResult]:
        """
        Run SadTalker for ALL scenes in a single subprocess call.

        Models load once at the start (~2 min cold), then each scene
        runs in ~3 min. Total for 7 scenes: ~25 min.

        Args:
            scene_wav_pairs: List of (scene_id, wav_path) tuples.
            output_dir: Base run output directory.
            timeout_per_scene: Per-scene timeout; total = overhead + N * this.

        Returns:
            List of SadTalkerResult objects.
        """
        self.check_safetensors()

        n = len(scene_wav_pairs)
        total_timeout = BATCH_OVERHEAD_SECONDS + (n * timeout_per_scene)

        logger.info(
            "SadTalker batch: %d scenes, total timeout=%ds (%.0f min)",
            n, total_timeout, total_timeout / 60,
        )
        print(
            f"  [SadTalker] Batch mode: {n} scenes | "
            f"timeout: {total_timeout // 60} min | "
            f"models load once (~2 min overhead)\n"
        )

        # Build per-scene manifest
        scenes_manifest = []
        for scene_id, wav_path in scene_wav_pairs:
            result_dir = output_dir / "sadtalker" / scene_id
            result_dir.mkdir(parents=True, exist_ok=True)
            scenes_manifest.append({
                "scene_id": scene_id,
                "audio": str(wav_path),
                "result_dir": str(result_dir),
            })

        # Deploy batch wrapper into SadTalker's directory
        deployed_wrapper = self.config.sadtalker_dir / "_qin_sadtalker_batch.py"
        shutil.copy2(str(BATCH_WRAPPER), str(deployed_wrapper))

        params = self.config.parse_flags()
        env = os.environ.copy()
        env["SADTALKER_DIR"]     = str(self.config.sadtalker_dir)
        env["ST_CHECKPOINT_DIR"] = str(self.config.checkpoint_dir)
        env["ST_SOURCE_IMAGE"]   = str(self.config.source_image)
        env["ST_STILL"]          = "1" if params.get("still") else "0"
        env["ST_PREPROCESS"]     = str(params.get("preprocess", "full"))
        env["ST_ENHANCER"]       = str(params.get("enhancer", "gfpgan"))
        env["ST_SIZE"]           = str(params.get("size", "256"))
        env["ST_SCENES_JSON"]    = json.dumps(scenes_manifest)

        start = time.time()

        try:
            # stdout: live (progress visible in terminal)
            # stderr: captured so errors are logged if SadTalker crashes silently
            proc = subprocess.run(
                [str(self.config.python_exe), str(deployed_wrapper)],
                cwd=str(self.config.sadtalker_dir),
                stdout=None,          # inherit → live terminal output
                stderr=subprocess.PIPE,  # capture stderr for error diagnosis
                timeout=total_timeout,
                env=env,
                check=False,
            )
            if proc.returncode != 0:
                stderr_text = proc.stderr.decode("utf-8", errors="replace").strip()
                logger.error(
                    "SadTalker batch exited with code %d.\nSTDERR:\n%s",
                    proc.returncode, stderr_text or "(empty)"
                )
                print(
                    f"\n  [SadTalker] Batch exited with code {proc.returncode}. "
                    f"See log for stderr details.\n"
                    f"  First error line: {stderr_text.splitlines()[0] if stderr_text else '(none)'}\n"
                )

        except subprocess.TimeoutExpired:
            duration = time.time() - start
            logger.error(
                "SadTalker batch timed out after %ds (%.0f min).",
                total_timeout, total_timeout / 60,
            )
            print(
                f"\n  [SadTalker] Batch timed out after {total_timeout // 60} min. "
                f"Collecting partial results...\n"
            )

        except Exception as exc:
            duration = time.time() - start
            logger.exception("SadTalker batch subprocess raised an exception")
            return [
                SadTalkerResult(
                    scene_id=sid, success=False, output_mp4=None,
                    duration_seconds=duration, error=str(exc),
                )
                for sid, _ in scene_wav_pairs
            ]

        finally:
            if deployed_wrapper.exists():
                try:
                    deployed_wrapper.unlink()
                except Exception:
                    pass

        duration = time.time() - start
        return self._collect_results(scene_wav_pairs, output_dir, duration)

    # ------------------------------------------------------------------
    # Single-scene fallback
    # ------------------------------------------------------------------

    def run_scene(
        self,
        scene_id: str,
        audio_path: Path,
        output_dir: Path,
        timeout: int = PER_SCENE_TIMEOUT_SECONDS,
    ) -> SadTalkerResult:
        """
        Fallback: run inference.py for a single scene.
        Pays cold model-load cost (~2 min) each call.
        Prefer run_all() for batches.
        """
        start = time.time()

        if not audio_path.exists():
            return SadTalkerResult(
                scene_id=scene_id, success=False, output_mp4=None,
                duration_seconds=0.0, error=f"Audio not found: {audio_path}",
            )

        result_dir = output_dir / "sadtalker" / scene_id
        result_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            str(self.config.python_exe),
            str(self.config.inference_script),
            "--driven_audio", str(audio_path),
            "--source_image", str(self.config.source_image),
            "--result_dir", str(result_dir),
            "--checkpoint_dir", str(self.config.checkpoint_dir),
        ] + self.config.extra_flags

        logger.info("SadTalker single-scene %s, timeout=%ds", scene_id, timeout)

        try:
            subprocess.run(
                cmd,
                cwd=str(self.config.sadtalker_dir),
                capture_output=False,
                timeout=timeout,
                check=False,
            )
            duration = time.time() - start
            return self._collect_one(scene_id, result_dir, duration)

        except subprocess.TimeoutExpired:
            duration = time.time() - start
            logger.error("SadTalker timed out for %s after %ds", scene_id, timeout)
            return SadTalkerResult(
                scene_id=scene_id, success=False, output_mp4=None,
                duration_seconds=duration, error=f"Timeout after {timeout}s",
            )
        except Exception as exc:
            duration = time.time() - start
            return SadTalkerResult(
                scene_id=scene_id, success=False, output_mp4=None,
                duration_seconds=duration, error=str(exc),
            )

    # ------------------------------------------------------------------
    # Result collection helpers
    # ------------------------------------------------------------------

    def _collect_one(
        self, scene_id: str, result_dir: Path, duration: float
    ) -> SadTalkerResult:
        """Glob result_dir for the newest .mp4 and rename to canonical name.

        Checks direct children first (normal case where batch_wrapper moved
        the file to result_dir/{timestamp}.mp4).  Falls back to searching
        subdirectories sorted by size (largest = best) to recover from a
        crash-during-move scenario where the MP4 is still inside the
        timestamped save_dir subdir.
        """
        mp4_files = []
        if result_dir.exists():
            # Normal case: batch_wrapper moved the final mp4 to result_dir level
            mp4_files = sorted(
                result_dir.glob("*.mp4"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if not mp4_files:
                # Crash-recovery: mp4 is still inside a timestamped subdir
                all_mp4s = list(result_dir.rglob("*.mp4"))
                # Pick the largest (most complete) mp4 found anywhere below result_dir
                mp4_files = sorted(all_mp4s, key=lambda p: p.stat().st_size, reverse=True)
                if mp4_files:
                    logger.info(
                        "Recovered MP4 for %s from subdir: %s",
                        scene_id, mp4_files[0],
                    )

        if not mp4_files:
            logger.warning("No MP4 found for scene %s in %s", scene_id, result_dir)
            return SadTalkerResult(
                scene_id=scene_id, success=False, output_mp4=None,
                duration_seconds=duration, error="No MP4 output found",
            )

        raw_mp4 = mp4_files[0]
        canonical = result_dir / f"{scene_id}_anchor.mp4"
        if raw_mp4 != canonical:
            shutil.move(str(raw_mp4), str(canonical))

        logger.info("SadTalker output: %s (%.1fs)", canonical.name, duration)
        return SadTalkerResult(
            scene_id=scene_id, success=True,
            output_mp4=canonical, duration_seconds=duration,
        )

    def _collect_results(
        self,
        scene_wav_pairs: List[tuple],
        output_dir: Path,
        total_duration: float,
    ) -> List[SadTalkerResult]:
        """Collect and rename MP4 outputs for all scenes after batch completes."""
        results = []
        per_scene_approx = total_duration / max(len(scene_wav_pairs), 1)

        for scene_id, _ in scene_wav_pairs:
            result_dir = output_dir / "sadtalker" / scene_id
            result = self._collect_one(scene_id, result_dir, per_scene_approx)
            results.append(result)

            if result.success:
                print(f"    -> {scene_id}: {result.output_mp4.name} ({result.duration_seconds:.0f}s)")
            else:
                print(f"    -> {scene_id}: FAILED ({result.error})")

        return results
