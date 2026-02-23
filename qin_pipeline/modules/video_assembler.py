"""
video_assembler.py — Final broadcast video assembly via FFmpeg.

Concatenates the opening sequence with all per-scene anchor MP4s in canonical
broadcast order, producing a single broadcast_final.mp4 in the output directory.

Assembly order:
  Cinematic_Sci_Fi_News_Opening_Sequence.mp4
  → INTRO_anchor.mp4
  → GLOBAL_anchor.mp4
  → US_NEWS_anchor.mp4
  → LOCAL_OZARKS_anchor.mp4
  → US_POLITICS_anchor.mp4
  → WAR_SPORTS_anchor.mp4
  → SPONSOR_anchor.mp4
  → FLUFF_anchor.mp4
  → OUTRO_anchor.mp4
  → QINClose.mp4  (optional closing sequence)

Resolution handling:
  All segments are scaled / letterboxed (black bars) to match the opening
  sequence's native resolution, so no segment is distorted regardless of
  the original size (SadTalker outputs 256×256; the opening is typically 1920×1080).

Requires ffmpeg and ffprobe on PATH.
  Windows:  https://www.gyan.dev/ffmpeg/builds/  (add bin/ to system PATH)
  Quick test:  ffmpeg -version
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

# Canonical broadcast scene order (must match qyr_translator.py CANONICAL_SCENE_IDS)
CANONICAL_SCENE_ORDER: List[str] = [
    "INTRO",
    "GLOBAL",
    "US_NEWS",
    "LOCAL_OZARKS",
    "US_POLITICS",
    "WAR_SPORTS",
    "SPONSOR",
    "FLUFF",
    "OUTRO",
]


# ---------------------------------------------------------------------------
# ffprobe helper
# ---------------------------------------------------------------------------

def _probe_video(path: Path) -> Tuple[int, int, str]:
    """
    Return (width, height, frame_rate_string) for the first video stream.

    frame_rate_string is in the form "NUM/DEN" (e.g. "25/1", "24000/1001").
    This string can be passed directly to ffmpeg's fps= filter.

    Raises RuntimeError if ffprobe fails or the file has no video stream.
    """
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate",
        "-of", "json",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed for {path.name}: {result.stderr.strip()}"
        )

    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    if not streams:
        raise RuntimeError(f"No video stream found in {path.name}")

    stream = streams[0]
    width  = int(stream["width"])
    height = int(stream["height"])
    fps    = stream.get("r_frame_rate", "25/1")
    return width, height, fps


def _has_audio_stream(path: Path) -> bool:
    """Return True if the file contains at least one audio stream."""
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=codec_type",
        "-of", "json",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        return False
    data = json.loads(result.stdout)
    return bool(data.get("streams"))


# ---------------------------------------------------------------------------
# VideoAssembler
# ---------------------------------------------------------------------------

class VideoAssembler:
    """
    Assembles the final QIN broadcast MP4 from the opening sequence and all
    per-scene SadTalker anchor videos.

    Args:
        opening_sequence:  Path to the fixed opening sequence MP4.
        closing_sequence:  Optional path to a closing sequence MP4 appended after
                           all scenes (e.g. QINClose.mp4).  Skipped if None or
                           the file does not exist.
        output_dir:        Per-run output directory (e.g. outputs/2026-02-22).
        scene_order:       Ordered list of scene IDs (defaults to CANONICAL_SCENE_ORDER).
        ffmpeg_preset:     libx264 speed preset.  "fast" is a good balance;
                           use "slow" for smaller files at the cost of encode time.
        ffmpeg_crf:        Constant Rate Factor — quality knob for libx264.
                           Lower = better quality / larger file.  18-23 is typical.
    """

    def __init__(
        self,
        opening_sequence: Path,
        output_dir: Path,
        closing_sequence: Optional[Path] = None,
        scene_order: Optional[List[str]] = None,
        ffmpeg_preset: str = "fast",
        ffmpeg_crf: int = 20,
        insert_graphic_plates: bool = True,
        ots_scale: float = 0.38,
        graphic_plates_dir: Optional[Path] = None,
        backdrop_image: Optional[Path] = None,
        chroma_color: str = "0x00FF00",
        chroma_similarity: float = 0.25,
        chroma_blend: float = 0.1,
    ) -> None:
        self.opening_sequence      = opening_sequence
        self.closing_sequence      = closing_sequence
        self.output_dir            = output_dir
        self.scene_order           = scene_order or CANONICAL_SCENE_ORDER
        self.ffmpeg_preset         = ffmpeg_preset
        self.ffmpeg_crf            = ffmpeg_crf
        self.insert_graphic_plates = insert_graphic_plates
        self.ots_scale             = ots_scale
        self.graphic_plates_dir    = graphic_plates_dir or (output_dir / "scenes")
        self.backdrop_image        = backdrop_image
        self.chroma_color          = chroma_color
        self.chroma_similarity     = chroma_similarity
        self.chroma_blend          = chroma_blend

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _check_ffmpeg(self) -> bool:
        """Return True if both ffmpeg and ffprobe are found on PATH."""
        for tool in ("ffmpeg", "ffprobe"):
            if shutil.which(tool) is None:
                logger.error(
                    "Required tool '%s' not found on PATH. "
                    "Install FFmpeg from https://www.gyan.dev/ffmpeg/builds/ "
                    "and add its bin/ folder to your system PATH.", tool
                )
                return False
        return True

    def _collect_scene_mp4s(self) -> List[Path]:
        """
        Collect scene MP4s in canonical broadcast order.

        Prefers composited/{SCENE_ID}_composited.mp4 (anchor + OTS graphic plate overlay)
        when available; falls back to sadtalker/{SCENE_ID}/{SCENE_ID}_anchor.mp4.
        Scenes with no valid file (< 1 MB) are skipped with a warning.
        """
        found: List[Path] = []
        for scene_id in self.scene_order:
            composited = self.output_dir / "composited" / f"{scene_id}_composited.mp4"
            raw = self.output_dir / "sadtalker" / scene_id / f"{scene_id}_anchor.mp4"

            candidate = None
            if composited.exists() and composited.stat().st_size > 1_000_000:
                candidate = composited
            elif raw.exists() and raw.stat().st_size > 1_000_000:
                candidate = raw

            if candidate:
                found.append(candidate)
                logger.info("  [Assemble] Including: %s", candidate.name)
            else:
                logger.warning(
                    "  [Assemble] No valid MP4 for scene %s — skipping", scene_id
                )
        return found

    def _build_filtergraph(
        self,
        n_inputs: int,
        target_w: int,
        target_h: int,
        fps: str,
        has_audio: List[bool],
    ) -> str:
        """
        Build the ffmpeg -filter_complex string.

        For each input i:
          • Video: scale to target_w×target_h with letterbox (black bars),
            force correct SAR, and normalise frame rate.
          • Audio: resample to 44 100 Hz stereo.
            If the input has no audio stream, a silent lavfi pad is merged in
            via amix so the concat filter always sees an audio track.

        The concat filter joins everything into [vout][aout].
        """
        filter_parts: List[str] = []

        scale_chain = (
            f"scale={target_w}:{target_h}:"
            f"force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"setsar=1,fps={fps}"
        )

        for i in range(n_inputs):
            # Video branch — always present
            filter_parts.append(f"[{i}:v]{scale_chain}[v{i}]")

            # Audio branch — generate silence if no audio stream exists
            if has_audio[i]:
                filter_parts.append(
                    f"[{i}:a]aresample=44100,"
                    f"aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]"
                )
            else:
                # Synthesise silent audio at the correct duration using anullsrc
                # then trim it to match video duration via atrim+atempo tricks;
                # the simplest safe approach is to pad with 0-duration silence —
                # concat will take care of timing.
                filter_parts.append(
                    f"anullsrc=r=44100:cl=stereo[anull{i}];"
                    f"[anull{i}]aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]"
                )

        concat_inputs = "".join(f"[v{i}][a{i}]" for i in range(n_inputs))
        filter_parts.append(
            f"{concat_inputs}concat=n={n_inputs}:v=1:a=1[vout][aout]"
        )

        return ";".join(filter_parts)

    def _composite_scene_clips(
        self,
        target_w: int,
        target_h: int,
        fps: str,
    ) -> None:
        """
        For each scene that has both an anchor MP4 and a graphic plate PNG, generate
        a composited MP4 with the plate as an OTS insert in the upper-right quadrant.

        The plate is scaled to ~38% of the frame width and overlaid in the upper-right
        corner with a small padding margin, producing the classic news-broadcast look:
        anchor on the left, story graphic upper-right.

        Output: output_dir/composited/{SCENE_ID}_composited.mp4

        Composited clips are cached — regenerated only if the anchor or plate is newer
        than the existing composited file.
        """
        composited_dir = self.output_dir / "composited"
        composited_dir.mkdir(parents=True, exist_ok=True)

        # OTS geometry: upper-right, ~38% of frame width, 2% padding from right/top edges
        ots_w = int(target_w * self.ots_scale)
        ots_x = target_w - ots_w - int(target_w * 0.02)
        ots_y = int(target_h * 0.04)

        for scene_id in self.scene_order:
            anchor = (
                self.output_dir / "sadtalker" / scene_id / f"{scene_id}_anchor.mp4"
            )
            plate = (
                self.graphic_plates_dir / scene_id / f"{scene_id}_graphic_plate.png"
            )

            if not anchor.exists() or anchor.stat().st_size <= 1_000_000:
                continue
            if not plate.exists():
                logger.debug("  [Composite] No plate for %s — skipping", scene_id)
                continue

            output = composited_dir / f"{scene_id}_composited.mp4"

            # Cache: skip if composited file already exists and is newer than all sources
            backdrop_ok = (
                not output.exists()
                or self.backdrop_image is None
                or not self.backdrop_image.exists()
                or output.stat().st_mtime > self.backdrop_image.stat().st_mtime
            )
            if (
                output.exists()
                and output.stat().st_mtime > anchor.stat().st_mtime
                and output.stat().st_mtime > plate.stat().st_mtime
                and backdrop_ok
            ):
                logger.info("  [Composite] Cached: %s", output.name)
                print(f"  [Composite] Cached: {scene_id}")
                continue

            has_audio = _has_audio_stream(anchor)

            use_backdrop = (
                self.backdrop_image is not None and self.backdrop_image.exists()
            )

            if use_backdrop:
                # 3-layer compositing: backdrop → chroma-keyed anchor → OTS plate
                # Inputs: 0=anchor, 1=plate, 2=backdrop
                # Scale backdrop to full frame (background layer, drives fps/timing).
                # Scale anchor to full frame then apply chromakey (green → alpha).
                # Overlay keyed anchor on backdrop, then OTS plate on top.
                filter_complex = (
                    f"[2:v]scale={target_w}:{target_h}:"
                    f"force_original_aspect_ratio=decrease,"
                    f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black,"
                    f"setsar=1,fps={fps}[bg];"
                    f"[0:v]scale={target_w}:{target_h}:"
                    f"force_original_aspect_ratio=decrease,"
                    f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black,"
                    f"setsar=1[anchor_scaled];"
                    f"[anchor_scaled]chromakey={self.chroma_color}"
                    f":{self.chroma_similarity}:{self.chroma_blend}[ck];"
                    f"[ck]despill=type=green:mix=0.5[despilled];"
                    f"[bg][despilled]overlay=0:0:shortest=1[base];"
                    f"[1:v]scale={ots_w}:-1[ots];"
                    f"[base][ots]overlay={ots_x}:{ots_y}:shortest=1[vout]"
                )
                cmd = [
                    "ffmpeg", "-y",
                    "-i", str(anchor),
                    "-loop", "1", "-i", str(plate),
                    "-loop", "1", "-i", str(self.backdrop_image),
                    "-filter_complex", filter_complex,
                    "-map", "[vout]",
                ]
            else:
                # Original 2-layer compositing: scaled anchor → OTS plate
                # -loop 1 on the plate input keeps it alive for the full anchor duration;
                # shortest=1 in the overlay filter stops the output when the anchor ends.
                filter_complex = (
                    f"[0:v]scale={target_w}:{target_h}:"
                    f"force_original_aspect_ratio=decrease,"
                    f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black,"
                    f"setsar=1,fps={fps}[base];"
                    f"[1:v]scale={ots_w}:-1[ots];"
                    f"[base][ots]overlay={ots_x}:{ots_y}:shortest=1[vout]"
                )
                cmd = [
                    "ffmpeg", "-y",
                    "-i", str(anchor),
                    "-loop", "1", "-i", str(plate),
                    "-filter_complex", filter_complex,
                    "-map", "[vout]",
                ]

            if has_audio:
                cmd += ["-map", "0:a", "-c:a", "aac", "-b:a", "192k"]
            cmd += [
                "-c:v", "libx264",
                "-preset", self.ffmpeg_preset,
                "-crf", str(self.ffmpeg_crf),
                str(output),
            ]

            print(f"  [Composite] {scene_id} → {output.name} ...")
            logger.debug("Composite cmd: %s", " ".join(cmd))

            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=600
                )
            except subprocess.TimeoutExpired:
                logger.error("  [Composite] TIMEOUT for %s", scene_id)
                print(f"  [Composite] TIMEOUT for {scene_id} — raw anchor will be used")
                continue

            if result.returncode == 0:
                logger.info("  [Composite] ✓ %s", output.name)
                print(f"  [Composite] ✓ {scene_id}")
            else:
                logger.error(
                    "  [Composite] FAILED for %s — FFmpeg stderr:\n%s",
                    scene_id, result.stderr[-2000:],
                )
                print(f"  [Composite] FAILED for {scene_id} — raw anchor will be used")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def assemble(self) -> Optional[Path]:
        """
        Run the full assembly.

        Returns the Path to broadcast_final.mp4 on success, or None on failure.
        The output is written to: <output_dir>/broadcast_final.mp4
        """
        print("\n  [Assemble] ── Final Broadcast Assembly ──")

        # 1. Sanity checks
        if not self._check_ffmpeg():
            print("  [Assemble] SKIPPED — ffmpeg / ffprobe not on PATH")
            return None

        if not self.opening_sequence.exists():
            print(
                f"  [Assemble] SKIPPED — opening sequence not found:\n"
                f"             {self.opening_sequence}"
            )
            return None

        # 2. Probe opening sequence for target resolution & frame rate
        try:
            target_w, target_h, fps = _probe_video(self.opening_sequence)
            print(
                f"  [Assemble] Opening: {self.opening_sequence.name} "
                f"({target_w}×{target_h} @ {fps} fps)"
            )
        except Exception as exc:
            logger.warning(
                "Could not probe opening sequence (%s); defaulting to 1280×720 @ 25fps",
                exc,
            )
            target_w, target_h, fps = 1280, 720, "25/1"

        # 3. Composite graphic plates onto anchor videos as OTS inserts
        if self.insert_graphic_plates:
            print("\n  [Composite] ── OTS Graphic Plate Compositing ──")
            self._composite_scene_clips(target_w, target_h, fps)

        # 4. Collect scene MP4s (prefers composited clips when available)
        scene_mp4s = self._collect_scene_mp4s()
        if not scene_mp4s:
            print("  [Assemble] SKIPPED — no scene anchor MP4s found")
            return None

        # 5. Build full input list: opening → scenes → optional closing
        all_inputs: List[Path] = [self.opening_sequence] + scene_mp4s

        if self.closing_sequence and self.closing_sequence.exists():
            all_inputs.append(self.closing_sequence)
            print(f"  [Assemble] Closing:  {self.closing_sequence.name}")
        elif self.closing_sequence:
            logger.warning(
                "  [Assemble] Closing sequence not found — skipping: %s",
                self.closing_sequence,
            )

        n = len(all_inputs)

        print(
            f"  [Assemble] Segments: 1 opening + {len(scene_mp4s)} scene video(s)"
            + (f" + 1 closing" if self.closing_sequence and self.closing_sequence.exists() else "")
        )

        # 6. Check which inputs carry an audio stream (for silent-pad fallback)
        has_audio: List[bool] = []
        for inp in all_inputs:
            has_audio.append(_has_audio_stream(inp))

        # 7. Build ffmpeg command
        cmd: List[str] = ["ffmpeg", "-y"]

        # Inputs: add lavfi source only for inputs that need silent audio
        for i, inp in enumerate(all_inputs):
            cmd += ["-i", str(inp)]

        filter_complex = self._build_filtergraph(n, target_w, target_h, fps, has_audio)

        output_path = self.output_dir / "broadcast_final.mp4"

        cmd += [
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-map", "[aout]",
            "-c:v",    "libx264",
            "-preset", self.ffmpeg_preset,
            "-crf",    str(self.ffmpeg_crf),
            "-c:a",    "aac",
            "-b:a",    "192k",
            "-movflags", "+faststart",   # web-optimised: moov atom at front
            str(output_path),
        ]

        logger.debug("FFmpeg command:\n  %s", " ".join(cmd))

        # 8. Run
        print(
            f"  [Assemble] Encoding → {output_path.name} "
            f"(preset={self.ffmpeg_preset}, crf={self.ffmpeg_crf}) ..."
        )
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=3600,   # 60-minute hard ceiling
            )
        except subprocess.TimeoutExpired:
            print("  [Assemble] FAILED — ffmpeg timed out after 60 minutes")
            logger.error("FFmpeg timed out assembling %s", output_path)
            return None

        if result.returncode != 0:
            print(f"  [Assemble] FAILED — ffmpeg exit code {result.returncode}")
            logger.error("FFmpeg stderr (last 4000 chars):\n%s", result.stderr[-4000:])
            return None

        # 9. Report
        size_mb = output_path.stat().st_size / (1024 * 1024)
        print(f"  [Assemble] ✓ {output_path.name}  ({size_mb:.1f} MB)")
        print(f"  [Assemble]   → {output_path}")
        return output_path
