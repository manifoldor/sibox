"""Architectural regression tests for Sibox modular layers and decoupling."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from core.errors import ConflictError, NotFoundError, ValidationError
from core.events import EventBus
from core.sessions import RuntimeSession, SessionRegistry
from core.store import SiboxStore
import providers
from studio.server import create_app


BASE_DIR = Path(__file__).resolve().parent.parent


class ArchitectureTests(unittest.TestCase):
    def test_core_modules_do_not_import_fastapi(self) -> None:
        core_dir = BASE_DIR / "core"
        offenders: list[str] = []
        for py_file in sorted(core_dir.glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith(("fastapi", "starlette")):
                            offenders.append(f"{py_file.name}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.startswith(("fastapi", "starlette")):
                        offenders.append(f"{py_file.name}: from {node.module}")
        self.assertEqual(offenders, [])

    def test_dead_cloud_api_provider_removed(self) -> None:
        self.assertFalse((BASE_DIR / "providers" / "cloud_api.py").exists())
        self.assertNotIn("CloudAPIProvider", getattr(providers, "__all__", []))
        self.assertFalse(hasattr(providers, "CloudAPIProvider"))

    def test_event_bus_redacts_buffers_and_prunes_subscribers(self) -> None:
        bus = EventBus(
            maxlen=3,
            secrets_provider=lambda: ["super-secret-autodl-token-9999"],
        )
        q_ok = bus.subscribe(maxsize=5)
        q_full = bus.subscribe(maxsize=1)
        q_full.put_nowait({"type": "prefill"})

        for i in range(4):
            bus.append_log("sibox", f"line-{i} token=super-secret-autodl-token-9999")

        self.assertEqual(len(bus.logs), 3)
        for item in bus.logs:
            self.assertNotIn("super-secret-autodl-token-9999", item["line"])
            self.assertIn("***", item["line"])

        self.assertIn(q_ok, bus.subscribers)
        self.assertNotIn(q_full, bus.subscribers)
        self.assertEqual(q_ok.qsize(), 4)
        bus.unsubscribe(q_ok)
        self.assertNotIn(q_ok, bus.subscribers)

        bus.clear_logs()
        self.assertEqual(len(bus.logs), 1)
        self.assertEqual(bus.logs[0]["source"], "SIBOX")

    def test_session_registry_multi_provider_and_port_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "sessions.db"
            store = SiboxStore(db_path=db_path)
            try:
                store.set_active_session(
                    {
                        "provider_id": "colab",
                        "profile_id": "comfyui",
                        "accelerator": "G4",
                        "session_name": "sibox-legacy-01",
                        "started_at": 100.0,
                    }
                )
                reg = SessionRegistry(store)
                self.assertEqual(len(reg.list_active()), 1)
                legacy_sess = reg.list_active()[0]
                self.assertEqual(legacy_sess.session_id, "colab:sibox-legacy-01")

                reg.register(
                    RuntimeSession(
                        session_id="colab:sibox-legacy-01",
                        provider_id="colab",
                        profile_id="comfyui",
                        accelerator="G4",
                        session_name="sibox-legacy-01",
                        ports=[8188],
                        billing_unit="CU",
                        usage_rate=10.05,
                    )
                )
                reg.register(
                    RuntimeSession(
                        session_id="ssh_host:node-a",
                        provider_id="ssh_host",
                        profile_id="llm-infer",
                        accelerator="node-a",
                        session_name="ssh-node-a",
                        ports=[8000, 8188],
                        billing_unit="SSH",
                        usage_rate=0.0,
                    )
                )

                self.assertEqual(
                    reg.detect_port_conflicts([8188, 8000, 7860]),
                    [8000, 8188],
                )
                self.assertEqual(
                    reg.detect_port_conflicts(
                        [8188, 8000], exclude_session_id="ssh_host:node-a"
                    ),
                    [8188],
                )

                # Rehydrate from SQLite to confirm persistence
                reg2 = SessionRegistry(store)
                self.assertEqual(len(reg2.list_active()), 2)
                self.assertIsNotNone(reg2.get("ssh_host:node-a"))
                reg2.remove("colab:sibox-legacy-01")
                self.assertEqual([s.session_id for s in reg2.list_active()], ["ssh_host:node-a"])
            finally:
                store.close()

    def test_create_app_factory_errors_and_sessions_endpoint(self) -> None:
        from types import SimpleNamespace

        class _DummyManager:
            def __init__(self) -> None:
                self.active_session_id = "colab:test-1"
                self.sessions = SimpleNamespace(
                    to_dicts=lambda: [
                        {
                            "session_id": "colab:test-1",
                            "provider_id": "colab",
                            "profile_id": "comfyui",
                            "accelerator": "G4",
                            "session_name": "test-1",
                            "status": "running",
                            "ports": [8188],
                        }
                    ]
                )

            def start_background_tasks(self) -> None:
                pass

            async def stop_background_tasks(self) -> None:
                pass

        mgr = _DummyManager()
        app1 = create_app(manager_instance=mgr, api_token="test-token-1")
        app2 = create_app(manager_instance=mgr, api_token="test-token-2")
        self.assertIsNot(app1, app2)

        @app1.get("/api/_test/err/{kind}")
        def _raise_domain_error(kind: str) -> None:
            if kind == "validation":
                raise ValidationError("bad input path")
            if kind == "not_found":
                raise NotFoundError("missing session")
            if kind == "conflict":
                raise ConflictError("already running")
            raise AssertionError(f"unexpected kind: {kind}")

        headers = {"Authorization": "Bearer test-token-1"}
        with TestClient(app1, base_url="http://127.0.0.1:7870") as client:
            r_sess = client.get("/api/sessions", headers=headers)
            self.assertEqual(r_sess.status_code, 200)
            self.assertEqual(len(r_sess.json()["sessions"]), 1)
            self.assertEqual(r_sess.json()["sessions"][0]["session_id"], "colab:test-1")

            r_val = client.get("/api/_test/err/validation", headers=headers)
            self.assertEqual(r_val.status_code, 400)
            self.assertEqual(r_val.json()["detail"], "bad input path")

            r_nf = client.get("/api/_test/err/not_found", headers=headers)
            self.assertEqual(r_nf.status_code, 404)
            self.assertEqual(r_nf.json()["detail"], "missing session")

            r_cf = client.get("/api/_test/err/conflict", headers=headers)
            self.assertEqual(r_cf.status_code, 409)
            self.assertEqual(r_cf.json()["detail"], "already running")

    def test_sibox_launcher_has_health_preflight_and_mkdir_lock(self) -> None:
        script = (BASE_DIR / "sibox.sh").read_text(encoding="utf-8")
        self.assertIn("/api/health", script)
        self.assertIn("sibox-start-", script)
        self.assertIn('mkdir "$LOCK_DIR"', script)

    def test_frontend_es_module_relative_imports_resolve(self) -> None:
        import re

        static_root = BASE_DIR / "studio" / "static"
        import_re = re.compile(r"""(?:from|import)\s+["'](\.[^"']+)["']""")
        missing: list[str] = []
        js_files = [static_root / "app.js", *(static_root / "js").rglob("*.js")]
        for js_file in js_files:
            content = js_file.read_text(encoding="utf-8")
            for rel_target in import_re.findall(content):
                resolved = (js_file.parent / rel_target).resolve()
                if not resolved.is_file():
                    missing.append(f"{js_file.relative_to(static_root)} -> {rel_target}")
        self.assertEqual(missing, [])

    def test_parallel_port_remapping_and_reuse_dedup(self) -> None:
        from core.profiles import PortSpec

        with tempfile.TemporaryDirectory() as tmp:
            store = SiboxStore(db_path=Path(tmp) / "ports.db")
            try:
                reg = SessionRegistry(store)
                comfy_ports = [
                    PortSpec(local=8188, remote=8188, label="ComfyUI", primary=True),
                    PortSpec(local=6006, remote=6006, label="Monitor"),
                    PortSpec(local=8888, remote=8888, label="Jupyter"),
                ]
                robo_ports = [
                    PortSpec(local=8080, remote=8080, label="Viser", primary=True),
                    PortSpec(local=6006, remote=6006, label="TensorBoard"),
                    PortSpec(local=8888, remote=8888, label="JupyterLab"),
                ]
                b1 = reg.allocate_local_ports(
                    comfy_ports,
                    exclude_session_id="colab:sibox-comfyui",
                    probe_fn=lambda *_: False,
                    profile_id="comfyui",
                )
                reg.register(
                    RuntimeSession(
                        session_id="colab:sibox-comfyui",
                        provider_id="colab",
                        profile_id="comfyui",
                        accelerator="G4",
                        session_name="sibox-comfyui",
                        port_bindings=b1,
                    )
                )

                # Parallel session on separate VM remaps overlapping local 6006->6007, 8888->8889
                b2 = reg.allocate_local_ports(
                    robo_ports,
                    exclude_session_id="colab:sibox-robotics-sim",
                    probe_fn=lambda *_: False,
                    profile_id="robotics-sim",
                )
                self.assertEqual([b["local"] for b in b2], [8080, 6007, 8889])
                self.assertEqual([b["remapped"] for b in b2], [False, True, True])

                # Reuse strategy on the SAME VM deduplicates remote 6006/8888 and appends 8080
                merged = reg.allocate_local_ports(
                    robo_ports,
                    exclude_session_id="colab:sibox-comfyui",
                    probe_fn=lambda *_: False,
                    profile_id="robotics-sim",
                    existing_bindings=b1,
                )
                self.assertEqual([b["local"] for b in merged], [8188, 6006, 8888, 8080])
                self.assertEqual(len(merged), 4)
                self.assertIsNone(b1[1]["health_path"])
            finally:
                store.close()

    def test_conflict_ask_cancel_rollback_and_isolated_stop(self) -> None:
        from core.manager import SiboxManager
        from core.secrets import SecretStore
        from providers.base import BillingInfo, SessionStatus

        async def _scenario() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                tdir = Path(tmp)
                store = SiboxStore(db_path=tdir / "sibox.db")
                secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
                mgr = SiboxManager(store=store, secrets=secrets)
                stopped_calls: list[str] = []

                async def _mock_list() -> list[SessionStatus]:
                    res = [
                        SessionStatus(
                            active=True,
                            session_name="sibox-comfyui",
                            session_id="vm-comfy-1",
                            hardware="G4",
                        )
                    ]
                    if mgr.sessions.get("colab:sibox-robotics-sim"):
                        res.append(
                            SessionStatus(
                                active=True,
                                session_name="sibox-robotics-sim",
                                session_id="vm-robo-1",
                                hardware="G4",
                            )
                        )
                    return res

                async def _mock_get_status(sname: str) -> SessionStatus:
                    for item in await _mock_list():
                        if item.session_name == sname:
                            return item
                    return SessionStatus(active=False, session_name=sname)

                async def _mock_billing() -> BillingInfo:
                    return BillingInfo(balance=900.0, billing_unit="CU", usage_rate=10.05)

                async def _mock_alloc(sname: str, accel: str, high_mem: bool = False) -> tuple[int, str]:
                    return 503, "503 capacity unavailable"

                async def _mock_stop(sname: str) -> tuple[int, str]:
                    stopped_calls.append(sname)
                    return 0, "stopped"

                mgr.colab.list_active_sessions = _mock_list  # type: ignore[method-assign]
                mgr.colab.get_status = _mock_get_status  # type: ignore[method-assign]
                mgr.colab.get_billing = _mock_billing  # type: ignore[method-assign]
                mgr.colab.allocate = _mock_alloc  # type: ignore[method-assign]
                mgr.colab.stop = _mock_stop  # type: ignore[method-assign]

                mgr.sessions.register(
                    RuntimeSession(
                        session_id="colab:sibox-comfyui",
                        provider_id="colab",
                        profile_id="comfyui",
                        accelerator="G4",
                        session_name="sibox-comfyui",
                        ports=[8188, 6006, 8888],
                    )
                )
                mgr._focus_session(mgr.sessions.get("colab:sibox-comfyui"))

                # 1. ask raises ConflictError (409) without mutating ComfyUI state
                with self.assertRaises(ConflictError):
                    await mgr.start_interactive(
                        profile_id="robotics-sim",
                        accelerator="G4",
                        params={},
                        provider_id="colab",
                        conflict_strategy="ask",
                    )
                self.assertEqual(mgr.active_profile_id, "comfyui")
                self.assertEqual(mgr.session_name, "sibox-comfyui")

                # 2. reuse on mismatched hardware raises ValidationError (400)
                with self.assertRaises(ValidationError):
                    await mgr.start_interactive(
                        profile_id="robotics-sim",
                        accelerator="V6E1",
                        params={},
                        provider_id="colab",
                        conflict_strategy="reuse",
                    )

                # 3. parallel launch + user cancel leaves active comfyui completely intact
                res = await mgr.start_interactive(
                    profile_id="robotics-sim",
                    accelerator="G4",
                    params={},
                    provider_id="colab",
                    conflict_strategy="parallel",
                    interval_sec=10,
                    max_attempts=2,
                )
                self.assertEqual(res["conflict_strategy"], "parallel")
                self.assertEqual(mgr.active_profile_id, "comfyui")
                await asyncio.sleep(0.05)
                await mgr.cancel_runtime()
                self.assertIsNone(mgr.deploying_meta)
                self.assertEqual(mgr.active_profile_id, "comfyui")
                self.assertEqual(mgr.session_name, "sibox-comfyui")
                self.assertIsNotNone(mgr.sessions.get("colab:sibox-comfyui"))

                # 4. stopping a specific secondary session leaves comfyui alive
                mgr.sessions.register(
                    RuntimeSession(
                        session_id="colab:sibox-robotics-sim",
                        provider_id="colab",
                        profile_id="robotics-sim",
                        accelerator="G4",
                        session_name="sibox-robotics-sim",
                        ports=[8080, 6007, 8889],
                    )
                )
                stop_res = await mgr.stop_runtime(
                    sync_first=False,
                    session_id="colab:sibox-robotics-sim",
                )
                self.assertEqual(stop_res["stopped"], ["sibox-robotics-sim"])
                self.assertEqual(stopped_calls, ["sibox-robotics-sim"])
                self.assertIsNotNone(mgr.sessions.get("colab:sibox-comfyui"))
                self.assertEqual(mgr.active_profile_id, "comfyui")
                store.close()

        asyncio.run(_scenario())

    def test_sessions_select_endpoint_and_replace_strategy_api(self) -> None:
        from core.manager import SiboxManager
        from core.secrets import SecretStore
        from providers.base import BillingInfo, SessionStatus

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "api.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            mgr = SiboxManager(store=store, secrets=secrets)
            stopped: list[str] = []

            async def _mock_list() -> list[SessionStatus]:
                return [
                    SessionStatus(
                        active=s.status == "running",
                        session_name=s.session_name,
                        session_id=s.session_name,
                        hardware=s.accelerator,
                    )
                    for s in mgr.sessions.list_active()
                ]

            async def _mock_get_status(sname: str) -> SessionStatus:
                return SessionStatus(active=bool(mgr.sessions.find_by_session_name("colab", sname)), session_name=sname)

            async def _mock_billing() -> BillingInfo:
                return BillingInfo(balance=500.0, billing_unit="CU", usage_rate=10.05)

            async def _mock_stop(sname: str) -> tuple[int, str]:
                stopped.append(sname)
                return 0, "ok"

            mgr.colab.list_active_sessions = _mock_list  # type: ignore[method-assign]
            mgr.colab.get_status = _mock_get_status  # type: ignore[method-assign]
            mgr.colab.get_billing = _mock_billing  # type: ignore[method-assign]
            mgr.colab.stop = _mock_stop  # type: ignore[method-assign]

            s1 = RuntimeSession(
                session_id="colab:sibox-comfyui",
                provider_id="colab",
                profile_id="comfyui",
                accelerator="G4",
                session_name="sibox-comfyui",
                ports=[8188],
            )
            s2 = RuntimeSession(
                session_id="colab:sibox-robotics-sim",
                provider_id="colab",
                profile_id="robotics-sim",
                accelerator="V6E1",
                session_name="sibox-robotics-sim",
                ports=[8080],
            )
            mgr.sessions.register(s1)
            mgr.sessions.register(s2)
            mgr._focus_session(s1)

            app_local = create_app(manager_instance=mgr, api_token="tok-multi")
            headers = {"Authorization": "Bearer tok-multi"}
            with TestClient(app_local, base_url="http://127.0.0.1:7870") as client:
                r_sel = client.post(
                    "/api/sessions/select",
                    json={"session_id": "colab:sibox-robotics-sim"},
                    headers=headers,
                )
                self.assertEqual(r_sel.status_code, 200)
                self.assertEqual(mgr.active_profile_id, "robotics-sim")

                r_404 = client.post(
                    "/api/sessions/select",
                    json={"session_id": "colab:missing"},
                    headers=headers,
                )
                self.assertEqual(r_404.status_code, 404)

                # Runtime start with conflict_strategy="ask" returns 409
                r_conflict = client.post(
                    "/api/runtime/start",
                    json={
                        "profile_id": "llm-serve",
                        "provider_id": "colab",
                        "accelerator": "G4",
                        "conflict_strategy": "ask",
                    },
                    headers=headers,
                )
                self.assertEqual(r_conflict.status_code, 409)

            store.close()

    def test_idle_guard_pool_isolates_sessions(self) -> None:
        from core.config import SiboxSettings
        from core.idle_guard import IdleGuardPool

        pool = IdleGuardPool()
        settings = SiboxSettings(idle_guard_enabled=True, idle_minutes=10, idle_gpu_threshold=5)
        g_colab = pool.get("colab:sibox-comfyui")
        g_ssh = pool.get("ssh_host:gpu-node-1")
        st1 = g_colab.evaluate(
            vm_active=True,
            session_id="colab:sibox-comfyui",
            gpu_util_pct=0,
            job_busy=False,
            estimated_cost=1.0,
            settings=settings,
        )
        g_ssh.evaluate(
            vm_active=True,
            session_id="ssh_host:gpu-node-1",
            gpu_util_pct=85,
            job_busy=False,
            estimated_cost=0.0,
            settings=settings,
        )
        pool.snooze("ssh_host:gpu-node-1", minutes=20)
        self.assertIsNotNone(g_colab.idle_since)
        self.assertIsNone(g_ssh.idle_since)
        self.assertFalse(st1["should_auto_stop"])

    def test_credential_logout_and_token_clear_blocked_while_active(self) -> None:
        from core.manager import SiboxManager
        from core.secrets import SecretStore

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "cred.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            secrets.set("autodl_token", "autodl-secret-123456")
            mgr = SiboxManager(store=store, secrets=secrets)
            mgr.sessions.register(
                RuntimeSession(
                    session_id="colab:sibox-comfyui",
                    provider_id="colab",
                    profile_id="comfyui",
                    accelerator="G4",
                    session_name="sibox-comfyui",
                )
            )
            with self.assertRaises(ConflictError):
                mgr.logout_colab_auth()

            mgr.sessions.register(
                RuntimeSession(
                    session_id="autodl:sibox-llm-serve",
                    provider_id="autodl",
                    profile_id="llm-serve",
                    accelerator="RTX-4090",
                    session_name="sibox-llm-serve",
                )
            )
            app_local = create_app(manager_instance=mgr, api_token="tok-sec")
            headers = {"Authorization": "Bearer tok-sec"}
            with TestClient(app_local, base_url="http://127.0.0.1:7870") as client:
                r = client.post(
                    "/api/secrets",
                    json={"key": "autodl_token", "value": ""},
                    headers=headers,
                )
                self.assertEqual(r.status_code, 409)
            store.close()

    def test_cohosted_sync_profiles_syncs_all_profile_ids(self) -> None:
        from core.manager import SiboxManager
        from core.secrets import SecretStore
        from core.tunnel import TunnelManager

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "sync.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            mgr = SiboxManager(store=store, secrets=secrets)
            synced: list[str] = []

            async def _mock_sync(prov, tunnel, sname, prof, **kwargs):
                synced.append(prof.id)
                return {"ok": True, "transport": "rsync", "files": 2, "local_dir": f"/tmp/{prof.id}"}

            mgr.sync_manager.sync_profile = _mock_sync  # type: ignore[method-assign]
            sess = RuntimeSession(
                session_id="colab:sibox-comfyui",
                provider_id="colab",
                profile_id="robotics-sim",
                profile_ids=["comfyui", "robotics-sim"],
                accelerator="G4",
                session_name="sibox-comfyui",
            )
            res = asyncio.run(mgr._sync_session_profiles(sess, TunnelManager()))
            self.assertTrue(res["ok"])
            self.assertEqual(res["files"], 4)
            self.assertEqual(synced, ["comfyui", "robotics-sim"])
            store.close()

    def test_upload_routes_to_matching_profile_session_only(self) -> None:
        from core.manager import SiboxManager
        from core.secrets import SecretStore

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "up.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            mgr = SiboxManager(store=store, secrets=secrets)
            pushed_calls: list[tuple[str, str]] = []

            async def _mock_push(prov, tunnel, sname, prof, stage_dir):
                pushed_calls.append((sname, prof.id))
                return {"ok": True, "remote_dir": f"/remote/{prof.id}"}

            mgr.sync_manager.push_inputs = _mock_push  # type: ignore[method-assign]
            robo_sess = RuntimeSession(
                session_id="colab:sibox-robotics-sim",
                provider_id="colab",
                profile_id="robotics-sim",
                accelerator="V6E1",
                session_name="sibox-robotics-sim",
            )
            mgr.sessions.register(robo_sess)
            mgr._focus_session(robo_sess)

            app_local = create_app(manager_instance=mgr, api_token="tok-up")
            headers = {"Authorization": "Bearer tok-up"}
            with TestClient(app_local, base_url="http://127.0.0.1:7870") as client:
                r1 = client.post(
                    "/api/sync/upload",
                    data={"profile_id": "comfyui"},
                    files={"files": ("test_up.txt", b"hello", "text/plain")},
                    headers=headers,
                )
                self.assertEqual(r1.status_code, 200)
                self.assertIsNone(r1.json()["pushed"])
                self.assertEqual(pushed_calls, [])

                comfy_sess = RuntimeSession(
                    session_id="colab:sibox-comfyui",
                    provider_id="colab",
                    profile_id="comfyui",
                    accelerator="G4",
                    session_name="sibox-comfyui",
                )
                mgr.sessions.register(comfy_sess)
                r2 = client.post(
                    "/api/sync/upload",
                    data={"profile_id": "comfyui"},
                    files={"files": ("test_up.txt", b"hello", "text/plain")},
                    headers=headers,
                )
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(pushed_calls, [("sibox-comfyui", "comfyui")])
            store.close()

    def test_resolve_comfy_url_and_ssh_batch_pid_isolation(self) -> None:
        from core.manager import SiboxManager
        from core.secrets import SecretStore
        from providers.ssh_host import SSHHostProvider

        cmd = SSHHostProvider.build_release_pid_file_cmd("/home/u/sibox/.sibox_job_j1.pids")
        self.assertIn(".sibox_job_j1.pids", cmd)
        self.assertNotIn(".sibox_pids", cmd)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "comfy.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            mgr = SiboxManager(store=store, secrets=secrets)
            mgr.sessions.register(
                RuntimeSession(
                    session_id="colab:sibox-comfyui-2",
                    provider_id="colab",
                    profile_id="comfyui",
                    accelerator="G4",
                    session_name="sibox-comfyui-2",
                    port_bindings=[
                        {"local": 8189, "remote": 8188, "label": "ComfyUI", "primary": True, "profile_id": "comfyui"}
                    ],
                )
            )
            self.assertEqual(mgr._resolve_comfy_url(), "http://127.0.0.1:8189")
            store.close()

    def test_per_session_colab_rate_not_double_counted(self) -> None:
        from unittest.mock import AsyncMock

        from core.manager import SiboxManager
        from core.secrets import SecretStore
        from providers.base import BillingInfo, SessionStatus

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "rate.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            mgr = SiboxManager(store=store, secrets=secrets)

            mgr.colab.list_active_sessions = AsyncMock(  # type: ignore[method-assign]
                return_value=[
                    SessionStatus(active=True, session_name="sibox-comfyui", hardware="G4", vm_status="RUNNING"),
                    SessionStatus(active=True, session_name="sibox-tpu", hardware="V6E1", vm_status="RUNNING"),
                ]
            )
            # Colab CLI returns aggregate usage rate across all active sessions (10.05 + 2.85 = 12.90)
            mgr.colab.get_billing = AsyncMock(  # type: ignore[method-assign]
                return_value=BillingInfo(balance=100.0, usage_rate=12.90, active_assignments=2)
            )
            mgr._focus_session(
                RuntimeSession(
                    session_id="colab:sibox-comfyui",
                    provider_id="colab",
                    profile_id="comfyui",
                    accelerator="G4",
                    session_name="sibox-comfyui",
                    usage_rate=10.05,
                )
            )
            mgr.sessions.register(
                RuntimeSession(
                    session_id="colab:sibox-tpu",
                    provider_id="colab",
                    profile_id="robotics-sim",
                    accelerator="V6E1",
                    session_name="sibox-tpu",
                )
            )

            cloud = asyncio.run(mgr.refresh_cloud_status(force=True))
            g4_sess = mgr.sessions.get("colab:sibox-comfyui")
            tpu_sess = mgr.sessions.get("colab:sibox-tpu")
            self.assertIsNotNone(g4_sess)
            self.assertIsNotNone(tpu_sess)
            self.assertEqual(g4_sess.usage_rate, 10.05)
            self.assertEqual(tpu_sess.usage_rate, 2.85)
            self.assertEqual(cloud["usage_rate"], 10.05)
            self.assertEqual(cloud["total_usage_rate"], 12.90)
            store.close()

    def test_cross_provider_reconciliation_prunes_dead_non_focused_session(self) -> None:
        from unittest.mock import AsyncMock

        from core.manager import SiboxManager
        from core.secrets import SecretStore
        from providers.base import BillingInfo, SessionStatus

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "cross.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            secrets.set("autodl_token", "autodl-tok-cross-test")
            mgr = SiboxManager(store=store, secrets=secrets)
            mgr.active_provider_id = "colab"

            comfy = RuntimeSession(
                session_id="colab:sibox-comfyui",
                provider_id="colab",
                profile_id="comfyui",
                accelerator="G4",
                session_name="sibox-comfyui",
            )
            autodl_sess = RuntimeSession(
                session_id="autodl:sibox-autodl-1",
                provider_id="autodl",
                profile_id="llm-serve",
                accelerator="RTX-4090",
                session_name="sibox-autodl-1",
            )
            mgr.sessions.register(comfy)
            mgr.sessions.register(autodl_sess)
            mgr.idle_guard_pool.get(autodl_sess.session_id)
            mgr._focus_session(comfy)

            mgr.colab.list_active_sessions = AsyncMock(  # type: ignore[method-assign]
                return_value=[SessionStatus(active=True, session_name="sibox-comfyui", hardware="G4", vm_status="RUNNING")]
            )
            mgr.colab.get_billing = AsyncMock(  # type: ignore[method-assign]
                return_value=BillingInfo(balance=88.0, usage_rate=10.05, active_assignments=1)
            )
            mgr.autodl.list_active_sessions = AsyncMock(return_value=[])  # type: ignore[method-assign]
            # First simulate network error -> should NOT falsely prune AutoDL session
            mgr.autodl.get_billing = AsyncMock(  # type: ignore[method-assign]
                return_value=BillingInfo(balance=None, error="network timeout")
            )
            asyncio.run(mgr.refresh_cloud_status(force=True))
            self.assertIsNotNone(mgr.sessions.get("autodl:sibox-autodl-1"))

            # Next simulate healthy response with empty live sessions -> AutoDL session pruned, Colab kept
            mgr.autodl.get_billing = AsyncMock(  # type: ignore[method-assign]
                return_value=BillingInfo(balance=42.5, error=None)
            )
            asyncio.run(mgr.refresh_cloud_status(force=True))
            self.assertIsNotNone(mgr.sessions.get("colab:sibox-comfyui"))
            self.assertIsNone(mgr.sessions.get("autodl:sibox-autodl-1"))
            self.assertNotIn("autodl:sibox-autodl-1", mgr.idle_guard_pool._guards)
            store.close()

    def test_mid_deploy_cancel_cleans_up_fresh_vm_without_touching_existing(self) -> None:
        from unittest.mock import AsyncMock

        from core.manager import SiboxManager
        from core.secrets import SecretStore
        from providers.base import BillingInfo, SessionStatus

        async def _scenario() -> tuple[list[str], bool]:
            with tempfile.TemporaryDirectory() as tmp:
                tdir = Path(tmp)
                store = SiboxStore(db_path=tdir / "cancel.db")
                secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
                mgr = SiboxManager(store=store, secrets=secrets)

                existing = RuntimeSession(
                    session_id="colab:sibox-comfyui",
                    provider_id="colab",
                    profile_id="comfyui",
                    accelerator="G4",
                    session_name="sibox-comfyui",
                    ports=[8188],
                    port_bindings=[{"local": 8188, "remote": 8188, "label": "ComfyUI", "primary": True, "profile_id": "comfyui"}],
                )
                mgr.sessions.register(existing)
                mgr._focus_session(existing)

                stopped_names: list[str] = []
                upload_started = asyncio.Event()

                async def _mock_status(session_name: str = ""):
                    return SessionStatus(active=(session_name == "sibox-comfyui"), session_name=session_name)

                async def _mock_allocate(session_name: str, accel: str, high_mem: bool = False):
                    return (0, f"allocated {session_name}")

                async def _mock_upload(session_name: str, local_p: str, remote_p: str):
                    upload_started.set()
                    await asyncio.sleep(30)
                    return (0, "ok")

                async def _mock_stop(session_name: str = ""):
                    stopped_names.append(session_name)
                    return (0, "stopped")

                mgr.colab.get_status = _mock_status  # type: ignore[method-assign]
                mgr.colab.allocate = _mock_allocate  # type: ignore[method-assign]
                mgr.colab.upload_file = _mock_upload  # type: ignore[method-assign]
                mgr.colab.stop = _mock_stop  # type: ignore[method-assign]
                mgr.colab.list_active_sessions = AsyncMock(  # type: ignore[method-assign]
                    return_value=[SessionStatus(active=True, session_name="sibox-comfyui", hardware="G4", vm_status="RUNNING")]
                )
                mgr.colab.get_billing = AsyncMock(  # type: ignore[method-assign]
                    return_value=BillingInfo(balance=99.0, usage_rate=10.05, active_assignments=1)
                )

                await mgr.start_interactive(
                    profile_id="robotics-sim",
                    accelerator="L4",
                    params={},
                    provider_id="colab",
                    conflict_strategy="parallel",
                    auto_grab=False,
                )
                await asyncio.wait_for(upload_started.wait(), timeout=2.0)
                await mgr.cancel_runtime()
                if mgr.runtime_task:
                    await mgr.runtime_task
                comfy_alive = mgr.sessions.get("colab:sibox-comfyui") is not None
                store.close()
                return (stopped_names, comfy_alive)

        stopped, comfy_alive = asyncio.run(_scenario())
        self.assertTrue(comfy_alive)
        self.assertNotIn("sibox-comfyui", stopped)
        self.assertTrue(any("robotics" in s for s in stopped), f"Expected orphan VM stop, got {stopped}")

    def test_tunnel_auto_heal_respects_manual_stop_and_shutdown_stops_all(self) -> None:
        from unittest.mock import AsyncMock

        from core.manager import SiboxManager
        from core.secrets import SecretStore

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            store = SiboxStore(db_path=tdir / "heal.db")
            secrets = SecretStore(backend="file", file_path=tdir / ".secrets.json")
            mgr = SiboxManager(store=store, secrets=secrets)
            sess = RuntimeSession(
                session_id="colab:sibox-comfyui",
                provider_id="colab",
                profile_id="comfyui",
                accelerator="G4",
                session_name="sibox-comfyui",
                ports=[8188],
                port_bindings=[{"local": 8188, "remote": 8188, "label": "ComfyUI", "primary": True, "profile_id": "comfyui"}],
            )
            mgr.sessions.register(sess)
            mgr._focus_session(sess)

            t_mgr = mgr.tunnel_pool.get(sess.session_id)
            t_mgr.is_control_alive = AsyncMock(return_value=False)  # type: ignore[method-assign]
            t_mgr.start = AsyncMock(return_value={"ok": True})  # type: ignore[method-assign]
            t_mgr.stop = AsyncMock(return_value=True)  # type: ignore[method-assign]

            # Unexpected drop -> auto-reconnects
            reconnected = asyncio.run(mgr._reconcile_session_tunnel(sess))
            self.assertTrue(reconnected)
            self.assertEqual(t_mgr.start.call_count, 1)

            # Manual user disconnect -> skipped during auto-heal
            asyncio.run(mgr.stop_tunnel_only())
            self.assertFalse(asyncio.run(mgr._reconcile_session_tunnel(sess)))
            self.assertEqual(t_mgr.start.call_count, 1)

            # User reconnect -> re-enabled
            asyncio.run(mgr.start_tunnel_only())
            self.assertEqual(t_mgr.start.call_count, 2)
            self.assertTrue(asyncio.run(mgr._reconcile_session_tunnel(sess)))
            self.assertEqual(t_mgr.start.call_count, 3)

            # Graceful backend shutdown closes all tunnels
            mgr.tunnel_pool.stop_all = AsyncMock()  # type: ignore[method-assign]
            asyncio.run(mgr.stop_background_tasks())
            self.assertEqual(mgr.tunnel_pool.stop_all.call_count, 1)
            store.close()


if __name__ == "__main__":
    unittest.main()
