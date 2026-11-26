"""Automated M1 verification suite for Sibox (isolated Keychain file mock, zero real VM/SSH mutation)."""

from __future__ import annotations

import asyncio
from datetime import datetime
import io
import json
import os
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import httpx
from fastapi.testclient import TestClient

os.environ.setdefault("SIBOX_SECRET_BACKEND", "file")

from core.artifacts import scan_artifacts, summarize_artifacts
from core.autostart import disable_autostart, enable_autostart, get_autostart_status
from core.cli import collect_doctor_report
from core.cli import main as cli_main
from core.colab_auth import ColabAuthManager, extract_auth_code, is_auth_required_error
from core.config import ARTIFACTS_DIR, BASE_DIR, PROFILES_DIR, SIBOX_VERSION, STAGING_DIR, SiboxSettings
from core.diagnostics import build_diagnostics_bundle
from core.ledger import CostLedger, LedgerEntry
from core.manager import SiboxManager
from core.mcp_installer import inspect_mcp_clients, install_mcp_client
from core.profiles import PortSpec, ProfileRegistry
from core.secrets import SecretStore
from core.security import check_exec_safety
from core.store import SiboxStore
from core.tunnel import TunnelManager
from mcp_server.server import mcp as sibox_mcp
from providers.autodl import AutoDLProvider
from providers.colab import ColabProvider
from providers.ssh_host import SSHHostProvider
import studio.server as server_mod
from studio.server import app


