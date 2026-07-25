"""
ComfyUI Image-to-Video client for IStudio
==========================================
Replaces FlowBotPool / Google Flow with self-hosted ComfyUI + WanVideo.

Supported backends:
  - RunPod  : https://{POD_ID}-8188.proxy.runpod.net
  - Vast.ai : http://{HOST}:{PORT}  (after SSH port-forward or direct)
  - Local   : http://127.0.0.1:8188

Drop-in replacement for FlowBotPool:

    # Before:
    pool = FlowBotPool(max_browsers=3, save_dir=..., aspect_ratio=...)
    await pool.start_workers()
    video_paths = await pool.run_batch_parallel(image_data)
    await pool.stop_workers()

    # After (synchronous, no async):
    client = ComfyI2VClient(server_url=..., save_dir=..., aspect_ratio=...)
    video_paths = client.run_batch_parallel(image_data)

Default workflow: WanVideo 2.1 I2V via kijai/ComfyUI-WanVideoWrapper.
To use a custom workflow export it as "API Format" from ComfyUI and pass
workflow_json_path="path/to/your_workflow_api.json" to the constructor.
"""

import copy
import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

import requests

# ---------------------------------------------------------------------------
# Default WanVideo 2.1 I2V workflow (API format)
# Compatible with kijai/ComfyUI-WanVideoWrapper
# Model files expected on server:
#   models/wan/   wan2.1-i2v-14B-480P-fp8.safetensors
#                 wan_2.1_vae.safetensors
#   models/clip/  open-clip-xlm-roberta-large-vit-huge-14.safetensors
#
# 480P output:  9:16 → 480×832   16:9 → 832×480
# 720P output:  9:16 → 720×1280  16:9 → 1280×720  (needs 720P model)
# ---------------------------------------------------------------------------
_WANVIDEO_I2V_WORKFLOW = {
    "1": {
        "class_type": "WanVideoModelLoader",
        "_meta": {"title": "WanVideo Model Loader"},
        "inputs": {
            "model": "wan2.1-i2v-14B-480P-fp8.safetensors",
            "precision": "fp8_e4m3fn",
            "attention_mode": "sdpa",
            "load_device": "main_device",
        },
    },
    "2": {
        "class_type": "WanVideoVAELoader",
        "_meta": {"title": "WanVideo VAE Loader"},
        "inputs": {
            "model_name": "wan_2.1_vae.safetensors",
            "precision": "bf16",
        },
    },
    "3": {
        "class_type": "WanVideoImageClipLoader",
        "_meta": {"title": "WanVideo CLIP Loader"},
        "inputs": {
            "model_name": "open-clip-xlm-roberta-large-vit-huge-14.safetensors",
        },
    },
    "4": {
        "class_type": "LoadImage",
        "_meta": {"title": "Load Image"},
        "inputs": {
            "image": "__PLACEHOLDER_IMAGE__",
        },
    },
    "5": {
        "class_type": "WanVideoImageEncode",
        "_meta": {"title": "WanVideo Image Encode"},
        "inputs": {
            "clip_vision": ["3", 0],
            "vae": ["2", 0],
            "image": ["4", 0],
            "generation_width": 480,
            "generation_height": 832,
            "num_frames": 81,
            "noise_aug_strength": 0.0,
            "latent_strength": 1.0,
            "clip_embed_strength": 1.0,
        },
    },
    "6": {
        "class_type": "WanVideoTextEncode",
        "_meta": {"title": "WanVideo Text Encode positive"},
        "inputs": {
            "model": ["1", 0],
            "clip": ["3", 0],
            "positive_prompt": "__PLACEHOLDER_PROMPT__",
            "negative_prompt": "low quality, blurry, distorted, static, watermark",
            "force_offload": True,
        },
    },
    "7": {
        "class_type": "WanVideoSampler",
        "_meta": {"title": "WanVideo Sampler"},
        "inputs": {
            "model": ["1", 0],
            "positive": ["6", 0],
            "negative": ["6", 1],
            "image_cond_latents": ["5", 0],
            "steps": 30,
            "cfg": 6.0,
            "seed": 0,
            "shift": 8.0,
            "scheduler": "dpm++_2m",
            "force_offload": True,
            "denoise": 1.0,
        },
    },
    "8": {
        "class_type": "WanVideoDecode",
        "_meta": {"title": "WanVideo Decode"},
        "inputs": {
            "vae": ["2", 0],
            "samples": ["7", 0],
            "enable_vae_tiling": True,
            "tile_sample_min_height": 272,
            "tile_sample_min_width": 272,
            "tile_overlap_factor_height": 0.2,
            "tile_overlap_factor_width": 0.2,
            "auto_tile_size": True,
        },
    },
    "9": {
        "class_type": "VHS_VideoCombine",
        "_meta": {"title": "Video Combine"},
        "inputs": {
            "images": ["8", 0],
            "frame_rate": 16,
            "loop_count": 0,
            "filename_prefix": "istudio_i2v",
            "format": "video/h264-mp4",
            "pix_fmt": "yuv420p",
            "crf": 19,
            "save_metadata": True,
            "pingpong": False,
            "save_output": True,
        },
    },
}

