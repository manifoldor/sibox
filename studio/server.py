"""FastAPI backend factory & SSE stream for Sibox Studio."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hmac
import json
import mimetypes
from pathlib import Path
import shutil
import subprocess
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core.artifacts import summarize_artifacts
from core.autostart import disable_autostart, enable_autostart, get_autostart_status
from core.config import ARTIFACTS_DIR, BASE_DIR, SIBOX_VERSION, STAGING_DIR, STATIC_DIR, resolve_confined
from core.diagnostics import build_diagnostics_bundle
from core.errors import ConflictError, SiboxError
from core.manager import SiboxManager
from core.mcp_installer import inspect_mcp_clients, install_mcp_client
from core.security import ensure_api_token, is_allowed_host, is_allowed_origin


def _extract_bearer(auth_header: Optional[str]) -> str:
    if not auth_header:
        return ""
    parts = auth_header.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""


class RuntimeStartRequest(BaseModel):
    profile_id: str
    provider_id: Optional[str] = None
    accelerator: str = "G4"
    params: dict[str, Any] = Field(default_factory=dict)
    auto_grab: bool = True
    interval_sec: int = Field(default=60, ge=10, le=3600)
    max_attempts: int = Field(default=60, ge=0, le=1000)
    high_mem: bool = False
    hf_token: str = ""
    mount_drive: bool = False
    input_local_path: str = ""
    smoke: bool = False
    source_tag: str = "ui"
    conflict_strategy: str = "ask"
    target_session_id: Optional[str] = None


class RuntimeStopRequest(BaseModel):
    sync_first: bool = True
    release_instance: bool = False
    session_id: Optional[str] = None
    stop_all: bool = False


class SessionSelectRequest(BaseModel):
    session_id: str


class ProviderSelectRequest(BaseModel):
    provider_id: str


class SecretUpdateRequest(BaseModel):
    key: str
    value: str = ""


class OnboardingCompleteRequest(BaseModel):
    completed: bool = True


class McpInstallRequest(BaseModel):
    client_id: str
    dry_run: bool = False


class AutostartRequest(BaseModel):
    enabled: bool = True


class ArtifactMetaRequest(BaseModel):
    rel_path: str
    tags: list[str] = Field(default_factory=list)
    notes: str = ""
    prompt: str = ""
    seed: str = ""


class PushPathRequest(BaseModel):
    local_path: str
    profile_id: Optional[str] = None


class JobCreateRequest(BaseModel):
    profile_id: str
    provider_id: str = "colab"
    accelerator: str = "H100"
    params: dict[str, Any] = Field(default_factory=dict)
    input_local_path: str = ""
    smoke: bool = False
    auto_stop: bool = True
    sync_interval_minutes: int = Field(default=10, ge=1, le=180)


class RemoteExecRequest(BaseModel):
    command: str
    timeout: int = Field(default=60, ge=5, le=600)
    source_tag: str = "ui"


class LastFrameRequest(BaseModel):
    video: str
    output: Optional[str] = None


class ConcatRequest(BaseModel):
    clips: list[str] = Field(..., min_length=2)
    output: Optional[str] = None
    crossfade: float = Field(default=0.0, ge=0.0, le=5.0)


class UpscaleRequest(BaseModel):
    input: str
    output: Optional[str] = None
    batch: int = Field(default=16, ge=1, le=64)
    model: str = "RealESRGAN_x2plus.pth"


class ColabOAuthCompleteRequest(BaseModel):
    flow_id: str
    code: str


def create_app(
    manager_instance: Optional[SiboxManager] = None,
    api_token: Optional[str] = None,
) -> FastAPI:
    """Build and configure an isolated FastAPI application instance for Sibox Studio."""
    mgr = manager_instance or SiboxManager()
    token = api_token or ensure_api_token()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        mgr.start_background_tasks()
        try:
            yield
        finally:
            await mgr.stop_background_tasks()

    application = FastAPI(title="Sibox Studio", version=SIBOX_VERSION, lifespan=lifespan)
    application.state.manager = mgr
    application.state.api_token = token
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.exception_handler(SiboxError)
    async def sibox_error_handler(_request: Request, exc: SiboxError) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @application.middleware("http")
    async def sibox_security_middleware(request: Request, call_next):
        host = request.headers.get("host", "")
        if not is_allowed_host(host):
            return JSONResponse({"detail": f"Forbidden host: {host}"}, status_code=403)

        if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if not is_allowed_origin(origin):
                return JSONResponse({"detail": f"Forbidden origin: {origin}"}, status_code=403)

        path = request.url.path
        if path.startswith("/api/") or path.startswith("/media/"):
            if path != "/api/health":
                expected = application.state.api_token
                provided = (
                    request.cookies.get("sibox_session")
                    or request.headers.get("x-sibox-token")
                    or _extract_bearer(request.headers.get("authorization"))
                )
                if not provided or not hmac.compare_digest(provided, expected):
                    return JSONResponse(
                        {"detail": "Unauthorized: missing or invalid Sibox API token"},
                        status_code=401,
                    )

        return await call_next(request)

    @application.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        resp = HTMLResponse(content=html, headers={"Cache-Control": "no-store"})
        resp.set_cookie(
            key="sibox_session",
            value=application.state.api_token,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return resp

    @application.get("/api/health")
    async def api_health() -> dict[str, Any]:
        return {
            "ok": True,
            "version": SIBOX_VERSION,
            "provider_id": mgr.active_provider_id,
        }

    @application.get("/api/status")
    async def api_status(force: int = Query(default=0, ge=0, le=1)) -> dict[str, Any]:
        return await mgr.get_status(force=bool(force))

    @application.get("/api/sessions")
    async def api_sessions() -> dict[str, Any]:
        return {"sessions": mgr.sessions.to_dicts(), "active_session_id": mgr.active_session_id}

    @application.post("/api/sessions/select")
    async def api_sessions_select(req: SessionSelectRequest) -> dict[str, Any]:
        return mgr.select_session(req.session_id)

    @application.get("/api/providers")
    async def api_providers() -> dict[str, Any]:
        providers = [p.info().model_dump() for p in mgr.providers.values()]
        accelerators = [a.model_dump() for a in mgr.colab.list_accelerators()]
        autodl_accelerators = [a.model_dump() for a in mgr.autodl.list_accelerators()]
        ssh_accelerators = [a.model_dump() for a in mgr.ssh_host.list_accelerators()]
        autodl_configured = await asyncio.to_thread(lambda: bool(mgr.secrets.get("autodl_token")))
        secrets_st = await asyncio.to_thread(mgr.secrets.status)
        return {
            "active_provider_id": mgr.active_provider_id,
            "providers": providers,
            "accelerators": accelerators,
            "autodl_accelerators": autodl_accelerators,
            "ssh_accelerators": ssh_accelerators,
            "autodl_configured": autodl_configured,
            "secrets": secrets_st,
        }

    @application.post("/api/providers/select")
    async def api_provider_select(req: ProviderSelectRequest) -> dict[str, Any]:
        return mgr.select_provider(req.provider_id)

    @application.get("/api/secrets/status")
    async def api_secrets_status() -> dict[str, Any]:
        return await asyncio.to_thread(mgr.secrets.status)

    @application.post("/api/secrets")
    async def api_secrets_update(req: SecretUpdateRequest) -> dict[str, Any]:
        if req.key == "autodl_token" and not req.value.strip():
            autodl_busy = any(s.provider_id == "autodl" for s in mgr.sessions.list_active()) or (
                mgr.runtime_busy() and (mgr.deploying_meta or {}).get("provider_id") == "autodl"
            )
            if autodl_busy:
                raise ConflictError("当前有正在运行的 AutoDL 实例，请先安全关机后再清除 AutoDL Token。")
        try:
            await asyncio.to_thread(mgr.secrets.set, req.key, req.value)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        mgr.cached_toolchain_at = 0.0
        mgr.cached_status["last_checked_at"] = 0.0
        action = "已写入" if req.value.strip() else "已清除"
        mgr.append_log("sibox", f"凭据 {req.key} {action} ({mgr.secrets.backend})。")
        st = await asyncio.to_thread(mgr.secrets.status)
        return {"ok": True, "secrets": st}

    @application.post("/api/providers/autodl/test")
    async def api_autodl_test() -> dict[str, Any]:
        res = await mgr.autodl.test_connection()
        if res.get("ok"):
            mgr.append_log(
                "sibox",
                f"AutoDL 连通性测试通过：余额 ¥{res.get('balance_cny', 0):.2f}，在线实例 {res.get('running_count', 0)} 台。",
            )
        return res

    @application.get("/api/providers/autodl/instances")
    async def api_autodl_instances() -> dict[str, Any]:
        try:
            instances = await mgr.autodl.list_all_instances()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"instances": instances}

    @application.post("/api/providers/autodl/instances/{instance_uuid}/release")
    async def api_autodl_release(instance_uuid: str) -> dict[str, Any]:
        rc, msg = await mgr.autodl.release_instance(instance_uuid)
        if rc != 0:
            raise HTTPException(status_code=400, detail=msg)
        mgr.append_log("sibox", f"AutoDL 实例已关机并永久释放：{instance_uuid}")
        return {"ok": True, "message": msg}

    @application.get("/api/providers/ssh-hosts")
    async def api_ssh_hosts(force: int = Query(default=0, ge=0, le=1)) -> dict[str, Any]:
        hosts = await mgr.list_ssh_hosts(force=bool(force))
        return {
            "hosts": hosts,
            "accelerators": [a.model_dump() for a in mgr.ssh_host.list_accelerators()],
        }

    def _serialize_profile(p) -> dict[str, Any]:
        d = p.model_dump()
        d["constraints_locked"] = p.constraints_locked()
        d["constraints_count"] = p.constraints_count()
        return d

    def _read_local_ssh_pubkey() -> Optional[dict[str, str]]:
        ssh_dir = Path.home() / ".ssh"
        for name in ("id_ed25519.pub", "id_ecdsa.pub", "id_rsa.pub"):
            p = ssh_dir / name
            if p.is_file():
                try:
                    content = p.read_text(encoding="utf-8", errors="ignore").strip()
                except OSError:
                    content = ""
                if content:
                    return {"name": name, "path": str(p), "pubkey": content}
        return None

    @application.get("/api/profiles")
    async def api_profiles() -> dict[str, Any]:
        return {
            "profiles": [_serialize_profile(p) for p in mgr.registry.list()],
        }

    @application.post("/api/profiles/reload")
    async def api_profiles_reload() -> dict[str, Any]:
        loaded = mgr.registry.reload()
        return {"ok": True, "count": len(loaded), "profiles": [_serialize_profile(p) for p in loaded]}

    @application.get("/api/profiles/{profile_id}/yaml")
    async def api_profile_yaml(profile_id: str) -> dict[str, str]:
        try:
            raw = mgr.registry.raw_yaml(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"profile_id": profile_id, "yaml": raw}

    @application.get("/api/profiles/{profile_id}/constraints")
    async def api_profile_constraints(profile_id: str) -> dict[str, Any]:
        spec = mgr.registry.get(profile_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Unknown profile: {profile_id}")
        return {
            "profile_id": profile_id,
            "constraints": mgr.registry.raw_constraints(profile_id),
            "count": spec.constraints_count(),
            "version": spec.constraints_version,
        }

    @application.get("/api/onboarding/status")
    async def api_onboarding_status() -> dict[str, Any]:
        tc = await asyncio.to_thread(mgr.probe_toolchain, False)
        colab_auth = await asyncio.to_thread(mgr.get_colab_auth_status, False)
        ssh_hosts = mgr.ssh_host.detected_hosts()
        autodl_ok = await asyncio.to_thread(lambda: bool(mgr.secrets.get("autodl_token")))
        colab_ok = bool(colab_auth.get("authenticated"))
        colab_installed = bool(colab_auth.get("installed"))
        completed = bool(mgr.settings_store.settings.onboarding_completed)
        has_any_provider = colab_ok or autodl_ok or bool(ssh_hosts)
        mcp_clients = await asyncio.to_thread(inspect_mcp_clients)
        autostart = await asyncio.to_thread(get_autostart_status)
        ssh_pubkey = await asyncio.to_thread(_read_local_ssh_pubkey)
        return {
            "version": SIBOX_VERSION,
            "completed": completed,
            "should_auto_open": (not completed) and (not has_any_provider),
            "env": {
                "toolchain": tc,
                "ssh_pubkey": ssh_pubkey,
            },
            "providers": {
                "colab_ok": colab_ok,
                "colab_installed": colab_installed,
                "colab_auth": colab_auth,
                "autodl_configured": autodl_ok,
                "ssh_hosts": ssh_hosts,
            },
            "mcp_clients": mcp_clients,
            "autostart": autostart,
        }

    @application.post("/api/onboarding/complete")
    async def api_onboarding_complete(req: OnboardingCompleteRequest) -> dict[str, Any]:
        updated = mgr.settings_store.update({"onboarding_completed": bool(req.completed)})
        return {"ok": True, "completed": updated.onboarding_completed}

    @application.get("/api/colab/auth/status")
    async def api_colab_auth_status(live: int = Query(default=0, ge=0, le=1)) -> dict[str, Any]:
        return await asyncio.to_thread(mgr.get_colab_auth_status, bool(live))

    @application.post("/api/colab/auth/start")
    async def api_colab_auth_start() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(mgr.start_colab_oauth)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/colab/auth/complete")
    async def api_colab_auth_complete(req: ColabOAuthCompleteRequest) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(mgr.complete_colab_oauth, req.flow_id, req.code)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/colab/auth/logout")
    async def api_colab_auth_logout() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(mgr.logout_colab_auth)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/colab/install")
    async def api_colab_install() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(mgr.install_colab_cli)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/mcp/install")
    async def api_mcp_install(req: McpInstallRequest) -> dict[str, Any]:
        try:
            res = await asyncio.to_thread(install_mcp_client, req.client_id, dry_run=req.dry_run)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        if not req.dry_run:
            mgr.cached_toolchain_at = 0.0
            mgr.append_log("sibox", f"已为 {res['name']} 注册 sibox-mcp ({res['path']})")
        clients = await asyncio.to_thread(inspect_mcp_clients)
        return {
            "ok": True,
            "result": res,
            "clients": clients,
        }

    @application.get("/api/autostart")
    async def api_autostart_get() -> dict[str, Any]:
        return await asyncio.to_thread(get_autostart_status)

    @application.post("/api/autostart")
    async def api_autostart_set(req: AutostartRequest) -> dict[str, Any]:
        res = await asyncio.to_thread(enable_autostart if req.enabled else disable_autostart)
        mgr.append_log("sibox", f"macOS 登录自启已{'开启' if res.get('enabled') else '关闭'} ({res.get('plist_path')})")
        return res

    @application.post("/api/runtime/start")
    async def api_runtime_start(req: RuntimeStartRequest) -> dict[str, Any]:
        try:
            return await mgr.start_interactive(
                profile_id=req.profile_id,
                provider_id=req.provider_id,
                accelerator=req.accelerator,
                params=req.params,
                auto_grab=req.auto_grab,
                interval_sec=req.interval_sec,
                max_attempts=req.max_attempts,
                high_mem=req.high_mem,
                hf_token=req.hf_token,
                mount_drive=req.mount_drive,
                input_local_path=req.input_local_path,
                smoke=req.smoke,
                source_tag=req.source_tag,
                conflict_strategy=req.conflict_strategy,
                target_session_id=req.target_session_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/runtime/exec")
    async def api_runtime_exec(req: RemoteExecRequest) -> dict[str, Any]:
        return await mgr.remote_exec(req.command, timeout=req.timeout, source_tag=req.source_tag)

    @application.post("/api/runtime/cancel")
    async def api_runtime_cancel() -> dict[str, Any]:
        return await mgr.cancel_runtime()

    @application.post("/api/runtime/stop")
    async def api_runtime_stop(req: RuntimeStopRequest) -> dict[str, Any]:
        return await mgr.stop_runtime(
            sync_first=req.sync_first,
            release_instance=req.release_instance,
            session_id=req.session_id,
            stop_all=req.stop_all,
        )

    @application.post("/api/tunnel/start")
    async def api_tunnel_start() -> dict[str, Any]:
        return await mgr.start_tunnel_only()

    @application.post("/api/tunnel/stop")
    async def api_tunnel_stop() -> dict[str, Any]:
        return await mgr.stop_tunnel_only()

    @application.post("/api/sync/now")
    async def api_sync_now() -> dict[str, Any]:
        return await mgr.sync_now()

    @application.post("/api/sync/push-path")
    async def api_sync_push_path(req: PushPathRequest) -> dict[str, Any]:
        return await mgr.push_local_path(req.local_path, profile_id=req.profile_id)

    @application.post("/api/sync/upload")
    async def api_sync_upload(
        profile_id: str = Form(default="comfyui"),
        files: list[UploadFile] = File(...),
    ) -> dict[str, Any]:
        profile = mgr.registry.get(profile_id)
        if not profile:
            raise HTTPException(status_code=404, detail=f"未知场景: {profile_id}")

        stage_dir = STAGING_DIR / profile.id
        stage_dir.mkdir(parents=True, exist_ok=True)
        saved: list[str] = []
        for f in files:
            raw_name = f.filename or ""
            if not raw_name or "/" in raw_name or "\\" in raw_name or ".." in raw_name:
                raise HTTPException(status_code=400, detail=f"非法文件名: {raw_name}")
            dest = resolve_confined(stage_dir, raw_name)
            data = await f.read()
            dest.write_bytes(data)
            saved.append(dest.name)

        pushed = None
        target_sess = mgr.find_session_for_profile(profile.id)
        if target_sess is not None:
            pushed = await mgr.sync_manager.push_inputs(
                mgr.get_provider(target_sess.provider_id),
                mgr.tunnel_pool.get(target_sess.session_id),
                target_sess.session_name,
                profile,
                stage_dir,
            )
        elif not mgr.sessions.list_active() and mgr.cached_status.get("vm_active") and mgr.active_profile_id == profile.id:
            pushed = await mgr.sync_manager.push_inputs(
                mgr.active_provider(),
                mgr.tunnel,
                mgr.session_name,
                profile,
                stage_dir,
            )
        return {
            "ok": True,
            "profile_id": profile.id,
            "saved": saved,
            "staged_count": mgr.count_staged_files(profile.id),
            "pushed": pushed,
        }

    @application.post("/api/idle/snooze")
    async def api_idle_snooze(
        minutes: int = Query(default=20, ge=5, le=120),
        session_id: Optional[str] = Query(default=None),
    ) -> dict[str, Any]:
        return mgr.idle_guard_pool.snooze(session_id or mgr.active_session_id, minutes=minutes)

    @application.get("/api/jobs")
    async def api_jobs_list() -> dict[str, Any]:
        return {
            "jobs": [j.model_dump() for j in mgr.job_runner.list_jobs()],
            "stats": mgr.job_runner.stats(),
        }

    @application.post("/api/jobs")
    async def api_jobs_create(req: JobCreateRequest) -> dict[str, Any]:
        profile = mgr.registry.get(req.profile_id)
        if not profile:
            raise HTTPException(status_code=404, detail=f"未知场景: {req.profile_id}")
        if not profile.supports_batch:
            raise HTTPException(status_code=400, detail=f"场景 {profile.name} 仅支持交互模式")
        try:
            accel = mgr._validate_target(req.provider_id, req.accelerator)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        job = mgr.job_runner.enqueue(
            profile_id=profile.id,
            profile_name=profile.name,
            provider_id=req.provider_id,
            accelerator=accel,
            params=req.params,
            input_local_path=req.input_local_path,
            smoke=req.smoke,
            auto_stop=req.auto_stop,
            sync_interval_minutes=req.sync_interval_minutes,
        )
        mgr.append_log("job", f"已提交批处理作业 {job.id}：{profile.name} ({req.provider_id}:{accel})")
        return {"ok": True, "job": job.model_dump()}

    @application.post("/api/jobs/{job_id}/cancel")
    async def api_jobs_cancel(job_id: str) -> dict[str, Any]:
        if not mgr.job_runner.cancel(job_id):
            raise HTTPException(status_code=404, detail="未找到可取消的作业")
        return {"ok": True}

    @application.delete("/api/jobs/{job_id}")
    async def api_jobs_delete(job_id: str) -> dict[str, Any]:
        if not mgr.job_runner.delete(job_id):
            raise HTTPException(status_code=400, detail="作业正在运行或不存在")
        return {"ok": True}

    @application.get("/api/artifacts")
    async def api_artifacts(
        modality: str = Query(default="all"),
        q: str = Query(default=""),
        tag: str = Query(default=""),
    ) -> dict[str, Any]:
        all_items = mgr.list_artifacts(modality="all")
        summary = summarize_artifacts(all_items)
        items = mgr.list_artifacts(modality=modality, query=q, tag=tag)
        return {"artifacts": items, "summary": summary, "root": str(ARTIFACTS_DIR)}

    @application.post("/api/artifacts/meta")
    async def api_artifacts_meta(req: ArtifactMetaRequest) -> dict[str, Any]:
        saved = mgr.update_artifact_meta(
            req.rel_path,
            tags=req.tags,
            notes=req.notes,
            prompt=req.prompt,
            seed=req.seed,
        )
        return {"ok": True, "meta": saved}

    @application.delete("/api/artifacts/{rel_path:path}")
    async def api_artifacts_delete(rel_path: str) -> dict[str, Any]:
        return mgr.delete_artifact(rel_path)

    @application.get("/media/{rel_path:path}")
    async def api_media(rel_path: str) -> FileResponse:
        target = resolve_confined(ARTIFACTS_DIR, rel_path)
        if not target.is_file():
            raise HTTPException(status_code=404, detail="File not found")
        media_type, _ = mimetypes.guess_type(str(target))
        return FileResponse(path=target, media_type=media_type or "application/octet-stream")

    @application.post("/api/artifacts/open-folder")
    async def api_open_folder() -> dict[str, Any]:
        def _open():
            ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
            opener = shutil.which("open") or shutil.which("xdg-open")
            if opener:
                subprocess.Popen([opener, str(ARTIFACTS_DIR)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        await asyncio.to_thread(_open)
        return {"ok": True, "path": str(ARTIFACTS_DIR)}

    @application.post("/api/artifacts/last-frame")
    async def api_last_frame(req: LastFrameRequest) -> dict[str, Any]:
        src = resolve_confined(ARTIFACTS_DIR, req.video)
        out_rel = req.output or f"{src.parent.relative_to(ARTIFACTS_DIR).as_posix()}/{src.stem}_last_frame.png"
        dst = resolve_confined(ARTIFACTS_DIR, out_rel)
        try:
            out_path = await mgr.run_last_frame(src, dst)
            return {"ok": True, "output": out_path.relative_to(ARTIFACTS_DIR).as_posix()}
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/artifacts/concat")
    async def api_concat(req: ConcatRequest) -> dict[str, Any]:
        clips = [resolve_confined(ARTIFACTS_DIR, c) for c in req.clips]
        out_rel = req.output or "comfyui/sibox_concat_final.mp4"
        dst = resolve_confined(ARTIFACTS_DIR, out_rel)
        try:
            out_path = await mgr.run_concat(clips, dst, req.crossfade)
            return {"ok": True, "output": out_path.relative_to(ARTIFACTS_DIR).as_posix()}
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/artifacts/upscale")
    async def api_upscale(req: UpscaleRequest) -> dict[str, Any]:
        src = resolve_confined(ARTIFACTS_DIR, req.input)
        out_rel = req.output or f"{src.parent.relative_to(ARTIFACTS_DIR).as_posix()}/{src.stem}_2x.mp4"
        dst = resolve_confined(ARTIFACTS_DIR, out_rel)
        try:
            out_path = await mgr.run_upscale(src, dst, req.batch, req.model)
            return {"ok": True, "output": out_path.relative_to(ARTIFACTS_DIR).as_posix()}
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.post("/api/comfy/check")
    async def api_comfy_check() -> dict[str, Any]:
        try:
            return await mgr.run_comfy_check()
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/api/billing/ledger")
    async def api_ledger() -> dict[str, Any]:
        return mgr.ledger.summary()

    @application.get("/api/settings")
    async def api_settings_get() -> dict[str, Any]:
        return mgr.settings_store.settings.model_dump()

    @application.post("/api/settings")
    async def api_settings_update(patch: dict[str, Any]) -> dict[str, Any]:
        try:
            updated = mgr.settings_store.update(patch)
            return updated.model_dump()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/api/mcp/config")
    async def api_mcp_config() -> dict[str, Any]:
        tc = await asyncio.to_thread(mgr.probe_toolchain, False)
        clients = await asyncio.to_thread(inspect_mcp_clients)
        snippet = {
            "sibox-mcp": {
                "command": str(BASE_DIR / "bin" / "sibox-mcp"),
                "env": {"SIBOX_API_URL": "http://127.0.0.1:7870"},
            }
        }
        return {
            "registered": bool(tc.get("sibox_mcp", {}).get("ok")),
            "command": str(BASE_DIR / "bin" / "sibox-mcp"),
            "snippet": json.dumps(snippet, ensure_ascii=False, indent=2),
            "clients": clients,
            "tools": [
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
            ],
        }

    @application.post("/api/menubar/launch")
    async def api_menubar_launch() -> dict[str, Any]:
        script = BASE_DIR / "menubar.sh"
        if not script.is_file():
            raise HTTPException(status_code=404, detail="menubar.sh 不存在")
        subprocess.Popen(
            [str(script)],
            cwd=str(BASE_DIR),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "message": "已启动 macOS 状态栏助手 SiboxBar"}

    @application.get("/api/logs/stream")
    async def api_logs_stream() -> StreamingResponse:
        q = mgr.events.subscribe(maxsize=300)

        async def _gen():
            try:
                init_payload = {
                    "type": "init",
                    "logs": list(mgr.logs),
                    "progress": mgr.last_progress,
                }
                yield f"data: {json.dumps(init_payload, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=15.0)
                        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                mgr.events.unsubscribe(q)

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @application.get("/api/diagnostics/bundle")
    async def api_diagnostics_bundle() -> Response:
        payload = await asyncio.to_thread(build_diagnostics_bundle, mgr)
        return Response(
            content=payload,
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="sibox-diagnostics.zip"'},
        )

    @application.post("/api/logs/clear")
    async def api_logs_clear() -> dict[str, bool]:
        mgr.clear_logs()
        return {"ok": True}

    return application


app = create_app()
manager = app.state.manager
API_TOKEN = app.state.api_token
