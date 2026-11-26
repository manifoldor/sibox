"""macOS Keychain & confined local secret storage for Sibox tokens."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any, Optional

from .config import DATA_DIR

ALLOWED_SECRET_KEYS = ("autodl_token", "hf_token")


class SecretStore:
    """Stores sensitive API tokens in macOS Keychain (with 0600 file fallback for Linux/tests)."""

    def __init__(
        self,
        service: str = "dev.sibox.secrets",
        backend: Optional[str] = None,
        file_path: Optional[Path] = None,
    ) -> None:
        self.service = service
        env_backend = os.environ.get("SIBOX_SECRET_BACKEND", "").strip().lower()
        chosen = (backend or env_backend).strip().lower()
        if chosen in {"file", "macos-keychain"}:
            self.backend = chosen
        elif sys.platform == "darwin" and Path("/usr/bin/security").is_file():
            self.backend = "macos-keychain"
        else:
            self.backend = "file"
        self.file_path = file_path or (DATA_DIR / ".secrets.json")

    @staticmethod
    def validate_key(key: str) -> str:
        clean = key.strip()
        if clean not in ALLOWED_SECRET_KEYS:
            raise ValueError(f"Unsupported secret key: {key}")
        return clean

    @staticmethod
    def mask(value: Optional[str]) -> str:
        if not value:
            return ""
        s = value.strip()
        if not s:
            return ""
        if len(s) <= 8:
            return "••••"
        return f"{s[:4]}••••{s[-4:]}"

    def _read_file_map(self) -> dict[str, str]:
        if not self.file_path.is_file():
            return {}
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): str(v) for k, v in raw.items() if isinstance(v, str) and v}
        except Exception:
            pass
        return {}

    def _write_file_map(self, data: dict[str, str]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.file_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(self.file_path, 0o600)
        except OSError:
            pass

    def get(self, key: str) -> Optional[str]:
        clean = self.validate_key(key)
        if self.backend == "file":
            val = self._read_file_map().get(clean, "").strip()
            return val or None

        try:
            res = subprocess.run(
                [
                    "/usr/bin/security",
                    "find-generic-password",
                    "-a",
                    clean,
                    "-s",
                    self.service,
                    "-w",
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                val = (res.stdout or "").strip()
                return val or None
        except Exception:
            pass
        return None

    def set(self, key: str, value: str) -> None:
        clean = self.validate_key(key)
        val = value.strip().replace("\r", "").replace("\n", "")
        if not val:
            self.delete(clean)
            return

        if self.backend == "file":
            data = self._read_file_map()
            data[clean] = val
            self._write_file_map(data)
            return

        # Pass password over stdin via `security -i` so it does not appear in process argv.
        cmd_line = " ".join(
            [
                "add-generic-password",
                "-U",
                "-a",
                shlex.quote(clean),
                "-s",
                shlex.quote(self.service),
                "-w",
                shlex.quote(val),
            ]
        )
        res = subprocess.run(
            ["/usr/bin/security", "-i"],
            input=cmd_line + "\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            res2 = subprocess.run(
                [
                    "/usr/bin/security",
                    "add-generic-password",
                    "-U",
                    "-a",
                    clean,
                    "-s",
                    self.service,
                    "-w",
                    val,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=5,
            )
            if res2.returncode != 0:
                err = (res2.stderr or res.stderr or "").strip() or "Failed to store secret in macOS Keychain"
                raise RuntimeError(err)

    def delete(self, key: str) -> bool:
        clean = self.validate_key(key)
        if self.backend == "file":
            data = self._read_file_map()
            existed = clean in data
            if existed:
                del data[clean]
                self._write_file_map(data)
            return existed

        try:
            res = subprocess.run(
                [
                    "/usr/bin/security",
                    "delete-generic-password",
                    "-a",
                    clean,
                    "-s",
                    self.service,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            return res.returncode == 0
        except Exception:
            return False

    def status(self) -> dict[str, Any]:
        keys_info: dict[str, dict[str, Any]] = {}
        for k in ALLOWED_SECRET_KEYS:
            val = self.get(k)
            keys_info[k] = {
                "configured": bool(val),
                "masked": self.mask(val),
            }
        return {
            "backend": self.backend,
            "service": self.service,
            "keys": keys_info,
        }

    def known_secret_values(self) -> list[str]:
        vals: list[str] = []
        for k in ALLOWED_SECRET_KEYS:
            v = self.get(k)
            if v and len(v) >= 4:
                vals.append(v)
        return vals