# Aspect ratio → (width, height) for 480P
_ASPECT_SIZES_480P = {
    "9:16": (480, 832),
    "16:9": (832, 480),
    "1:1":  (624, 624),
}

_ASPECT_SIZES_720P = {
    "9:16": (720, 1280),
    "16:9": (1280, 720),
    "1:1":  (960, 960),
}


class ComfyI2VClient:
    """
    ComfyUI Image-to-Video client.

    Designed as a drop-in replacement for FlowBotPool — same
    run_batch_parallel() interface, but synchronous (no asyncio needed).

    Parameters
    ----------
    server_url : str
        Base URL of ComfyUI server, e.g.
        "https://abc123xyz-8188.proxy.runpod.net"  (RunPod)
        "http://vast-host:12345"                   (Vast.ai)
        "http://127.0.0.1:8188"                    (local)

    save_dir : str | None
        Directory to save downloaded videos. Created if missing.

    aspect_ratio : str
        "9:16" (portrait) or "16:9" (landscape). Default "9:16".

    max_workers : int
        Parallel uploads+polls. Set to 1 for sequential. Default 2.

    workflow_json_path : str | None
        Path to a custom ComfyUI API-format workflow JSON. If None, uses
        the built-in WanVideo 2.1 I2V workflow.

    model_name : str | None
        Override model filename in the default workflow.
        E.g. "wan2.1-i2v-14B-720P-fp8.safetensors"

    poll_interval : int
        Seconds between status checks. Default 5.

    timeout : int
        Max seconds to wait for one video job. Default 600.
    """

    def __init__(
        self,
        server_url: str,
        save_dir: Optional[str] = None,
        aspect_ratio: str = "9:16",
        max_workers: int = 2,
        workflow_json_path: Optional[str] = None,
        model_name: Optional[str] = None,
        poll_interval: int = 5,
        timeout: int = 600,
    ):
        self.server_url = server_url.rstrip("/")
        self.save_dir = save_dir or "."
        self.aspect_ratio = aspect_ratio
        self.max_workers = max_workers
        self.poll_interval = poll_interval
        self.timeout = timeout
        os.makedirs(self.save_dir, exist_ok=True)

        if workflow_json_path:
            with open(workflow_json_path, encoding="utf-8") as f:
                self._workflow_template = json.load(f)
            print(f"[ComfyI2V] Loaded custom workflow from {workflow_json_path}")
        else:
            self._workflow_template = _WANVIDEO_I2V_WORKFLOW
            print("[ComfyI2V] Using built-in WanVideo 2.1 I2V workflow")

        if model_name:
            self._set_model(model_name)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def ping(self) -> bool:
        """Return True if ComfyUI server is reachable."""
        try:
            r = requests.get(f"{self.server_url}/system_stats", timeout=10)
            return r.status_code == 200
        except Exception:
            return False

    def run_single(
        self,
        image_path: str,
        index: int = 0,
        prompt: Optional[str] = None,
    ) -> Optional[str]:
        """
        Generate one video from one image.

        Parameters
        ----------
        image_path : str  Path to source PNG/JPG.
        index      : int  Used for log labels and output filename.
        prompt     : str  Animation prompt (English).

        Returns
        -------
        str | None  Local path to downloaded .mp4, or None on failure.
        """
        label = f"[ComfyI2V #{index}]"
        prompt = prompt or "animate this image with smooth natural cinematic motion"

        try:
            print(f"{label} Uploading image...")
            server_filename = self._upload_image(image_path)

            wf = self._build_workflow(server_filename, prompt)

            print(f"{label} Queuing job...")
            prompt_id = self._queue_workflow(wf)

            print(f"{label} Job {prompt_id[:8]}... waiting (timeout={self.timeout}s)")
            outputs = self._poll_result(prompt_id)

            out_path = os.path.join(
                self.save_dir, f"comfy_i2v_{index}_{int(time.time())}.mp4"
            )
            self._download_video(outputs, out_path)

            size = os.path.getsize(out_path) if os.path.exists(out_path) else 0
            if size > 10_000:
                print(f"{label} Done → {out_path} ({size:,} bytes)")
                return out_path

            print(f"{label} File too small ({size} bytes), treating as failure")
            return None

        except TimeoutError as e:
            print(f"{label} TIMEOUT: {e}")
            return None
        except Exception as e:
            print(f"{label} ERROR: {e}")
            return None

    def run_batch_parallel(self, image_data: list) -> list:
        """
        FlowBotPool-compatible batch interface.

        Parameters
        ----------
        image_data : list
            Each element is either:
            - str  → image file path (uses default prompt)
            - (str, str) → (image_path, prompt)

        Returns
        -------
        list[str | None]  Same order as input, None where generation failed.
        """
        results: list = [None] * len(image_data)

        def _worker(args):
            i, item = args
            if isinstance(item, tuple):
                img_path, prompt = item
            else:
                img_path, prompt = item, None
            return i, self.run_single(img_path, i, prompt=prompt)

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futs = {
                pool.submit(_worker, (i, item)): i
                for i, item in enumerate(image_data)
            }
            for fut in as_completed(futs):
                try:
                    i, path = fut.result()
                    results[i] = path
                except Exception as e:
                    print(f"[ComfyI2V] Worker exception: {e}")

        done = sum(1 for r in results if r)
        print(f"[ComfyI2V] Batch done: {done}/{len(results)} videos")
        return results

    # ------------------------------------------------------------------
    # ComfyUI API helpers
    # ------------------------------------------------------------------

    def _upload_image(self, image_path: str) -> str:
        """Upload image to ComfyUI /upload/image, return server filename."""
        with open(image_path, "rb") as f:
            mime = "image/png" if image_path.lower().endswith(".png") else "image/jpeg"
            files = {"image": (os.path.basename(image_path), f, mime)}
            resp = requests.post(
                f"{self.server_url}/upload/image",
                files=files,
                timeout=60,
            )
        resp.raise_for_status()
        data = resp.json()
        return data["name"]

    def _queue_workflow(self, workflow: dict) -> str:
        """POST workflow to /prompt, return prompt_id."""
        payload = {
            "prompt": workflow,
            "client_id": uuid.uuid4().hex,
        }
        resp = requests.post(
            f"{self.server_url}/prompt",
            json=payload,
            timeout=30,
        )
        if resp.status_code != 200:
            raise RuntimeError(
                f"ComfyUI /prompt returned {resp.status_code}: {resp.text[:300]}"
            )
        data = resp.json()
        if "prompt_id" not in data:
            raise RuntimeError(f"No prompt_id in response: {data}")
        return data["prompt_id"]

    def _poll_result(self, prompt_id: str) -> dict:
        """Poll /history/{prompt_id} until job finishes. Returns outputs dict."""
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            try:
                resp = requests.get(
                    f"{self.server_url}/history/{prompt_id}", timeout=15
                )
                if resp.status_code == 200:
                    history = resp.json()
                    if prompt_id in history:
                        entry = history[prompt_id]
                        # Check for execution error
                        if entry.get("status", {}).get("status_str") == "error":
                            msgs = entry.get("status", {}).get("messages", [])
                            raise RuntimeError(f"ComfyUI job failed: {msgs}")
                        if entry.get("outputs"):
                            return entry["outputs"]
            except requests.RequestException:
                pass  # transient network error, keep polling
            time.sleep(self.poll_interval)

        raise TimeoutError(
            f"Job {prompt_id[:8]} not completed after {self.timeout}s"
        )

    def _download_video(self, outputs: dict, dest_path: str) -> str:
        """
        Find first video in outputs and download to dest_path.
        ComfyUI VHS_VideoCombine puts results under outputs[node_id]["videos"].
        """
        for node_id, node_out in outputs.items():
            for video_info in node_out.get("videos", []):
                params = {
                    "filename": video_info["filename"],
                    "subfolder": video_info.get("subfolder", ""),
                    "type": video_info.get("type", "output"),
                }
                resp = requests.get(
                    f"{self.server_url}/view",
                    params=params,
                    stream=True,
                    timeout=120,
                )
                resp.raise_for_status()
                with open(dest_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=65536):
                        f.write(chunk)
                return dest_path

        raise ValueError(
            f"No video found in ComfyUI outputs. Node keys: {list(outputs.keys())}"
        )

    # ------------------------------------------------------------------
    # Workflow building
    # ------------------------------------------------------------------

    def _build_workflow(self, image_filename: str, prompt: str) -> dict:
        """
        Deep-copy the template and inject image filename, prompt, and
        aspect-ratio dimensions.
        """
        wf = copy.deepcopy(self._workflow_template)
        w, h = _ASPECT_SIZES_480P.get(self.aspect_ratio, (480, 832))

        for node in wf.values():
            cls = node.get("class_type", "")
            inputs = node.get("inputs", {})
            title = node.get("_meta", {}).get("title", "").lower()

            if cls == "LoadImage":
                inputs["image"] = image_filename

            elif cls == "WanVideoImageEncode":
                inputs["generation_width"] = w
                inputs["generation_height"] = h

            elif cls == "WanVideoTextEncode":
                inputs["positive_prompt"] = prompt

            elif cls == "WanVideoSampler":
                inputs["seed"] = int(time.time() * 1000) % (2**32)

            # Generic CLIPTextEncode positive (for non-WanVideo workflows)
            elif cls == "CLIPTextEncode" and "positive" in title:
                inputs["text"] = prompt

        return wf

    def _set_model(self, model_name: str):
        """Override model filename in the workflow template."""
        for node in self._workflow_template.values():
            if node.get("class_type") == "WanVideoModelLoader":
                node["inputs"]["model"] = model_name
                print(f"[ComfyI2V] Model set to: {model_name}")
                return
        print(f"[ComfyI2V] Warning: WanVideoModelLoader node not found, model override ignored")


