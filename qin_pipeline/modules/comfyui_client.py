"""
ComfyUI Client Module for The Qyr Interstellar Network.

Submits image generation workflows to a local ComfyUI instance,
monitors progress via WebSocket, and retrieves generated images.

V2 Enhancement: Supports SDXL+Refiner two-stage workflow loading from JSON.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

# Optional WebSocket support for progress monitoring.
try:
    import websocket
    HAS_WEBSOCKET = True
except ImportError:
    HAS_WEBSOCKET = False
    logger.warning("websocket-client not installed; progress monitoring disabled.")

# Default refiner workflow path (API format, ready to submit)
DEFAULT_REFINER_WORKFLOW = Path(__file__).parent / "sdxl_refiner_api.json"


@dataclass
class GeneratedImage:
    """Metadata for a generated image."""

    scene_id: str
    plate_type: str          # "subject" or "graphic"
    prompt: str
    file_path: Path
    prompt_id: str
    generation_time: float
    seed: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "scene_id": self.scene_id,
            "plate_type": self.plate_type,
            "prompt": self.prompt[:200] + "..." if len(self.prompt) > 200 else self.prompt,
            "file_path": str(self.file_path),
            "prompt_id": self.prompt_id,
            "generation_time": round(self.generation_time, 2),
            "seed": self.seed,
        }


@dataclass
class ComfyUIConfig:
    """Configuration for ComfyUI connection and generation."""

    # ComfyUI API endpoint.
    api_url: str = "http://127.0.0.1:8188"

    # Model checkpoint to use (for simple workflow).
    checkpoint: str = "dreamshaperXL_v21TurboDPMSDE.safetensors"

    # Generation parameters.
    width: int = 1344
    height: int = 768       # 16:9 letterbox for OTS news graphic (SDXL native bucket)
    steps: int = 25         # Total steps for refiner workflow
    cfg_scale: float = 8.0
    sampler: str = "euler"
    scheduler: str = "normal"
    denoise: float = 1.0

    # Refiner workflow settings.
    use_refiner_workflow: bool = True
    workflow_json_path: Optional[Path] = None  # None = use default refiner workflow
    refiner_switch_step: int = 20  # Step at which to switch from base to refiner

    # Base and Refiner checkpoints for SDXL+Refiner workflow
    base_checkpoint: str = "sd_xl_base_1.0.safetensors"
    refiner_checkpoint: str = "sd_xl_refiner_1.0.safetensors"

    # Timeout settings.
    queue_timeout: int = 30
    generation_timeout: int = 600  # 10 minutes max per image

    # Whether to use WebSocket for progress monitoring.
    use_websocket: bool = True

    # Output filename prefix.
    filename_prefix: str = "qin_broadcast"


class ComfyUIClient:
    """
    Client for submitting workflows to ComfyUI and retrieving results.

    Supports:
    - Workflow submission via REST API
    - Progress monitoring via WebSocket (optional)
    - Image retrieval from ComfyUI output directory
    - Batch generation with progress callbacks
    - SDXL+Refiner two-stage workflow (V2)
    """

    def __init__(self, config: Optional[ComfyUIConfig] = None):
        self.config = config or ComfyUIConfig()
        self.client_id = str(uuid.uuid4())

        # Determine WebSocket URL from API URL.
        parsed = urlparse(self.config.api_url)
        ws_scheme = "wss" if parsed.scheme == "https" else "ws"
        self.ws_url = f"{ws_scheme}://{parsed.netloc}/ws?clientId={self.client_id}"

    # ------------------------------------------------------------------
    # Health Check
    # ------------------------------------------------------------------

    def is_available(self) -> bool:
        """Check if ComfyUI is reachable."""
        try:
            resp = requests.get(
                f"{self.config.api_url}/system_stats",
                timeout=5,
            )
            return resp.status_code == 200
        except Exception:
            return False

    def free_gpu_memory(self) -> bool:
        """
        Ask ComfyUI to unload models from VRAM and free GPU memory.
        Call this after all images are generated so SadTalker has full VRAM.
        Uses the /api/free endpoint (ComfyUI >=0.2.x).
        Returns True if the request succeeded.
        """
        try:
            resp = requests.post(
                f"{self.config.api_url}/api/free",
                json={"unload_models": True, "free_memory": True},
                timeout=10,
            )
            if resp.status_code == 200:
                logger.info("ComfyUI GPU memory released (models unloaded).")
                return True
            else:
                logger.warning(
                    "ComfyUI /api/free returned %d — VRAM may not be fully released.",
                    resp.status_code,
                )
                return False
        except Exception as exc:
            logger.warning("Could not call ComfyUI /api/free: %s", exc)
            return False

    def get_models(self) -> List[str]:
        """Get list of available checkpoints."""
        try:
            resp = requests.get(
                f"{self.config.api_url}/object_info/CheckpointLoaderSimple",
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data.get("CheckpointLoaderSimple", {}).get(
                    "input", {}
                ).get("required", {}).get("ckpt_name", [[]])[0]
            return []
        except Exception:
            return []

    # ------------------------------------------------------------------
    # Workflow Loading and Building
    # ------------------------------------------------------------------

    def load_workflow_json(self, path: Path) -> Dict[str, Any]:
        """Load a ComfyUI workflow from JSON file."""
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def _convert_frontend_to_api(self, frontend_workflow: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convert ComfyUI frontend workflow format (with 'nodes' array)
        to API format (node_id -> node_data dict).

        The frontend format has:
        - nodes: array of node objects with id, type, widgets_values, inputs, outputs
        - links: array of [link_id, from_node, from_slot, to_node, to_slot, type]

        The API format expects:
        - {node_id: {inputs: {...}, class_type: "..."}, ...}
        """
        api_workflow = {}
        nodes = frontend_workflow.get("nodes", [])
        links = frontend_workflow.get("links", [])

        # Build a lookup for links: link_id -> (from_node, from_slot)
        link_lookup = {}
        for link in links:
            link_id, from_node, from_slot, to_node, to_slot, link_type = link
            link_lookup[link_id] = (from_node, from_slot)

        # Process each node
        for node in nodes:
            node_id = str(node["id"])
            node_type = node.get("type", "")

            # Skip Note nodes - they're just documentation
            if node_type in ("Note", "MarkdownNote"):
                continue

            api_node = {
                "inputs": {},
                "class_type": node_type,
            }

            # Process widget values based on node type
            widgets = node.get("widgets_values", [])
            self._map_widgets_to_inputs(api_node, node_type, widgets)

            # Process input connections
            for inp in node.get("inputs", []):
                inp_name = inp.get("name", "")
                link_id = inp.get("link")
                if link_id is not None and link_id in link_lookup:
                    from_node, from_slot = link_lookup[link_id]
                    api_node["inputs"][inp_name] = [str(from_node), from_slot]

            api_workflow[node_id] = api_node

        return api_workflow

    def _map_widgets_to_inputs(
        self,
        api_node: Dict[str, Any],
        node_type: str,
        widgets: List[Any],
    ) -> None:
        """Map widget values to input fields based on node type."""
        inputs = api_node["inputs"]

        if node_type == "CheckpointLoaderSimple":
            if len(widgets) >= 1:
                inputs["ckpt_name"] = widgets[0]

        elif node_type == "CLIPTextEncode":
            if len(widgets) >= 1:
                inputs["text"] = widgets[0]

        elif node_type == "EmptyLatentImage":
            if len(widgets) >= 3:
                inputs["width"] = widgets[0]
                inputs["height"] = widgets[1]
                inputs["batch_size"] = widgets[2]

        elif node_type == "KSamplerAdvanced":
            # Widget order for KSamplerAdvanced:
            # 0: add_noise, 1: noise_seed, 2: control_after_generate,
            # 3: steps, 4: cfg, 5: sampler_name, 6: scheduler,
            # 7: start_at_step, 8: end_at_step, 9: return_with_leftover_noise
            if len(widgets) >= 10:
                inputs["add_noise"] = widgets[0]
                inputs["noise_seed"] = widgets[1]
                inputs["control_after_generate"] = widgets[2]
                inputs["steps"] = widgets[3]
                inputs["cfg"] = widgets[4]
                inputs["sampler_name"] = widgets[5]
                inputs["scheduler"] = widgets[6]
                inputs["start_at_step"] = widgets[7]
                inputs["end_at_step"] = widgets[8]
                inputs["return_with_leftover_noise"] = widgets[9]

        elif node_type == "SaveImage":
            if len(widgets) >= 1:
                inputs["filename_prefix"] = widgets[0]

        elif node_type == "PrimitiveNode":
            # PrimitiveNode stores value in widgets_values
            if len(widgets) >= 1:
                inputs["value"] = widgets[0]

    def build_refiner_workflow(
        self,
        positive_prompt: str,
        negative_prompt: str,
        seed: Optional[int] = None,
        filename_prefix: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Build an SDXL+Refiner two-stage workflow by loading the template
        and injecting prompts into the correct nodes.

        Node injection targets (from sdxl_refiner_prompt.json):
        - Node 6: BASE positive prompt (CLIPTextEncode)
        - Node 7: BASE negative prompt (CLIPTextEncode)
        - Node 15: REFINER positive prompt (CLIPTextEncode)
        - Node 16: REFINER negative prompt (CLIPTextEncode)
        - Node 4: BASE checkpoint (CheckpointLoaderSimple)
        - Node 12: REFINER checkpoint (CheckpointLoaderSimple)
        - Node 5: Image dimensions (EmptyLatentImage)
        - Node 10: BASE KSamplerAdvanced (seed, steps)
        - Node 11: REFINER KSamplerAdvanced (steps)
        - Node 19: Output filename (SaveImage)
        """
        # Load the template workflow
        workflow_path = self.config.workflow_json_path or DEFAULT_REFINER_WORKFLOW
        if not workflow_path.exists():
            logger.warning("Refiner workflow not found at %s, falling back to simple workflow", workflow_path)
            return self.build_workflow(positive_prompt, negative_prompt, seed, filename_prefix)

        loaded_workflow = self.load_workflow_json(workflow_path)

        # Detect if this is frontend format (has 'nodes' array) or API format (node_id keys)
        if "nodes" in loaded_workflow:
            # Frontend format - convert to API format
            logger.debug("Converting frontend workflow format to API format")
            api_workflow = self._convert_frontend_to_api(loaded_workflow)
        else:
            # Already in API format - use as-is (make a deep copy to avoid modifying original)
            import copy
            api_workflow = copy.deepcopy(loaded_workflow)
            logger.debug("Using pre-converted API format workflow")

        # Generate seed if not provided
        if seed is None:
            seed = int(time.time() * 1000) % 2147483647

        prefix = filename_prefix or self.config.filename_prefix

        # Inject prompts into CLIP nodes
        if "6" in api_workflow:
            api_workflow["6"]["inputs"]["text"] = positive_prompt
        if "7" in api_workflow:
            api_workflow["7"]["inputs"]["text"] = negative_prompt
        if "15" in api_workflow:
            api_workflow["15"]["inputs"]["text"] = positive_prompt
        if "16" in api_workflow:
            api_workflow["16"]["inputs"]["text"] = negative_prompt

        # Inject checkpoints
        if "4" in api_workflow:
            api_workflow["4"]["inputs"]["ckpt_name"] = self.config.base_checkpoint
        if "12" in api_workflow:
            api_workflow["12"]["inputs"]["ckpt_name"] = self.config.refiner_checkpoint

        # Inject image dimensions
        if "5" in api_workflow:
            api_workflow["5"]["inputs"]["width"] = self.config.width
            api_workflow["5"]["inputs"]["height"] = self.config.height
            api_workflow["5"]["inputs"]["batch_size"] = 1

        # Inject seed and steps into BASE KSamplerAdvanced (node 10)
        if "10" in api_workflow:
            api_workflow["10"]["inputs"]["noise_seed"] = seed
            api_workflow["10"]["inputs"]["steps"] = self.config.steps
            api_workflow["10"]["inputs"]["cfg"] = self.config.cfg_scale
            api_workflow["10"]["inputs"]["sampler_name"] = self.config.sampler
            api_workflow["10"]["inputs"]["scheduler"] = self.config.scheduler
            api_workflow["10"]["inputs"]["end_at_step"] = self.config.refiner_switch_step

        # Inject steps into REFINER KSamplerAdvanced (node 11)
        if "11" in api_workflow:
            api_workflow["11"]["inputs"]["steps"] = self.config.steps
            api_workflow["11"]["inputs"]["cfg"] = self.config.cfg_scale
            api_workflow["11"]["inputs"]["sampler_name"] = self.config.sampler
            api_workflow["11"]["inputs"]["scheduler"] = self.config.scheduler
            api_workflow["11"]["inputs"]["start_at_step"] = self.config.refiner_switch_step

        # Inject filename prefix
        if "19" in api_workflow:
            api_workflow["19"]["inputs"]["filename_prefix"] = prefix

        logger.info("Built SDXL+Refiner workflow with %d steps (switch at %d)",
                   self.config.steps, self.config.refiner_switch_step)

        return api_workflow

    def build_workflow(
        self,
        positive_prompt: str,
        negative_prompt: str,
        seed: Optional[int] = None,
        filename_prefix: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Build a standard SDXL text-to-image workflow (simple, single-pass).

        Args:
            positive_prompt: The positive prompt text.
            negative_prompt: The negative prompt text.
            seed: Random seed (random if None).
            filename_prefix: Output filename prefix.

        Returns:
            ComfyUI workflow dictionary.
        """
        if seed is None:
            seed = int(time.time() * 1000) % 2147483647

        prefix = filename_prefix or self.config.filename_prefix

        workflow = {
            "3": {
                "inputs": {
                    "seed": seed,
                    "steps": self.config.steps,
                    "cfg": self.config.cfg_scale,
                    "sampler_name": self.config.sampler,
                    "scheduler": self.config.scheduler,
                    "denoise": self.config.denoise,
                    "model": ["4", 0],
                    "positive": ["6", 0],
                    "negative": ["7", 0],
                    "latent_image": ["5", 0],
                },
                "class_type": "KSampler",
            },
            "4": {
                "inputs": {"ckpt_name": self.config.checkpoint},
                "class_type": "CheckpointLoaderSimple",
            },
            "5": {
                "inputs": {
                    "width": self.config.width,
                    "height": self.config.height,
                    "batch_size": 1,
                },
                "class_type": "EmptyLatentImage",
            },
            "6": {
                "inputs": {
                    "text": positive_prompt,
                    "clip": ["4", 1],
                },
                "class_type": "CLIPTextEncode",
                "_meta": {"title": "CLIP Text Encode (Positive)"},
            },
            "7": {
                "inputs": {
                    "text": negative_prompt,
                    "clip": ["4", 1],
                },
                "class_type": "CLIPTextEncode",
                "_meta": {"title": "CLIP Text Encode (Negative)"},
            },
            "8": {
                "inputs": {
                    "samples": ["3", 0],
                    "vae": ["4", 2],
                },
                "class_type": "VAEDecode",
            },
            "9": {
                "inputs": {
                    "filename_prefix": prefix,
                    "images": ["8", 0],
                },
                "class_type": "SaveImage",
            },
        }

        return workflow

    # ------------------------------------------------------------------
    # Queue Management
    # ------------------------------------------------------------------

    def queue_prompt(self, workflow: Dict[str, Any]) -> Optional[str]:
        """
        Submit a workflow to ComfyUI's queue.

        Args:
            workflow: The ComfyUI workflow dictionary.

        Returns:
            Prompt ID if successful, None otherwise.
        """
        try:
            payload = {
                "prompt": workflow,
                "client_id": self.client_id,
            }

            resp = requests.post(
                f"{self.config.api_url}/prompt",
                json=payload,
                timeout=self.config.queue_timeout,
            )

            if resp.status_code == 200:
                result = resp.json()
                prompt_id = result.get("prompt_id")
                logger.info("Queued prompt: %s", prompt_id)
                return prompt_id
            else:
                logger.error("ComfyUI queue error: %s", resp.status_code)
                try:
                    logger.error("Error details: %s", resp.json())
                except Exception:
                    logger.error("Error response: %s", resp.text[:500])
                return None

        except Exception:
            logger.exception("Failed to queue prompt")
            return None

    def get_history(self, prompt_id: str) -> Optional[Dict[str, Any]]:
        """Get the history/results for a completed prompt."""
        try:
            resp = requests.get(
                f"{self.config.api_url}/history/{prompt_id}",
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json().get(prompt_id)
            return None
        except Exception:
            return None

    def get_queue_status(self) -> Dict[str, Any]:
        """Get current queue status."""
        try:
            resp = requests.get(f"{self.config.api_url}/queue", timeout=10)
            if resp.status_code == 200:
                return resp.json()
            return {}
        except Exception:
            return {}

    # ------------------------------------------------------------------
    # Completion Monitoring
    # ------------------------------------------------------------------

    def wait_for_completion(
        self,
        prompt_id: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """
        Wait for a prompt to complete.

        Uses WebSocket if available and configured, otherwise polls history.

        Args:
            prompt_id: The prompt ID to wait for.
            progress_callback: Optional callback(current, max) for progress updates.

        Returns:
            True if completed successfully, False on timeout/error.
        """
        if self.config.use_websocket and HAS_WEBSOCKET:
            return self._wait_websocket(prompt_id, progress_callback)
        else:
            return self._wait_polling(prompt_id)

    def _wait_websocket(
        self,
        prompt_id: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """Wait for completion using WebSocket."""
        completed = False
        error_occurred = False
        start_time = time.time()

        def on_message(ws, message):
            nonlocal completed, error_occurred
            try:
                data = json.loads(message)
                msg_type = data.get("type")

                if msg_type == "executed":
                    if data.get("data", {}).get("prompt_id") == prompt_id:
                        logger.info("Prompt %s executed successfully", prompt_id)
                        completed = True

                elif msg_type == "execution_success":
                    if data.get("data", {}).get("prompt_id") == prompt_id:
                        completed = True

                elif msg_type == "execution_error":
                    if data.get("data", {}).get("prompt_id") == prompt_id:
                        logger.error("Execution error for prompt %s", prompt_id)
                        error_occurred = True

                elif msg_type == "progress" and progress_callback:
                    node_data = data.get("data", {})
                    value = node_data.get("value", 0)
                    max_val = node_data.get("max", 0)
                    if max_val > 0:
                        progress_callback(value, max_val)

            except Exception:
                pass

        def on_error(ws, error):
            nonlocal error_occurred
            logger.error("WebSocket error: %s", error)
            error_occurred = True

        def on_close(ws, close_status_code, close_msg):
            pass

        def on_open(ws):
            logger.debug("WebSocket connected for prompt %s", prompt_id)

        try:
            ws = websocket.WebSocketApp(
                self.ws_url,
                on_message=on_message,
                on_error=on_error,
                on_close=on_close,
                on_open=on_open,
            )

            # Run in a thread with timeout.
            import threading
            ws_thread = threading.Thread(target=ws.run_forever)
            ws_thread.daemon = True
            ws_thread.start()

            # Wait for completion or timeout.
            while not completed and not error_occurred:
                elapsed = time.time() - start_time
                if elapsed > self.config.generation_timeout:
                    logger.error("Timeout waiting for prompt %s", prompt_id)
                    ws.close()
                    return False
                time.sleep(0.5)

            ws.close()
            return completed and not error_occurred

        except Exception:
            logger.exception("WebSocket monitoring failed")
            return self._wait_polling(prompt_id)

    def _wait_polling(self, prompt_id: str) -> bool:
        """Wait for completion by polling history endpoint."""
        start_time = time.time()
        poll_interval = 2.0

        while True:
            elapsed = time.time() - start_time
            if elapsed > self.config.generation_timeout:
                logger.error("Timeout waiting for prompt %s", prompt_id)
                return False

            history = self.get_history(prompt_id)
            if history:
                # Check if there are outputs.
                outputs = history.get("outputs", {})
                if outputs:
                    logger.info("Prompt %s completed", prompt_id)
                    return True

            time.sleep(poll_interval)

    # ------------------------------------------------------------------
    # Image Retrieval
    # ------------------------------------------------------------------

    def get_output_images(
        self,
        prompt_id: str,
        output_dir: Path,
        scene_id: str,
        plate_type: str,
    ) -> List[Path]:
        """
        Retrieve generated images from ComfyUI and copy to output directory.

        Args:
            prompt_id: The prompt ID to get images for.
            output_dir: Directory to copy images to.
            scene_id: Scene identifier for naming.
            plate_type: "subject" or "graphic".

        Returns:
            List of paths to copied images.
        """
        history = self.get_history(prompt_id)
        if not history:
            logger.error("No history found for prompt %s", prompt_id)
            return []

        outputs = history.get("outputs", {})
        copied_files: List[Path] = []

        for node_id, node_output in outputs.items():
            images = node_output.get("images", [])
            for i, img_info in enumerate(images):
                filename = img_info.get("filename")
                subfolder = img_info.get("subfolder", "")
                img_type = img_info.get("type", "output")

                if not filename:
                    continue

                # Fetch image from ComfyUI.
                try:
                    params = {
                        "filename": filename,
                        "subfolder": subfolder,
                        "type": img_type,
                    }
                    resp = requests.get(
                        f"{self.config.api_url}/view",
                        params=params,
                        timeout=30,
                    )

                    if resp.status_code == 200:
                        # Save to output directory with descriptive name.
                        ext = Path(filename).suffix or ".png"
                        new_name = f"{scene_id}_{plate_type}_plate{ext}"
                        dest_path = output_dir / new_name

                        with open(dest_path, "wb") as f:
                            f.write(resp.content)

                        copied_files.append(dest_path)
                        logger.info("Saved image: %s", dest_path)
                    else:
                        logger.error("Failed to fetch image %s: %s", filename, resp.status_code)

                except Exception:
                    logger.exception("Failed to retrieve image %s", filename)

        return copied_files

    # ------------------------------------------------------------------
    # High-Level Generation
    # ------------------------------------------------------------------

    def generate_image(
        self,
        positive_prompt: str,
        negative_prompt: str,
        output_dir: Path,
        scene_id: str,
        plate_type: str,
        seed: Optional[int] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> Optional[GeneratedImage]:
        """
        Generate a single image end-to-end.

        Uses SDXL+Refiner workflow if configured, otherwise simple workflow.

        Args:
            positive_prompt: Positive prompt text.
            negative_prompt: Negative prompt text.
            output_dir: Directory to save the image.
            scene_id: Scene identifier (e.g., "INTRO").
            plate_type: "subject" or "graphic".
            seed: Optional random seed.
            progress_callback: Optional progress callback.

        Returns:
            GeneratedImage metadata or None on failure.
        """
        start_time = time.time()

        # Build workflow based on config
        prefix = f"qin_{scene_id}_{plate_type}"

        if self.config.use_refiner_workflow:
            workflow = self.build_refiner_workflow(
                positive_prompt=positive_prompt,
                negative_prompt=negative_prompt,
                seed=seed,
                filename_prefix=prefix,
            )
        else:
            workflow = self.build_workflow(
                positive_prompt=positive_prompt,
                negative_prompt=negative_prompt,
                seed=seed,
                filename_prefix=prefix,
            )

        prompt_id = self.queue_prompt(workflow)
        if not prompt_id:
            return None

        # Wait for completion.
        success = self.wait_for_completion(prompt_id, progress_callback)
        if not success:
            return None

        # Retrieve images.
        output_dir.mkdir(parents=True, exist_ok=True)
        images = self.get_output_images(prompt_id, output_dir, scene_id, plate_type)

        if not images:
            logger.error("No images generated for %s %s", scene_id, plate_type)
            return None

        generation_time = time.time() - start_time

        return GeneratedImage(
            scene_id=scene_id,
            plate_type=plate_type,
            prompt=positive_prompt,
            file_path=images[0],
            prompt_id=prompt_id,
            generation_time=generation_time,
            seed=seed,
        )
