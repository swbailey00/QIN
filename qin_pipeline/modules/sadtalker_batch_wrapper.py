"""
QIN SadTalker Batch Wrapper.

Loaded ONCE by sadtalker_runner.py, loads all SadTalker models once,
then processes every scene sequentially — eliminating the ~2 min per-scene
cold model-load penalty.

Called by sadtalker_runner.py via:
    venv/Scripts/python.exe sadtalker_batch_wrapper.py

All configuration is passed through environment variables to avoid
Windows path quoting issues on the command line.

Environment variables (set by sadtalker_runner.py):
    SADTALKER_DIR       — path to SadTalker root (e.g. E:\AI\sadtalker\SadTalker)
    ST_CHECKPOINT_DIR   — path to checkpoints folder
    ST_SOURCE_IMAGE     — path to Anchor72.png
    ST_STILL            — "1" for still mode, "0" for animated
    ST_PREPROCESS       — "full", "crop", etc.
    ST_ENHANCER         — "gfpgan" or None
    ST_SIZE             — "256" or "512"
    ST_SCENES_JSON      — JSON list of {scene_id, audio, result_dir}
"""

import json
import os
import shutil
import sys
import time
from time import strftime

# ---------------------------------------------------------------------------
# Bootstrap: ensure SadTalker's directory is on sys.path and is the cwd
# ---------------------------------------------------------------------------
sadtalker_dir = os.environ.get("SADTALKER_DIR", os.path.dirname(os.path.abspath(__file__)))
if sadtalker_dir not in sys.path:
    sys.path.insert(0, sadtalker_dir)
os.chdir(sadtalker_dir)

# ---------------------------------------------------------------------------
# Heavy imports (paid once for all scenes)
# ---------------------------------------------------------------------------
import torch
from src.utils.preprocess import CropAndExtract
from src.test_audio2coeff import Audio2Coeff
from src.facerender.animate import AnimateFromCoeff
from src.generate_batch import get_data
from src.generate_facerender_batch import get_facerender_data
from src.utils.init_path import init_path

# ---------------------------------------------------------------------------
# Read configuration from environment
# ---------------------------------------------------------------------------
checkpoint_dir = os.environ["ST_CHECKPOINT_DIR"]
source_image   = os.environ["ST_SOURCE_IMAGE"]
still_mode     = os.environ.get("ST_STILL", "1") == "1"
preprocess     = os.environ.get("ST_PREPROCESS", "full")
# Use `or None` so that an empty string or absent env var both become None.
# None disables GFPGAN entirely — generate() returns *_full.mp4 directly.
enhancer       = os.environ.get("ST_ENHANCER") or None
size           = int(os.environ.get("ST_SIZE", "256"))
scenes         = json.loads(os.environ["ST_SCENES_JSON"])

# ---------------------------------------------------------------------------
# Determine device
# ---------------------------------------------------------------------------
device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"[SadTalker] Device: {device}  |  Scenes: {len(scenes)}", flush=True)

# ---------------------------------------------------------------------------
# Load all model weights ONCE
# ---------------------------------------------------------------------------
config_dir = os.path.join(sadtalker_dir, "src", "config")
sadtalker_paths = init_path(
    checkpoint_dir, config_dir,
    size=size, old_version=False, preprocess=preprocess
)

print("[SadTalker] Loading models (takes ~2 min with .pth, ~30s with safetensors)...", flush=True)
t_load = time.time()

preprocess_model   = CropAndExtract(sadtalker_paths, device)
audio_to_coeff     = Audio2Coeff(sadtalker_paths, device)
animate_from_coeff = AnimateFromCoeff(sadtalker_paths, device)

print(f"[SadTalker] Models loaded in {time.time() - t_load:.1f}s", flush=True)

# ---------------------------------------------------------------------------
# Process each scene
# ---------------------------------------------------------------------------
results = []