class TestSiboxM1Architecture(unittest.TestCase):
    @classmethod
    def tearDownClass(cls) -> None:
        server_mod.manager.store.close()

    def test_all_seven_profiles_resolve_colab_autodl_and_ssh_paths(self) -> None:
        reg = ProfileRegistry(PROFILES_DIR)
        profiles = reg.list()
        self.assertEqual(len(profiles), 7)
        expected_ids = [
            "comfyui",
            "llm-serve",
            "llm-finetune",
            "robotics-sim",
            "remote-dev",
            "audio-studio",
            "spatial-3d",
        ]
        self.assertEqual([p.id for p in profiles], expected_ids)

        for p in profiles:
            self.assertTrue(p.bootstrap_path().is_file(), f"Missing bootstrap for {p.id}")
            local_ports = [pt.local for pt in p.ports]
            self.assertNotIn(7870, local_ports)
            self.assertNotIn(7860, local_ports)
            self.assertTrue(p.resolve_remote_output_dir("/content").startswith("/content/"))
            ssh_out = p.resolve_remote_output_dir("/home/demo/sibox")
            self.assertTrue(ssh_out.startswith("/home/demo/sibox/"), f"{p.id} bad ssh out: {ssh_out}")
            autodl_out = p.resolve_remote_output_dir("/root/autodl-tmp/sibox")
            self.assertTrue(autodl_out.startswith("/root/autodl-tmp/sibox/"), f"{p.id} bad autodl out: {autodl_out}")
            env = p.build_env_overrides(
                {},
                remote_root="/root/autodl-tmp/sibox",
                is_colab=False,
                smoke=True,
                provider_id="autodl",
            )
            self.assertEqual(env["SIBOX_IS_COLAB"], "0")
            self.assertEqual(env["SIBOX_SMOKE"], "1")
            self.assertEqual(env["SIBOX_PROVIDER"], "autodl")
            self.assertEqual(env["HF_HOME"], "/root/autodl-tmp/sibox/.cache/huggingface")
            self.assertEqual(env["SIBOX_PID_FILE"], "/root/autodl-tmp/sibox/.sibox_pids")

    def test_colab_gpu_and_tpu_allocate_commands(self) -> None:
        colab = ColabProvider(colab_bin="/usr/local/bin/colab")
        self.assertEqual(
            colab.build_allocate_cmd("s1", "G4"),
            ["/usr/local/bin/colab", "new", "-s", "s1", "--gpu", "G4"],
        )
        self.assertEqual(
            colab.build_allocate_cmd("s2", "V6E1"),
            ["/usr/local/bin/colab", "new", "-s", "s2", "--tpu", "V6E1"],
        )

    def test_ssh_host_provider_safety_and_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "ssh_config"
            cfg.write_text("Host gpu-node-1\nHost gpu-node-2\nHost colab-g4\nHost *\n", encoding="utf-8")
            ssh_prov = SSHHostProvider(ssh_config_path=cfg)
            info = ssh_prov.info()
            self.assertEqual(info.status, "active")
            self.assertFalse(info.capabilities.ephemeral_vm)
            self.assertFalse(info.capabilities.supports_billing)
            self.assertEqual(ssh_prov.detected_hosts(), ["gpu-node-1", "gpu-node-2"])
            self.assertEqual(ssh_prov.ssh_target("gpu-node-1"), "gpu-node-1")

            rel_cmd = ssh_prov.build_release_cmd("/home/demo/sibox")
            self.assertIn(".sibox_pids", rel_cmd)
            self.assertIn("kill", rel_cmd)
            for forbidden in ("shutdown", "reboot", "poweroff", "halt", "init 0"):
                self.assertNotIn(forbidden, rel_cmd)

    def test_secret_store_file_backend_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sec_path = Path(tmp) / ".secrets.json"
            ss = SecretStore(backend="file", file_path=sec_path)
            self.assertEqual(ss.backend, "file")
            self.assertIsNone(ss.get("autodl_token"))

            ss.set("autodl_token", "autodl_secret_token_987654")
            ss.set("hf_token", "hf_abcdef123456")
            self.assertEqual(ss.get("autodl_token"), "autodl_secret_token_987654")
            self.assertEqual(ss.mask(ss.get("autodl_token")), "auto••••7654")
            st = ss.status()
            self.assertTrue(st["keys"]["autodl_token"]["configured"])
            self.assertTrue(st["keys"]["hf_token"]["configured"])
            self.assertEqual(os.stat(sec_path).st_mode & 0o777, 0o600)

            self.assertTrue(ss.delete("autodl_token"))
            self.assertIsNone(ss.get("autodl_token"))

    def test_sqlite_store_migration_and_dual_currency_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Seed legacy files
            (tdir / "ledger.jsonl").write_text(
                json.dumps(
                    {
                        "ts": "2026-11-24 12:00:00",
                        "date": datetime.now().date().isoformat(),
                        "session_name": "sibox-comfyui",
                        "profile_id": "comfyui",
                        "profile_name": "ComfyUI",
                        "accelerator": "G4",
                        "duration_sec": 600,
                        "cu_spent": 1.67,
                        "mode": "interactive",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            (tdir / "jobs.json").write_text(
                json.dumps(
                    [
                        {
                            "id": "JOB-ABCD",
                            "profile_id": "comfyui",
                            "profile_name": "ComfyUI",
                            "provider_id": "colab",
                            "accelerator": "G4",
                            "status": "done",
                            "progress": 100,
                            "created_at": "2026-11-24 12:00",
                        }
                    ]
                ),
                encoding="utf-8",
            )

            store = SiboxStore(db_path=tdir / "sibox.db")
            migrated = store.migrate_legacy_files(tdir)
            self.assertEqual(migrated["ledger"], 1)
            self.assertEqual(migrated["jobs"], 1)
            # Idempotent re-run must not duplicate
            self.assertEqual(store.migrate_legacy_files(tdir), {"ledger": 0, "jobs": 0})

            store.set_active_session({"provider_id": "autodl", "session_name": "sibox-comfyui", "accelerator": "RTX-4090"})
            self.assertEqual(store.get_active_session()["accelerator"], "RTX-4090")
            store.clear_active_session()
            self.assertIsNone(store.get_active_session())

            ledger = CostLedger(store=store)
            ledger.record(
                LedgerEntry(
                    ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    date=datetime.now().date().isoformat(),
                    provider_id="autodl",
                    session_name="sibox-llm",
                    profile_id="llm-serve",
                    profile_name="vLLM",
                    accelerator="RTX-4090",
                    duration_sec=1800,
                    cu_spent=0.0,
                    amount=1.09,
                    currency="CNY",
                    mode="interactive",
                )
            )
            summary = ledger.summary()
            self.assertEqual(summary["total_7d"], 1.67)
            self.assertEqual(summary["total_7d_cny"], 1.09)
            self.assertEqual(len(summary["recent"]), 2)
            store.close()

    def test_autodl_provider_mock_lifecycle_and_temp_rsync_cfg(self) -> None:
        calls: list[tuple[str, str, dict]] = []
        poll_count = {"snapshot": 0}

        def _handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8")) if request.content else {}
            calls.append((request.method, request.url.path, body))
            assert request.headers.get("Authorization") == "test_autodl_tok_123"

            if request.url.path == "/api/v1/dev/wallet/balance":
                return httpx.Response(200, json={"code": "Success", "data": {"assets": 125500, "voucher_balance": 10000}})
            if request.url.path == "/api/v1/dev/instance/pro/list":
                return httpx.Response(200, json={"code": "Success", "data": {"list": []}})
            if request.url.path == "/api/v1/dev/instance/pro/create":
                return httpx.Response(200, json={"code": "Success", "data": {"instance_uuid": "pro-999111"}})
            if request.url.path == "/api/v1/dev/instance/pro/snapshot":
                poll_count["snapshot"] += 1
                if poll_count["snapshot"] == 1:
                    return httpx.Response(200, json={"code": "Success", "data": {"instance_uuid": "pro-999111", "status": "starting"}})
                return httpx.Response(
                    200,
                    json={
                        "code": "Success",
                        "data": {
                            "instance_uuid": "pro-999111",
                            "status": "running",
                            "gpu_name": "RTX 4090",
                            "region_name": "westDC3",
                            "ssh_command": "ssh -p 38421 root@region-41.autodl.com",
                            "charge_price": 2180,
                        },
                    },
                )
            if request.url.path in {"/api/v1/dev/instance/pro/power_off", "/api/v1/dev/instance/pro/release"}:
                return httpx.Response(200, json={"code": "Success", "data": {}})
            return httpx.Response(404, json={"code": "NotFound", "msg": "unknown endpoint"})

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            ss = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            ss.set("autodl_token", "test_autodl_tok_123")
            store = SiboxStore(db_path=tdir / "sibox.db")
            prov = AutoDLProvider(
                secret_store=ss,
                settings_getter=lambda: SiboxSettings(),
                store=store,
                transport=httpx.MockTransport(_handler),
                poll_interval_sec=0.01,
            )

            async def _run_lifecycle() -> None:
                bill = await prov.get_billing()
                self.assertEqual(bill.balance, 125.5)
                self.assertEqual(bill.unit, "CNY")

                rc, out = await prov.allocate("sibox-comfyui", "RTX-4090")
                self.assertEqual(rc, 0, out)
                self.assertIn("region-41.autodl.com:38421", out)
                self.assertEqual(prov.remote_root("sibox-comfyui"), "/root/autodl-tmp/sibox")
                self.assertEqual(prov.ssh_target("sibox-comfyui"), "root@region-41.autodl.com")

                ssh_args = prov.ssh_base_args("sibox-comfyui")
                self.assertIn("-p", ssh_args)
                self.assertIn("38421", ssh_args)

                tm = TunnelManager()
                tmp_cfg = tm._write_temp_ssh_config(prov, "sibox-comfyui")
                try:
                    cfg_txt = tmp_cfg.read_text(encoding="utf-8")
                    self.assertIn("Port 38421", cfg_txt)
                    self.assertIn("IdentityFile", cfg_txt)
                    self.assertIn("Host region-41.autodl.com", cfg_txt)
                finally:
                    tmp_cfg.unlink(missing_ok=True)

                rc_off, _ = await prov.stop("sibox-comfyui", release=False)
                self.assertEqual(rc_off, 0)
                self.assertFalse(any(p == "/api/v1/dev/instance/pro/release" for _, p, _ in calls))

                # Ensure release=True triggers power_off -> release
                rc_rel, _ = await prov.stop("sibox-comfyui", release=True)
                self.assertEqual(rc_rel, 0)
                self.assertTrue(any(p == "/api/v1/dev/instance/pro/release" for _, p, _ in calls))

            asyncio.run(_run_lifecycle())
            store.close()

    def test_multiplexed_ssh_and_portable_openrsync_commands(self) -> None:
        ssh_prov = SSHHostProvider()
        tm = TunnelManager()
        ports = [
            PortSpec(local=8080, remote=8080, label="Viser"),
            PortSpec(local=8888, remote=8888, label="Jupyter"),
        ]
        cmd = tm.build_ssh_cmd(ssh_prov, "gpu-node-1", ports)
        self.assertEqual(cmd[-1], "gpu-node-1")
        self.assertIn("-M", cmd)
        self.assertIn("-S", cmd)
        self.assertEqual(cmd.count("-L"), 2)

        sock = Path("/tmp/sibox-cm-gpu-node-1.sock")
        pull_cmd = tm.build_rsync_pull_cmd(
            ssh_prov, "gpu-node-1", "/home/demo/sibox/out", Path("/tmp/local_out"), control_sock=sock
        )
        self.assertEqual(pull_cmd[0], "rsync")
        self.assertIn("-az", pull_cmd)
        self.assertIn("--partial", pull_cmd)
        self.assertIn("--stats", pull_cmd)
        self.assertNotIn("--mkpath", " ".join(pull_cmd))
        self.assertNotIn("--info=progress2", " ".join(pull_cmd))
        self.assertIn("ssh -S /tmp/sibox-cm-gpu-node-1.sock", pull_cmd)
        self.assertEqual(pull_cmd[-2], "gpu-node-1:/home/demo/sibox/out/")

        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "sample.wav"
            f.write_bytes(b"RIFF")
            push_cmd = tm.build_rsync_push_cmd(
                ssh_prov, "gpu-node-1", f, "/home/demo/sibox/inputs", control_sock=sock
            )
            self.assertEqual(push_cmd[-1], "gpu-node-1:/home/demo/sibox/inputs/")
            self.assertEqual(push_cmd[-2], str(f))

    def test_mcp_server_registers_ten_tools(self) -> None:
        tools = asyncio.run(sibox_mcp.list_tools())
        names = {t.name for t in tools}
        expected = {
            "sibox_status",
            "sibox_list_providers",
            "sibox_list_profiles",
            "sibox_launch_profile",
            "sibox_submit_batch_job",
            "sibox_job_status",
            "sibox_sync_artifacts",
            "sibox_list_artifacts",
            "sibox_stop_runtime",
            "sibox_remote_exec",
        }
        self.assertEqual(names, expected)

    def test_reattach_active_session_and_diagnostics_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            ss = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            ss.set("autodl_token", "SUPER_SECRET_AUTODL_XYZ")
            ss.set("hf_token", "hf_SuperSecretToken987654")
            store = SiboxStore(db_path=tdir / "sibox.db")

            def _mock_handler(request: httpx.Request) -> httpx.Response:
                if request.url.path == "/api/v1/dev/instance/pro/list":
                    return httpx.Response(
                        200,
                        json={
                            "code": "Success",
                            "data": {
                                "list": [
                                    {
                                        "instance_uuid": "pro-live-1",
                                        "instance_name": "sibox-comfyui",
                                        "status": "running",
                                        "gpu_name": "RTX 4090",
                                        "proxy_host": "region-9.autodl.com",
                                        "ssh_port": 40001,
                                    }
                                ]
                            },
                        },
                    )
                if request.url.path == "/api/v1/dev/instance/pro/snapshot":
                    return httpx.Response(
                        200,
                        json={
                            "code": "Success",
                            "data": {
                                "instance_uuid": "pro-live-1",
                                "instance_name": "sibox-comfyui",
                                "status": "running",
                                "gpu_name": "RTX 4090",
                                "proxy_host": "region-9.autodl.com",
                                "ssh_port": 40001,
                            },
                        },
                    )
                if request.url.path == "/api/v1/dev/wallet/balance":
                    return httpx.Response(200, json={"code": "Success", "data": {"assets": 50000, "voucher_balance": 0}})
                return httpx.Response(200, json={"code": "Success", "data": {}})

            autodl = AutoDLProvider(
                secret_store=ss,
                settings_getter=lambda: SiboxSettings(),
                store=store,
                transport=httpx.MockTransport(_mock_handler),
            )
            mgr = SiboxManager(store=store, secrets=ss, autodl_provider=autodl)
            mgr.append_log("sibox", "Leaky line token=SUPER_SECRET_AUTODL_XYZ hf=hf_SuperSecretToken987654")
            self.assertNotIn("SUPER_SECRET_AUTODL_XYZ", mgr.logs[-1]["line"])
            self.assertNotIn("hf_SuperSecretToken987654", mgr.logs[-1]["line"])

            store.set_active_session(
                {
                    "provider_id": "autodl",
                    "profile_id": "comfyui",
                    "accelerator": "RTX-4090",
                    "session_name": "sibox-comfyui",
                    "started_at": 1700000000.0,
                }
            )
            res = asyncio.run(mgr.reattach_active_session())
            self.assertTrue(res["reattached"])
            self.assertEqual(mgr.active_provider_id, "autodl")
            self.assertEqual(mgr.active_accelerator, "RTX-4090")

            bundle_bytes = build_diagnostics_bundle(mgr)
            with zipfile.ZipFile(io.BytesIO(bundle_bytes), "r") as zf:
                names = set(zf.namelist())
                self.assertIn("system_info.json", names)
                self.assertIn("recent_logs.txt", names)
                for member in names:
                    txt = zf.read(member).decode("utf-8")
                    self.assertNotIn("SUPER_SECRET_AUTODL_XYZ", txt)
                    self.assertNotIn("hf_SuperSecretToken987654", txt)
            store.close()

    def test_exec_safety_and_fastapi_security_middleware(self) -> None:
        self.assertIsNotNone(check_exec_safety("shutdown -h now", provider_id="ssh_host"))
        self.assertIsNotNone(check_exec_safety("rm -rf /", provider_id="colab", block_dangerous=True))
        self.assertIsNone(check_exec_safety("nvidia-smi", provider_id="autodl", block_dangerous=True))

        client = TestClient(app)

        # Health endpoint open on allowed Host, forbidden on spoofed Host
        self.assertEqual(client.get("/api/health").status_code, 200)
        self.assertEqual(client.get("/api/health", headers={"Host": "evil.example:7870"}).status_code, 403)

        # Unauthenticated API access must fail with 401
        self.assertEqual(client.get("/api/settings").status_code, 401)
        self.assertEqual(client.post("/api/runtime/exec", json={"command": "ls"}).status_code, 401)

        # Cross-origin mutation must fail with 403
        token = app.state.api_token
        self.assertEqual(
            client.post(
                "/api/providers/select",
                json={"provider_id": "colab"},
                headers={"X-Sibox-Token": token, "Origin": "https://attacker.example"},
            ).status_code,
            403,
        )

        # Fetching / sets HttpOnly session cookie and serves M3 Light shell without external CDNs
        r_home = client.get("/")
        self.assertEqual(r_home.status_code, 200)
        self.assertIn("style.css?v=14", r_home.text)
        self.assertIn("i18n.js?v=7", r_home.text)
        self.assertIn("viewer3d.js?v=3", r_home.text)
        self.assertIn("app.js?v=18", r_home.text)
        self.assertNotIn("gstatic.com", r_home.text)

        # Providers now include colab, autodl, ssh_host all active
        r_prov = client.get("/api/providers", headers={"X-Sibox-Token": token})
        self.assertEqual(r_prov.status_code, 200)
        pdata = r_prov.json()
        by_id = {p["id"]: p for p in pdata["providers"]}
        self.assertEqual(by_id["colab"]["status"], "active")
        self.assertEqual(by_id["autodl"]["status"], "active")
        self.assertEqual(by_id["ssh_host"]["status"], "active")
        self.assertGreaterEqual(len(pdata["autodl_accelerators"]), 6)

        # Provider toggle roundtrip -> restore colab
        self.assertEqual(client.post("/api/providers/select", json={"provider_id": "autodl"}).status_code, 200)
        self.assertEqual(client.post("/api/providers/select", json={"provider_id": "ssh_host"}).status_code, 200)
        self.assertEqual(client.post("/api/providers/select", json={"provider_id": "colab"}).status_code, 200)

        # Upload staging test + path traversal rejection + cleanup
        staged_target = STAGING_DIR / "comfyui" / "_unit_test_upload.txt"
        try:
            r_up = client.post(
                "/api/sync/upload",
                data={"profile_id": "comfyui"},
                files=[("files", ("_unit_test_upload.txt", b"hello sibox", "text/plain"))],
            )
            self.assertEqual(r_up.status_code, 200)
            self.assertTrue(staged_target.is_file())

            r_bad_up = client.post(
                "/api/sync/upload",
                data={"profile_id": "comfyui"},
                files=[("files", ("../escape.txt", b"bad", "text/plain"))],
            )
            self.assertEqual(r_bad_up.status_code, 400)
        finally:
            staged_target.unlink(missing_ok=True)

        # Diagnostics bundle download check
        r_diag = client.get("/api/diagnostics/bundle", headers={"X-Sibox-Token": token})
        self.assertEqual(r_diag.status_code, 200)
        self.assertEqual(r_diag.headers.get("content-type"), "application/zip")

        # Media confinement
        self.assertEqual(client.get("/media/..%2Fsibox.sh", headers={"X-Sibox-Token": token}).status_code, 400)

        # M2 Onboarding, constraints, autostart, and dry-run MCP endpoints
        r_ob = client.get("/api/onboarding/status", headers={"X-Sibox-Token": token})
        self.assertEqual(r_ob.status_code, 200)
        ob = r_ob.json()
        self.assertEqual(ob["version"], SIBOX_VERSION)
        self.assertIn("mcp_clients", ob)
        self.assertIn("autostart", ob)

        r_cons = client.get("/api/profiles/comfyui/constraints", headers={"X-Sibox-Token": token})
        self.assertEqual(r_cons.status_code, 200)
        self.assertGreaterEqual(r_cons.json()["count"], 5)

        r_dry_mcp = client.post(
            "/api/mcp/install",
            json={"client_id": "antigravity", "dry_run": True},
            headers={"X-Sibox-Token": token},
        )
        self.assertEqual(r_dry_mcp.status_code, 200)
        self.assertTrue(r_dry_mcp.json()["result"]["dry_run"])

        r_auto = client.get("/api/autostart", headers={"X-Sibox-Token": token})
        self.assertEqual(r_auto.status_code, 200)
        self.assertIn("enabled", r_auto.json())

    def test_mcp_installer_merge_backup_dry_run_and_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            cfg = tdir / "mcp_config.json"
            cfg.write_text(
                json.dumps({"mcpServers": {"comfy-mcp": {"command": "/usr/local/bin/comfy-mcp"}}}),
                encoding="utf-8",
            )

            dry = install_mcp_client("antigravity", dry_run=True, path_override=cfg)
            self.assertTrue(dry["dry_run"])
            self.assertFalse((tdir / "mcp_config.json.bak").exists())
            self.assertNotIn("sibox-mcp", json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"])

            res = install_mcp_client("antigravity", dry_run=False, path_override=cfg)
            self.assertTrue(res["ok"])
            self.assertTrue((tdir / "mcp_config.json.bak").is_file())
            updated = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertIn("comfy-mcp", updated["mcpServers"])
            self.assertIn("sibox-mcp", updated["mcpServers"])

            inspected = inspect_mcp_clients({"antigravity": ("Antigravity", cfg)})
            self.assertTrue(inspected[0]["registered"])
            self.assertEqual(inspected[0]["server_count"], 2)

            bad = tdir / "bad_mcp.json"
            bad.write_text("{broken json", encoding="utf-8")
            with self.assertRaises(ValueError):
                install_mcp_client("cursor", path_override=bad)

    def test_launchagent_autostart_plist_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plist_file = Path(tmp) / "dev.sibox.studio.plist"
            st0 = get_autostart_status(plist_path=plist_file)
            self.assertFalse(st0["enabled"])

            st1 = enable_autostart(plist_path=plist_file, program_args=["/Applications/Sibox.app/Contents/MacOS/Sibox"])
            self.assertTrue(st1["enabled"])
            self.assertTrue(plist_file.is_file())
            parsed = plistlib.loads(plist_file.read_bytes())
            self.assertEqual(parsed["Label"], "dev.sibox.studio")
            self.assertTrue(parsed["RunAtLoad"])

            st2 = disable_autostart(plist_path=plist_file)
            self.assertFalse(st2["enabled"])
            self.assertFalse(plist_file.exists())

    def test_all_profiles_have_locked_constraints_and_bootstrap_hooks(self) -> None:
        reg = ProfileRegistry(PROFILES_DIR)
        for p in reg.list():
            cp = p.constraints_path()
            self.assertIsNotNone(cp, f"Missing constraints.txt for {p.id}")
            assert cp is not None
            self.assertTrue(cp.is_file())
            self.assertGreaterEqual(p.constraints_count(), 5, f"Too few constraints in {p.id}")
            env = p.build_env_overrides({}, constraints_remote_path=f"/content/sibox_constraints_{p.id}.txt")
            self.assertEqual(env["SIBOX_PINNED_DEPS"], "1")
            self.assertEqual(env["SIBOX_CONSTRAINTS_FILE"], f"/content/sibox_constraints_{p.id}.txt")
            boot_txt = p.bootstrap_path().read_text(encoding="utf-8")
            self.assertIn("SIBOX_CONSTRAINTS_FILE", boot_txt)
            self.assertIn("SIBOX_PINNED_DEPS", boot_txt)

    def test_cli_version_and_doctor(self) -> None:
        self.assertEqual(cli_main(["version"]), 0)
        rep = collect_doctor_report()
        self.assertEqual(rep["sibox_version"], SIBOX_VERSION)
        self.assertIn("tools", rep)
        self.assertIn("colab_auth", rep)
        self.assertIn("state", rep["colab_auth"])
        self.assertIn("mcp_clients", rep)
        self.assertIn("autostart", rep)

    def test_artifact_meta_crud_search_tag_and_delete_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SiboxStore(Path(tmp) / "m3_meta.db")
            meta = store.upsert_artifact_meta(
                "comfyui/_unit_test_hero.glb",
                tags=["3d", "hero"],
                notes="Offline GLB verification mesh",
                prompt="studio isometric chair",
                seed="42",
                provider_id="colab",
                accelerator="L4",
            )
            self.assertEqual(meta["tags"], ["3d", "hero"])
            self.assertEqual(meta["seed"], "42")
            self.assertIn("comfyui/_unit_test_hero.glb", store.list_artifact_meta())
            self.assertTrue(store.delete_artifact_meta("comfyui/_unit_test_hero.glb"))
            self.assertNotIn("comfyui/_unit_test_hero.glb", store.list_artifact_meta())
            store.close()

        reg = ProfileRegistry(PROFILES_DIR)
        tmp_dir = ARTIFACTS_DIR / "comfyui"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        rel_path = "comfyui/_unit_test_cube.obj"
        obj_file = tmp_dir / "_unit_test_cube.obj"
        client = TestClient(app)
        token = app.state.api_token
        try:
            obj_file.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8")

            r_meta = client.post(
                "/api/artifacts/meta",
                json={
                    "rel_path": rel_path,
                    "tags": ["mesh", "unit-test"],
                    "notes": "M3 unit test obj",
                    "prompt": "triangle prompt",
                    "seed": "777",
                },
                headers={"X-Sibox-Token": token},
            )
            self.assertEqual(r_meta.status_code, 200)
            self.assertEqual(r_meta.json()["meta"]["tags"], ["mesh", "unit-test"])

            r_list = client.get(
                "/api/artifacts",
                params={"modality": "3d", "q": "triangle", "tag": "unit-test"},
                headers={"X-Sibox-Token": token},
            )
            self.assertEqual(r_list.status_code, 200)
            payload = r_list.json()
            self.assertGreaterEqual(payload["summary"]["count"], 1)
            self.assertIn("unit-test", payload["summary"]["all_tags"])
            found = [item for item in payload["artifacts"] if item["rel_path"] == rel_path]
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["notes"], "M3 unit test obj")

            items = scan_artifacts(reg, modality_filter="3d", query="_unit_test_cube")
            self.assertEqual(len(items), 1)
            summary = summarize_artifacts(items)
            self.assertEqual(summary["count"], 1)

            # Path traversal delete must be rejected with 400
            self.assertEqual(
                client.delete("/api/artifacts/..%2Fsibox.sh", headers={"X-Sibox-Token": token}).status_code,
                400,
            )

            r_del = client.delete(f"/api/artifacts/{rel_path}", headers={"X-Sibox-Token": token})
            self.assertEqual(r_del.status_code, 200)
            self.assertFalse(obj_file.exists())

            r_del_missing = client.delete(f"/api/artifacts/{rel_path}", headers={"X-Sibox-Token": token})
            self.assertEqual(r_del_missing.status_code, 404)
        finally:
            if obj_file.exists():
                client.delete(f"/api/artifacts/{rel_path}", headers={"X-Sibox-Token": token})
            obj_file.unlink(missing_ok=True)

    def test_ui_language_setting_and_oss_release_files(self) -> None:
        client = TestClient(app)
        token = app.state.api_token
        r_cur = client.get("/api/settings", headers={"X-Sibox-Token": token})
        self.assertEqual(r_cur.status_code, 200)
        original_lang = r_cur.json().get("ui_language", "zh")
        try:
            r_en = client.post(
                "/api/settings",
                json={"ui_language": "en"},
                headers={"X-Sibox-Token": token},
            )
            self.assertEqual(r_en.status_code, 200)
            self.assertEqual(r_en.json()["ui_language"], "en")

            r_zh = client.post(
                "/api/settings",
                json={"ui_language": "zh"},
                headers={"X-Sibox-Token": token},
            )
            self.assertEqual(r_zh.status_code, 200)
            self.assertEqual(r_zh.json()["ui_language"], "zh")
        finally:
            client.post(
                "/api/settings",
                json={"ui_language": original_lang},
                headers={"X-Sibox-Token": token},
            )

        required_files = [
            BASE_DIR / "LICENSE",
            BASE_DIR / "README.md",
            BASE_DIR / "README.zh-CN.md",
            BASE_DIR / "CONTRIBUTING.md",
            BASE_DIR / "CHANGELOG.md",
            BASE_DIR / ".github" / "workflows" / "ci.yml",
            BASE_DIR / ".github" / "ISSUE_TEMPLATE" / "bug_report.md",
            BASE_DIR / ".github" / "ISSUE_TEMPLATE" / "feature_request.md",
            BASE_DIR / ".github" / "PULL_REQUEST_TEMPLATE.md",
            BASE_DIR / "studio" / "static" / "i18n.js",
            BASE_DIR / "studio" / "static" / "viewer3d.js",
        ]
        for fpath in required_files:
            self.assertTrue(fpath.is_file(), f"Missing OSS/M3 file: {fpath}")

    def test_colab_auth_three_states_oauth_flow_and_logout(self) -> None:
        self.assertEqual(extract_auth_code("  4/0AbC_xyz  "), "4/0AbC_xyz")
        self.assertEqual(
            extract_auth_code("https://sdk.cloud.google.com/applicationdefaultauthcode.html?code=4%2F0XYZ_99&scope=openid"),
            "4/0XYZ_99",
        )
        self.assertTrue(is_auth_required_error("Enter the authorization code:"))
        self.assertTrue(is_auth_required_error("EOF when reading a line"))

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            fake_py = tdir / "python"
            fake_py.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_colab = tdir / "colab"
            fake_colab.write_text(f"#!{fake_py}\n", encoding="utf-8")
            legacy_tok = tdir / "legacy_token.json"

            state_box: dict[str, object] = {
                "installed": False,
                "keyring_ok": False,
                "live_state": "ok",
                "stdin_payloads": [],
            }

            def fake_which(cmd: str, path: str = "") -> str | None:
                if cmd == "colab" and state_box["installed"]:
                    return str(fake_colab)
                if cmd == "uv":
                    return "/opt/homebrew/bin/uv"
                return None

            def fake_run(cmd: list[str], *, input_text=None, timeout=30.0, env=None):
                joined = " ".join(str(x) for x in cmd)
                if cmd and cmd[0] == "security" and "find-generic-password" in cmd:
                    return (0 if state_box["keyring_ok"] else 44, "", "")
                if cmd and cmd[0] == "security" and "delete-generic-password" in cmd:
                    state_box["keyring_ok"] = False
                    return (0, "", "")
                if len(cmd) >= 2 and cmd[0] == str(fake_colab) and cmd[1] == "version":
                    return (0, "version: 0.4.0\n", "")
                if len(cmd) >= 2 and cmd[0] == str(fake_colab) and cmd[1] == "usage":
                    if state_box["live_state"] == "expired":
                        return (1, "", "Enter the authorization code: EOFError: EOF when reading a line")
                    if state_box["live_state"] == "network":
                        return (1, "", "ConnectionError: Max retries exceeded with url")
                    return (0, "Current balance: 123.45\nUsage rate: 10.05/hr\n", "")
                if cmd and cmd[0] == str(fake_py) and "-c" in cmd:
                    script = cmd[2]
                    if "authorization_url" in script:
                        return (
                            0,
                            json.dumps(
                                {
                                    "auth_url": "https://accounts.google.com/o/oauth2/auth?mock=1",
                                    "code_verifier": "pkce-secret-verifier-99",
                                    "state": "st1",
                                }
                            ),
                            "",
                        )
                    if "fetch_token" in script:
                        payload = json.loads(input_text or "{}")
                        state_box["stdin_payloads"].append(payload)
                        state_box["keyring_ok"] = True
                        return (0, '{"ok": true}', "")
                if "uv" in joined and "google-colab-cli" in joined:
                    state_box["installed"] = True
                    return (0, "Installed 1 package", "")
                return (1, "", f"Unexpected cmd: {joined}")

            mgr = ColabAuthManager(
                which_fn=fake_which,
                run_fn=fake_run,
                legacy_token_path=legacy_tok,
                platform_name="darwin",
            )

            # 1. not_installed -> install -> not_logged_in
            empty_home = tdir / "empty_home"
            empty_home.mkdir()
            with patch("core.colab_auth.Path.home", return_value=empty_home):
                st0 = mgr.inspect(colab_bin=None, check_live=False)
            self.assertEqual(st0["state"], "not_installed")
            self.assertFalse(st0["installed"])

            # Make fake_colab resolvable cleanly via fake_which
            inst = mgr.install_cli()
            self.assertTrue(inst["ok"])
            self.assertEqual(inst["colab_bin"], str(fake_colab))
            self.assertEqual(inst["auth"]["state"], "not_logged_in")
            self.assertTrue(inst["auth"]["installed"])
            self.assertFalse(inst["auth"]["authenticated"])

            # 2. start_oauth must NOT expose code_verifier in return value, then complete passes it via stdin
            started = mgr.start_oauth(colab_bin=str(fake_colab))
            self.assertTrue(started["ok"])
            self.assertNotIn("code_verifier", started)
            self.assertIn("accounts.google.com", started["auth_url"])

            completed = mgr.complete_oauth(
                started["flow_id"],
                "https://sdk.cloud.google.com/applicationdefaultauthcode.html?code=4%2F0FRESH_CODE",
                colab_bin=str(fake_colab),
            )
            self.assertTrue(completed["ok"])
            self.assertEqual(completed["auth"]["state"], "authorized")
            self.assertEqual(completed["auth"]["balance_cu"], 123.45)
            self.assertEqual(state_box["stdin_payloads"][-1]["code"], "4/0FRESH_CODE")
            self.assertEqual(state_box["stdin_payloads"][-1]["code_verifier"], "pkce-secret-verifier-99")

            # 3. expired & network-error detection
            state_box["live_state"] = "expired"
            st_exp = mgr.inspect(colab_bin=str(fake_colab), check_live=True)
            self.assertEqual(st_exp["state"], "expired")
            self.assertFalse(st_exp["authenticated"])

            state_box["live_state"] = "network"
            st_net = mgr.inspect(colab_bin=str(fake_colab), check_live=True)
            self.assertEqual(st_net["state"], "authorized")
            self.assertIsNotNone(st_net["network_error"])

            # 4. logout clears keyring token and drops back to not_logged_in
            legacy_tok.write_text("{}", encoding="utf-8")
            logged_out = mgr.logout(colab_bin=str(fake_colab))
            self.assertTrue(logged_out["ok"])
            self.assertEqual(logged_out["auth"]["state"], "not_logged_in")
            self.assertFalse(legacy_tok.exists())

    def test_colab_auth_api_endpoints_isolated(self) -> None:
        client = TestClient(app)
        token = app.state.api_token

        # Auth guard check without token
        self.assertEqual(client.get("/api/colab/auth/status").status_code, 401)
        self.assertEqual(client.post("/api/colab/auth/start").status_code, 401)

        class _MockColabAuth:
            def __init__(self) -> None:
                self.logged_in = False

            def inspect(self, colab_bin=None, *, check_live=False):
                return {
                    "state": "authorized" if self.logged_in else "not_logged_in",
                    "installed": True,
                    "authenticated": self.logged_in,
                    "colab_bin": "/opt/mock/colab",
                    "colab_python": "/opt/mock/python",
                    "colab_version": "version: 0.4.0",
                    "has_keyring_token": self.logged_in,
                    "has_legacy_token": False,
                    "balance_cu": 88.0 if (self.logged_in and check_live) else None,
                    "usage_rate": 0.0,
                    "network_error": None,
                    "install_cmd": "uv tool install google-colab-cli",
                    "message": "mocked",
                }

            def start_oauth(self, colab_bin=None):
                return {"ok": True, "flow_id": "mock-flow-1", "auth_url": "https://accounts.google.com/mock", "expires_in": 600}

            def complete_oauth(self, flow_id: str, code: str, colab_bin=None):
                if flow_id != "mock-flow-1" or not code:
                    raise ValueError("bad mock flow")
                self.logged_in = True
                return {"ok": True, "auth": self.inspect(check_live=True)}

            def logout(self, colab_bin=None):
                self.logged_in = False
                return {"ok": True, "auth": self.inspect(check_live=False)}

            def install_cli(self):
                return {"ok": True, "colab_bin": "/opt/mock/colab", "output": "ok", "auth": self.inspect(check_live=False)}

        mock_auth = _MockColabAuth()
        with (
            patch.object(server_mod.manager, "colab_auth", mock_auth),
            patch.object(server_mod.manager.sessions, "list_active", return_value=[]),
        ):
            r_ob0 = client.get("/api/onboarding/status", headers={"X-Sibox-Token": token})
            self.assertEqual(r_ob0.status_code, 200)
            self.assertFalse(r_ob0.json()["providers"]["colab_ok"])
            self.assertTrue(r_ob0.json()["providers"]["colab_installed"])
            self.assertEqual(r_ob0.json()["providers"]["colab_auth"]["state"], "not_logged_in")

            r_start = client.post("/api/colab/auth/start", headers={"X-Sibox-Token": token})
            self.assertEqual(r_start.status_code, 200)
            self.assertEqual(r_start.json()["flow_id"], "mock-flow-1")

            r_bad = client.post(
                "/api/colab/auth/complete",
                json={"flow_id": "wrong", "code": "abc"},
                headers={"X-Sibox-Token": token},
            )
            self.assertEqual(r_bad.status_code, 400)

            r_ok = client.post(
                "/api/colab/auth/complete",
                json={"flow_id": "mock-flow-1", "code": "4/0MOCK"},
                headers={"X-Sibox-Token": token},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json()["auth"]["state"], "authorized")
            self.assertEqual(r_ok.json()["auth"]["balance_cu"], 88.0)

            r_out = client.post("/api/colab/auth/logout", headers={"X-Sibox-Token": token})
            self.assertEqual(r_out.status_code, 200)
            self.assertEqual(r_out.json()["auth"]["state"], "not_logged_in")


if __name__ == "__main__":
    unittest.main()
