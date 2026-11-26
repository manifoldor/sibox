"""ComfyUI readiness inspection, frame relay, concatenation, and remote 2x upscaling."""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Callable, Optional
import urllib.error
import urllib.parse
import urllib.request
import uuid


DEFAULT_COMFY_URL = "http://127.0.0.1:8188"


def _http_json(url: str, payload: dict | None = None, timeout: float = 30.0) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} for {url}: {body[:400]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Cannot reach ComfyUI at {url}: {exc.reason}") from exc


def _run_cmd(cmd: list[str], capture: bool = False) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(cmd, check=True, text=True, capture_output=capture)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Required binary not found: {cmd[0]}") from exc
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").strip()
        raise RuntimeError(f"Command failed ({' '.join(cmd[:4])}): {stderr}") from exc


def probe_video(path: Path) -> dict:
    res = _run_cmd(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,r_frame_rate,width,height",
            "-of",
            "json",
            str(path),
        ],
        capture=True,
    )
    info = json.loads(res.stdout)
    streams = info.get("streams", [])
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not video_streams:
        raise RuntimeError(f"No video stream found in {path}")
    v = video_streams[0]
    duration = float(info.get("format", {}).get("duration", 0.0) or 0.0)
    return {
        "duration": duration,
        "fps": v.get("r_frame_rate", "24/1"),
        "width": int(v.get("width", 0) or 0),
        "height": int(v.get("height", 0) or 0),
        "has_audio": len(audio_streams) > 0,
    }


def _extract_combo_choices(obj_info: dict, node_name: str, input_key: str) -> list[str]:
    node = obj_info.get(node_name, {})
    req = node.get("input", {}).get("required", {})
    spec = req.get(input_key)
    if not spec or not isinstance(spec, list):
        return []
    first = spec[0]
    if isinstance(first, list):
        return [str(x) for x in first]
    if isinstance(first, str) and len(spec) > 1 and isinstance(spec[1], dict):
        return [str(x) for x in spec[1].get("options", [])]
    return []


def check_comfy_readiness(base_url: str = DEFAULT_COMFY_URL) -> dict:
    base_url = base_url.rstrip("/")
    stats = _http_json(f"{base_url}/system_stats", timeout=2.0)
    required_checks = [
        ("MiniMaxH3ImageToVideo", None, None),
        ("UNETLoader", "unet_name", "minimax_h3"),
        ("CLIPLoader", "clip_name", "qwen3vl_32b"),
        ("VAELoader", "vae_name", "minimax_h3"),
        ("UpscaleModelLoader", "model_name", "RealESRGAN_x2plus"),
    ]
    items = []
    ok = True
    for node_name, input_key, needle in required_checks:
        try:
            info = _http_json(f"{base_url}/object_info/{node_name}", timeout=5.0)
        except RuntimeError:
            info = {}
        if node_name not in info:
            ok = False
            items.append({"status": "missing", "label": f"node {node_name}"})
            continue
        if input_key and needle:
            choices = _extract_combo_choices(info, node_name, input_key)
            matched = [c for c in choices if needle.lower() in c.lower()]
            if matched:
                items.append({"status": "ok", "label": f"{node_name}.{input_key}: {', '.join(matched)}"})
            else:
                ok = False
                items.append({"status": "missing", "label": f"{node_name}.{input_key} missing '{needle}'"})
        else:
            items.append({"status": "ok", "label": f"node {node_name}"})

    sys_info = stats.get("system", {})
    devs = stats.get("devices", [])
    dev = devs[0] if devs else {}
    return {
        "ok": ok,
        "reachable": True,
        "version": sys_info.get("comfyui_version"),
        "pytorch_version": sys_info.get("pytorch_version"),
        "gpu_name": dev.get("name"),
        "vram_total_gib": round(dev.get("vram_total", 0) / (1024**3), 1) if dev else None,
        "vram_free_gib": round(dev.get("vram_free", 0) / (1024**3), 1) if dev else None,
        "items": items,
    }


def extract_last_frame(video_path: Path, out_png: Path) -> Path:
    if not video_path.is_file():
        raise RuntimeError(f"Video file not found: {video_path}")
    meta = probe_video(video_path)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        cmd = ["ffmpeg", "-v", "error", "-y"]
        if meta["duration"] > 1.0:
            cmd.extend(["-sseof", "-0.6"])
        cmd.extend(["-i", str(video_path), "-vsync", "0", str(tmp_dir / "tail_%05d.png")])
        _run_cmd(cmd)
        frames = sorted(tmp_dir.glob("tail_*.png"))
        if not frames:
            raise RuntimeError(f"No frames extracted from {video_path}")
        shutil.copy2(frames[-1], out_png)
    return out_png