for idx, scene in enumerate(scenes, 1):
    scene_id   = scene["scene_id"]
    audio_path = scene["audio"]
    result_dir = scene["result_dir"]
    os.makedirs(result_dir, exist_ok=True)

    print(f"[SadTalker] [{idx}/{len(scenes)}] {scene_id} ...", flush=True)
    t_scene = time.time()

    # Diagnostic: log VRAM available before this scene starts
    if torch.cuda.is_available():
        _pre_reserved  = torch.cuda.memory_reserved()  / 1024 ** 3
        _pre_allocated = torch.cuda.memory_allocated() / 1024 ** 3
        print(
            f"[SadTalker] VRAM before {scene_id}: "
            f"{_pre_reserved:.2f} GB reserved, {_pre_allocated:.2f} GB allocated",
            flush=True,
        )

    try:
        # Step 1 — Preprocess: detect face, extract 3DMM coefficients from source image
        first_frame_dir = os.path.join(result_dir, "first_frame_dir")
        os.makedirs(first_frame_dir, exist_ok=True)

        first_coeff_path, crop_pic_path, crop_info = preprocess_model.generate(
            source_image, first_frame_dir, preprocess,
            source_image_flag=True, pic_size=size
        )

        if first_coeff_path is None:
            msg = f"Face not detected in source image for {scene_id}"
            print(f"[SadTalker] ERROR: {msg}", flush=True)
            results.append({"scene_id": scene_id, "success": False,
                            "error": msg, "mp4": None, "duration": 0.0})
            # No continue here — fall through to the finally block for VRAM flush,
            # then skip to next scene via the flag below.
            _scene_done = True
        else:
            _scene_done = False

        if not _scene_done:
            # Step 2 — Audio → motion coefficients
            batch = get_data(
                first_coeff_path, audio_path, device,
                ref_eyeblink_coeff_path=None, still=still_mode
            )
            coeff_path = audio_to_coeff.generate(batch, result_dir, 0, None)

            # Step 3 — Render talking-head video
            data = get_facerender_data(
                coeff_path, crop_pic_path, first_coeff_path, audio_path,
                batch_size=2,
                input_yaw_list=None,
                input_pitch_list=None,
                input_roll_list=None,
                expression_scale=1.0,
                still_mode=still_mode,
                preprocess=preprocess,
                size=size,
            )

            # SadTalker animate_from_coeff.generate() writes files directly into
            # save_dir — it does NOT create the directory itself, so we must.
            save_dir = os.path.join(result_dir, strftime("%Y_%m_%d_%H.%M.%S"))
            os.makedirs(save_dir, exist_ok=True)

            result_file = animate_from_coeff.generate(
                data, save_dir, source_image, crop_info,
                enhancer=enhancer,
                background_enhancer=None,
                preprocess=preprocess,
                img_size=size,
            )

            final_mp4 = save_dir + ".mp4"

            # Robustly pick the best output file.
            # With GFPGAN disabled and preprocess='full' (our config):
            #   generate() returns: save_dir/*_full.mp4  (face paste-back, largest)
            #   save_dir/temp_*.mp4 is deleted by generate() before returning
            #   No *_enhanced.mp4 is ever created
            # The fallback below is kept as defensive code in case generate()
            # returns an unexpected path or None.
            candidate = result_file
            if (
                not candidate
                or not os.path.exists(candidate)
                or os.path.getsize(candidate) < 1_000_000
            ):
                # SadTalker with GFPGAN writes several files:
                #   save_dir/  — temp_*.mp4 (crop), Anchor72##*.mp4 (full) — small/medium
                #   result_dir/ — *_full.mp4 (background paste-back) — LARGEST, real output
                # Search both locations and pick the largest overall.
                mp4s = []
                for search_dir in (save_dir, result_dir):
                    if os.path.isdir(search_dir):
                        mp4s += [
                            os.path.join(search_dir, f)
                            for f in os.listdir(search_dir)
                            if f.endswith(".mp4") and os.path.isfile(os.path.join(search_dir, f))
                        ]
                if mp4s:
                    candidate = max(mp4s, key=os.path.getsize)
                    print(
                        f"[SadTalker] result_file fallback for {scene_id}: "
                        f"using largest mp4 = {os.path.basename(candidate)} "
                        f"({os.path.getsize(candidate) // 1024} KB)",
                        flush=True,
                    )

            if candidate and os.path.exists(candidate):
                shutil.move(candidate, final_mp4)
            else:
                raise RuntimeError(
                    f"No valid MP4 found in {save_dir} "
                    f"(result_file={result_file!r})"
                )

            if os.path.isdir(save_dir):
                shutil.rmtree(save_dir, ignore_errors=True)

            elapsed = time.time() - t_scene
            print(f"[SadTalker] {scene_id} done in {elapsed:.1f}s -> {os.path.basename(final_mp4)}", flush=True)
            results.append({
                "scene_id": scene_id,
                "success": True,
                "mp4": final_mp4,
                "duration": elapsed,
            })

    except Exception as exc:
        elapsed = time.time() - t_scene
        print(f"[SadTalker] ERROR in {scene_id}: {exc}", flush=True)
        results.append({
            "scene_id": scene_id,
            "success": False,
            "error": str(exc),
            "duration": elapsed,
            "mp4": None,
        })

    finally:
        # ── VRAM flush between scenes ──────────────────────────────────────
        # Release intermediate CUDA tensors from this scene before the next
        # one starts. Without this, VRAM fragments accumulate across scenes
        # and cause OOM on longer scenes.
        #
        # IMPORTANT: Wrap in try/except so that a CUDA error here (e.g. OOM
        # raised by torch.cuda.synchronize() while GFPGAN is still running
        # GPU ops in the background) does NOT propagate out of the finally
        # block and kill the entire for-loop.  An unguarded exception in a
        # finally block bypasses the scene-level except and terminates all
        # remaining scenes.
        try:
            import gc
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.synchronize()   # wait for all pending GPU ops to finish
                torch.cuda.empty_cache()   # release cached-but-unused VRAM blocks
                reserved_gb  = torch.cuda.memory_reserved()  / 1024 ** 3
                allocated_gb = torch.cuda.memory_allocated() / 1024 ** 3
                print(
                    f"[SadTalker] VRAM after {scene_id}: "
                    f"{reserved_gb:.2f} GB reserved, {allocated_gb:.2f} GB allocated",
                    flush=True,
                )
        except Exception as flush_exc:
            # Log the warning but do NOT re-raise — the loop must continue
            # to process remaining scenes (e.g. FLUFF, OUTRO).
            print(
                f"[SadTalker] VRAM flush warning after {scene_id}: {flush_exc}",
                flush=True,
            )

# ---------------------------------------------------------------------------
# Print results JSON as last line — parsed by sadtalker_runner.py
# ---------------------------------------------------------------------------
print("SADTALKER_RESULTS_JSON:" + json.dumps(results), flush=True)
