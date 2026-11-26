"""Multimodal Artifact Vault scanner & metadata filter across Sibox profiles."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .config import ARTIFACTS_DIR
from .profiles import ProfileRegistry


MODALITY_EXTS: dict[str, tuple[str, str]] = {
    ".mp4": ("video", "视频"),
    ".mov": ("video", "视频"),
    ".webm": ("video", "视频"),
    ".mkv": ("video", "视频"),
    ".gif": ("video", "视频"),
    ".png": ("image", "图像"),
    ".jpg": ("image", "图像"),
    ".jpeg": ("image", "图像"),
    ".webp": ("image", "图像"),
    ".wav": ("audio", "音频"),
    ".mp3": ("audio", "音频"),
    ".flac": ("audio", "音频"),
    ".m4a": ("audio", "音频"),
    ".ply": ("3d", "3D 模型"),
    ".glb": ("3d", "3D 模型"),
    ".gltf": ("3d", "3D 模型"),
    ".obj": ("3d", "3D 模型"),
    ".safetensors": ("weights", "模型权重"),
    ".pt": ("weights", "模型权重"),
    ".onnx": ("weights", "模型权重"),
    ".bin": ("weights", "模型权重"),
    ".srt": ("docs", "文档"),
    ".md": ("docs", "文档"),
    ".json": ("docs", "文档"),
    ".jsonl": ("docs", "文档"),
}


def _human_size(size: int) -> str:
    val = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} B" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{size} B"


def summarize_artifacts(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute count, total size, and sorted distinct tags for the artifact list."""
    total_bytes = sum(int(item.get("size_bytes") or 0) for item in items)
    tag_set: set[str] = set()
    for item in items:
        for t in item.get("tags") or ():
            clean = str(t).strip()
            if clean:
                tag_set.add(clean)
    return {
        "count": len(items),
        "total_bytes": total_bytes,
        "total_human": _human_size(total_bytes),
        "all_tags": sorted(tag_set, key=str.lower),
    }


def scan_artifacts(
    registry: ProfileRegistry,
    modality_filter: str = "all",
    query: str = "",
    tag: str = "",
    meta_map: Optional[dict[str, dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    q_clean = query.strip().lower()
    tag_clean = tag.strip().lower()
    meta_lookup = meta_map or {}

    for fpath in ARTIFACTS_DIR.rglob("*"):
        if not fpath.is_file() or fpath.name.startswith("."):
            continue
        ext = fpath.suffix.lower()
        mod_key, mod_label = MODALITY_EXTS.get(ext, ("docs", "文档"))
        if modality_filter != "all" and mod_key != modality_filter:
            continue

        rel = fpath.relative_to(ARTIFACTS_DIR).as_posix()
        parts = rel.split("/")
        profile_id = parts[0] if len(parts) > 1 else "general"
        profile = registry.get(profile_id)
        profile_name = profile.name if profile else profile_id
        post_actions = profile.post_actions if profile else ["在 Finder 中显示"]

        stat = fpath.stat()
        srt_companion = fpath.with_suffix(".srt") if mod_key == "audio" else None
        has_srt = bool(srt_companion and srt_companion.is_file())

        meta_desc = f"{ext.lstrip('.').upper() or 'FILE'} · {_human_size(stat.st_size)}"
        if has_srt:
            meta_desc += " · 含 .srt 字幕"

        stored = meta_lookup.get(rel) or {}
        tags = [str(t).strip() for t in (stored.get("tags") or []) if str(t).strip()]
        notes = str(stored.get("notes") or "")
        prompt = str(stored.get("prompt") or "")
        seed = str(stored.get("seed") or "")
        provider_id = str(stored.get("provider_id") or "")
        accelerator = str(stored.get("accelerator") or "")

        if tag_clean and tag_clean not in [t.lower() for t in tags]:
            continue

        if q_clean:
            haystack = " ".join([fpath.name, profile_name, rel, " ".join(tags), notes, prompt]).lower()
            if q_clean not in haystack:
                continue

        items.append(
            {
                "id": rel,
                "rel_path": rel,
                "name": fpath.name,
                "ext": ext,
                "profile_id": profile_id,
                "profile_name": profile_name,
                "type_key": mod_key,
                "type_label": mod_label,
                "size_bytes": stat.st_size,
                "size_human": _human_size(stat.st_size),
                "mtime": stat.st_mtime,
                "time_str": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "media_url": f"/media/{rel}",
                "local_path": str(fpath),
                "has_srt": has_srt,
                "meta": meta_desc,
                "actions": post_actions,
                "tags": tags,
                "notes": notes,
                "prompt": prompt,
                "seed": seed,
                "provider_id": provider_id,
                "accelerator": accelerator,
            }
        )

    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items