# ---------------------------------------------------------------------------
# Compatibility shim — mirrors FlowBotPool interface for main.py integration
# ---------------------------------------------------------------------------

class ComfyI2VPool:
    """
    Async-compatible wrapper around ComfyI2VClient.

    Mirrors FlowBotPool interface so main.py needs minimal changes:

        pool = ComfyI2VPool(
            server_url=config.get("comfy_server_url"),
            save_dir=...,
            aspect_ratio=...,
        )
        await pool.start_workers()
        videos = await pool.run_batch_parallel(image_data)
        await pool.stop_workers()
    """

    def __init__(
        self,
        server_url: str,
        save_dir: Optional[str] = None,
        aspect_ratio: str = "9:16",
        max_workers: int = 2,
        workflow_json_path: Optional[str] = None,
        model_name: Optional[str] = None,
        **_kwargs,  # absorbs unused FlowBotPool args (headless, max_browsers, etc.)
    ):
        self._client = ComfyI2VClient(
            server_url=server_url,
            save_dir=save_dir,
            aspect_ratio=aspect_ratio,
            max_workers=max_workers,
            workflow_json_path=workflow_json_path,
            model_name=model_name,
        )

    async def start_workers(self):
        if not self._client.ping():
            raise ConnectionError(
                f"ComfyUI server not reachable at {self._client.server_url}\n"
                "  RunPod: check pod is running and URL is https://POD_ID-8188.proxy.runpod.net\n"
                "  Vast.ai: check SSH tunnel or direct port is open"
            )
        print(f"[ComfyI2V] Connected to {self._client.server_url}")

    async def stop_workers(self):
        pass  # stateless HTTP client, nothing to tear down

    async def run_batch_parallel(self, image_data: list) -> list:
        import asyncio
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, self._client.run_batch_parallel, image_data
        )


# ---------------------------------------------------------------------------
# CLI test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python i2v_workflow_comfy.py <server_url> <image_path> [prompt]")
        print('  Example: python i2v_workflow_comfy.py "https://abc123-8188.proxy.runpod.net" photo.png "zoom in slowly"')
        sys.exit(1)

    server = sys.argv[1]
    img = sys.argv[2]
    txt = sys.argv[3] if len(sys.argv) > 3 else "smooth cinematic animation"

    client = ComfyI2VClient(server_url=server, save_dir="./test_output", aspect_ratio="9:16")

    if not client.ping():
        print(f"ERROR: Server not reachable at {server}")
        sys.exit(1)

    print(f"Server OK. Generating video from: {img}")
    result = client.run_single(img, index=0, prompt=txt)
    if result:
        print(f"\nSUCCESS: {result}")
    else:
        print("\nFAILED: no video returned")
        sys.exit(1)