def concat_videos(clips: list[Path], out_path: Path, crossfade: float = 0.0) -> Path:
    if len(clips) < 2:
        raise RuntimeError("Provide at least 2 video clips to concatenate.")
    for c in clips:
        if not c.is_file():
            raise RuntimeError(f"Clip not found: {c}")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if crossfade <= 0.0:
        with tempfile.TemporaryDirectory() as tmp:
            list_file = Path(tmp) / "concat.txt"
            lines = [f"file '{str(c.resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for c in clips]
            list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            _run_cmd(
                [
                    "ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", str(list_file), "-c", "copy", "-movflags", "+faststart", str(out_path),
                ]
            )
    else:
        metas = [probe_video(c) for c in clips]
        for c, m in zip(clips, metas):
            if m["duration"] <= crossfade:
                raise RuntimeError(f"Clip {c.name} ({m['duration']:.2f}s) <= crossfade ({crossfade:.2f}s)")
        all_audio = all(m["has_audio"] for m in metas)
        cmd = ["ffmpeg", "-v", "error", "-y"]
        for c in clips:
            cmd.extend(["-i", str(c)])
        filters = []
        v_prev = "[0:v]"
        acc = metas[0]["duration"]
        for idx in range(1, len(clips)):
            offset = acc - idx * crossfade
            v_out = f"[v{idx}]" if idx < len(clips) - 1 else "[vout]"
            filters.append(f"{v_prev}[{idx}:v]xfade=transition=fade:duration={crossfade:.3f}:offset={offset:.3f}{v_out}")
            v_prev = v_out
            acc += metas[idx]["duration"]
        if all_audio:
            a_prev = "[0:a]"
            for idx in range(1, len(clips)):
                a_out = f"[a{idx}]" if idx < len(clips) - 1 else "[aout]"
                filters.append(f"{a_prev}[{idx}:a]acrossfade=d={crossfade:.3f}{a_out}")
                a_prev = a_out
        cmd.extend(["-filter_complex", ";".join(filters), "-map", "[vout]"])
        if all_audio:
            cmd.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"])
        cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-movflags", "+faststart", str(out_path)])
        _run_cmd(cmd)
    return out_path


def _upload_image(base_url: str, image_path: Path, remote_name: str) -> str:
    boundary = f"----RelayBoundary{uuid.uuid4().hex}"
    mime_type = mimetypes.guess_type(str(image_path))[0] or "image/png"
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{remote_name}\"\r\n"
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8"),
        image_path.read_bytes(),
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base_url}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(len(body))},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60.0) as resp:
        return json.loads(resp.read().decode("utf-8"))["name"]


def _wait_prompt(base_url: str, prompt_id: str, timeout: float = 600.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hist = _http_json(f"{base_url}/history/{prompt_id}")
        if prompt_id in hist:
            entry = hist[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(f"ComfyUI prompt {prompt_id} failed: {status.get('messages')}")
            if status.get("completed", False) or entry.get("outputs"):
                return entry
        time.sleep(1.0)
    raise RuntimeError(f"Timed out waiting for ComfyUI prompt {prompt_id}")


def upscale_video_remote(
    in_video: Path,
    out_video: Path,
    *,
    base_url: str = DEFAULT_COMFY_URL,
    model_name: str = "RealESRGAN_x2plus.pth",
    batch_size: int = 16,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> Path:
    if not in_video.is_file():
        raise RuntimeError(f"Input video not found: {in_video}")
    base_url = base_url.rstrip("/")
    meta = probe_video(in_video)
    out_video.parent.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:8]
    client_id = f"sibox-relay-{run_id}"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        src_dir = tmp_path / "src"
        up_dir = tmp_path / "up"
        src_dir.mkdir()
        up_dir.mkdir()

        _run_cmd(["ffmpeg", "-v", "error", "-y", "-i", str(in_video), "-vsync", "0", str(src_dir / "frame_%06d.png")])
        frames = sorted(src_dir.glob("frame_*.png"))
        if not frames:
            raise RuntimeError("No frames extracted from input video.")

        total = len(frames)
        step = max(1, batch_size)
        for start in range(0, total, step):
            batch_frames = frames[start : start + step]
            graph: dict[str, dict] = {"1": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": model_name}}}
            save_nodes: list[tuple[str, Path]] = []
            for idx, frame_path in enumerate(batch_frames):
                gidx = start + idx + 1
                remote_name = _upload_image(base_url, frame_path, f"relay_{run_id}_{gidx:06d}.png")
                graph[f"load_{idx}"] = {"class_type": "LoadImage", "inputs": {"image": remote_name}}
                graph[f"up_{idx}"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["1", 0], "image": [f"load_{idx}", 0]}}
                graph[f"save_{idx}"] = {"class_type": "SaveImage", "inputs": {"images": [f"up_{idx}", 0], "filename_prefix": f"relay_up/{run_id}_{gidx:06d}"}}
                save_nodes.append((f"save_{idx}", up_dir / f"frame_{gidx:06d}.png"))

            res = _http_json(f"{base_url}/prompt", payload={"prompt": graph, "client_id": client_id})
            entry = _wait_prompt(base_url, res["prompt_id"])
            outputs = entry.get("outputs", {})
            for save_id, dest_png in save_nodes:
                images = outputs.get(save_id, {}).get("images", [])
                if not images:
                    raise RuntimeError(f"Missing output for {save_id}")
                params = urllib.parse.urlencode({"filename": images[0]["filename"], "subfolder": images[0].get("subfolder", ""), "type": images[0].get("type", "output")})
                with urllib.request.urlopen(f"{base_url}/view?{params}", timeout=60.0) as r:
                    dest_png.write_bytes(r.read())
            done = min(start + step, total)
            if progress_cb:
                progress_cb(done, total, f"远端 2x 超分进度 {done}/{total} 帧")

        encode_cmd = ["ffmpeg", "-v", "error", "-y", "-framerate", str(meta["fps"]), "-i", str(up_dir / "frame_%06d.png")]
        if meta["has_audio"]:
            encode_cmd.extend(["-i", str(in_video), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy", "-shortest"])
        encode_cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-movflags", "+faststart", str(out_video)])
        _run_cmd(encode_cmd)
    return out_video
