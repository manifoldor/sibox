/* Sibox Studio — Modular ES Entry Controller */
import {
  api,
  artifactsQueryUrl,
  copyText,
  esc,
  fmtDuration,
  isEn,
  locProvider,
  showToast,
  state,
  t,
} from "./js/state.js";
import { renderLogRowsHtml, renderWorkbench } from "./js/views/workbench.js";
import { renderProfiles } from "./js/views/profiles.js";
import { renderJobs } from "./js/views/jobs.js";
import { renderArtifacts, renderArtifactsContentHtml } from "./js/views/artifacts.js";
import { renderCompute } from "./js/views/compute.js";
import { renderLogs } from "./js/views/logs.js";
import {
  closeLaunchDrawer,
  closeModal,
  confirmDeleteArtifact,
  openLaunchDrawer,
  openOnboardingWizard,
  openProfileYamlModal,
  openStopModal,
  openUploadModal,
  renderDrawerBody,
  renderOnboardingWizard,
  renderProfileSpecModal,
  selectDrawerTargetSession,
  switchDrawerProfile,
  switchDrawerProvider,
} from "./js/modals.js";

let sseSource = null;
let sseWasDisconnected = false;
let artifactSearchTimer = null;
let lastRenderSig = "";

function computeViewSignature() {
  const st = state.status || {};
  const cloud = st.cloud || {};
  const hw = st.hardware || {};
  const billing = st.billing || {};
  const jobs = state.jobsData?.jobs || [];
  const arts = state.artifacts || [];

  switch (state.view) {
    case "workbench":
      return JSON.stringify([
        state.uiLanguage,
        state.providerId,
        st.active_session_id,
        (st.sessions || []).map((s) => [s.session_id, s.profile_id, s.profile_ids, s.status]),
        st.deploying,
        cloud.vm_active,
        st.runtime_busy,
        st.active_profile_id,
        st.active_accelerator,
        st.progress,
        billing.balance,
        billing.uptime_seconds,
        hw.gpu_util,
        hw.vram_used_gb,
        hw.temp_c,
        st.sync?.status,
        st.sync?.last_sync_at,
        st.idle_guard?.seconds_left,
        jobs.slice(0, 2).map((j) => [j.id, j.status, j.progress]),
        arts.slice(0, 3).map((a) => [a.id, a.mtime]),
        state.logs.length,
      ]);
    case "jobs":
      return JSON.stringify([
        state.uiLanguage,
        state.jobsData?.stats,
        jobs.map((j) => [j.id, j.status, j.progress, j.stage, j.ended_at]),
      ]);
    case "artifacts":
      return JSON.stringify([
        state.uiLanguage,
        state.artifactFilter,
        state.artifactQuery,
        state.artifactTag,
        state.selectedArtifactId,
        state.concatQueue.length,
        cloud.vm_active,
        arts.map((a) => [a.id, a.mtime, a.tags]),
      ]);
    default:
      return state.view + ":" + state.uiLanguage;
  }
}

function shouldDeferViewRerender() {
  const root = document.getElementById("view-container");
  if (!root) return false;
  const activeEl = document.activeElement;
  if (
    activeEl &&
    root.contains(activeEl) &&
    ["INPUT", "TEXTAREA", "SELECT"].includes(activeEl.tagName)
  ) {
    return true;
  }
  const mediaEls = root.querySelectorAll("video, audio");
  for (const el of mediaEls) {
    if (!el.paused && !el.ended) return true;
  }
  if (state.view === "artifacts" && root.querySelector("#viewer-3d-canvas canvas")) {
    const sel = state.artifacts.find((a) => a.id === state.selectedArtifactId) || state.artifacts[0];
    if (sel && sel.type_key === "3d") return true;
  }
  return false;
}

export async function refreshAll(forceStatus = false) {
  const [st, prov, prof, jobs, arts, ledger, settings, mcpCfg, onb, colabAuth] = await Promise.all([
    api(`/api/status?force=${forceStatus ? 1 : 0}`),
    api("/api/providers"),
    api("/api/profiles"),
    api("/api/jobs"),
    api(artifactsQueryUrl()),
    api("/api/billing/ledger"),
    api("/api/settings"),
    api("/api/mcp/config"),
    api("/api/onboarding/status").catch(() => null),
    api("/api/colab/auth/status?live=0").catch(() => null),
  ]);
  state.status = st;
  state.providerId = st.provider_id || prov.active_provider_id || "colab";
  state.providers = prov.providers || [];
  state.accelerators = prov.accelerators || [];
  state.autodlAccelerators = prov.autodl_accelerators || [];
  state.autodlConfigured = Boolean(prov.autodl_configured ?? st.autodl_configured);
  state.secretsStatus = prov.secrets || st.secrets_status || null;
  state.sshAccelerators = prov.ssh_accelerators || [];
  state.profiles = prof.profiles || [];
  state.jobsData = jobs || state.jobsData;
  state.artifacts = arts.artifacts || [];
  state.artifactSummary = arts.summary || { count: state.artifacts.length, total_human: "--", all_tags: [] };
  state.ledger = ledger || state.ledger;
  state.settings = settings;
  state.mcpConfig = mcpCfg;
  if (onb) state.onboarding = onb;
  if (colabAuth) state.colabAuth = colabAuth;
  else if (onb?.providers?.colab_auth) state.colabAuth = onb.providers.colab_auth;
  if (settings?.ui_language && window.SiboxI18n) {
    state.uiLanguage = settings.ui_language;
    window.SiboxI18n.setLang(settings.ui_language);
  }

  if (!state.selectedArtifactId && state.artifacts.length > 0) {
    state.selectedArtifactId = state.artifacts[0].id;
  }
  updateChrome();
  renderCurrentView();
}

export async function refreshLight() {
  try {
    const [st, jobs, arts] = await Promise.all([
      api("/api/status?force=0"),
      api("/api/jobs"),
      api(artifactsQueryUrl()),
    ]);
    state.status = st;
    state.providerId = st.provider_id || state.providerId;
    if (st.autodl_configured !== undefined) state.autodlConfigured = Boolean(st.autodl_configured);
    if (st.secrets_status) state.secretsStatus = st.secrets_status;
    state.jobsData = jobs || state.jobsData;
    state.artifacts = arts.artifacts || [];
    state.artifactSummary = arts.summary || state.artifactSummary;
    updateChrome();
    if (["workbench", "jobs", "artifacts"].includes(state.view)) {
      if (shouldDeferViewRerender()) return;
      const nextSig = computeViewSignature();
      if (nextSig !== lastRenderSig) {
        renderCurrentView();
      }
    }
  } catch {
    // ignore transient poll error
  }
}

function setSseBannerVisible(visible) {
  const banner = document.getElementById("sse-offline-banner");
  if (!banner) return;
  const txtEl = document.getElementById("sse-offline-text");
  const btnEl = document.getElementById("btn-sse-retry");
  if (txtEl) txtEl.textContent = t("sse.reconnecting", "与本地服务连接已断开，正在自动重连…");
  if (btnEl) btnEl.textContent = t("sse.retryNow", "立即重连");
  banner.classList.toggle("hidden", !visible);
}

function connectLogStream() {
  if (sseSource) sseSource.close();
  sseSource = new EventSource("/api/logs/stream");
  sseSource.onopen = () => {
    setSseBannerVisible(false);
    if (sseWasDisconnected) {
      sseWasDisconnected = false;
      showToast(t("sse.reconnectedToast", "已恢复与本地服务的连接"));
      refreshAll(false);
    }
  };
  sseSource.onerror = () => {
    sseWasDisconnected = true;
    setSseBannerVisible(true);
  };
  sseSource.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "init") {
        setSseBannerVisible(false);
        state.logs = msg.logs || [];
        if (state.status && msg.progress) state.status.progress = msg.progress;
        updateChrome();
        if (state.view === "workbench" || state.view === "logs") renderCurrentView();
        if (sseWasDisconnected) {
          sseWasDisconnected = false;
          refreshAll(false);
        }
      } else if (msg.type === "log") {
        state.logs.push(msg);
        if (state.logs.length > 1000) state.logs.shift();
        document.getElementById("nav-logs-count").textContent = String(state.logs.length);
        if (state.view === "workbench" || state.view === "logs") renderLogStreamOnly();
      } else if (msg.type === "progress") {
        if (state.status) state.status.progress = msg.progress;
        if (state.view === "workbench") renderCurrentView();
      } else if (msg.type === "state_dirty") {
        refreshLight();
      }
    } catch {
      // ignore parse errors
    }
  };
}

export function updateChrome() {
  const st = state.status;
  const cloud = st?.cloud || {};
  const billing = st?.billing || {};
  const runtimeBusy = Boolean(st?.runtime_busy);
  const vmActive = Boolean(cloud.vm_active);
  const pid = st?.provider_id || state.providerId;

  document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.nav === state.view);
  });

  document.getElementById("nav-profiles-count").textContent = String(state.profiles.length || 7);
  const activeJobsCount = (state.jobsData.stats?.running || 0) + (state.jobsData.stats?.queued || 0);
  document.getElementById("nav-jobs-count").textContent = String(activeJobsCount);
  document.getElementById("nav-artifacts-count").textContent = String(state.artifacts.length);
  document.getElementById("nav-logs-count").textContent = String(state.logs.length);

  const isSsh = pid === "ssh_host";
  const isAutodl = pid === "autodl";
  const bUnit = billing.billing_unit || (isAutodl ? "CNY" : "CU");
  const balText = billing.balance != null
    ? (bUnit === "CNY" ? `¥${Number(billing.balance).toFixed(2)}` : `${Number(billing.balance).toFixed(2)} CU`)
    : (isAutodl ? (state.autodlConfigured ? "-- CNY" : t("provider.autodlMissing", "待配")) : "-- CU");
  document.getElementById("cu-balance-text").textContent = balText;

  const provObj = state.providers.find((p) => p.id === pid);
  const provLabel = document.getElementById("provider-btn-label");
  if (provLabel && provObj) provLabel.textContent = locProvider(provObj).name;

  const pill = document.getElementById("topbar-status-pill");
  const stopBtn = document.getElementById("topbar-stop-btn");
  const navDot = document.getElementById("nav-workbench-dot");

  if (runtimeBusy) {
    const accel = st?.active_accelerator || "";
    const pct = st?.progress?.percent ? ` · ${st.progress.percent}%` : "";
    pill.innerHTML = `<span class="dot dot-amber pulse"></span><span style="color:var(--md-warning-ink);font-weight:500">${esc(t("topbar.deploying", "部署中"))} · ${esc(accel)}</span><span class="mono">${esc(pct)}</span>`;
    navDot.className = "dot dot-amber pulse";
    stopBtn.disabled = false;
    stopBtn.className = "pill-btn pill-danger-soft";
    const abortLabel = isSsh ? t("topbar.abortSsh", "中止并释放") : (isAutodl ? t("topbar.abortAutodl", "中止并关机") : t("topbar.abortStop", "中止并停机"));
    stopBtn.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg><span>${esc(abortLabel)}</span>`;
  } else if (vmActive) {
    const accel = st?.active_accelerator || cloud.hardware || "VM";
    const sessCount = (st?.sessions || []).length;
    const extraBadge = sessCount > 1 ? ` <span class="chip chip-primary mono" style="padding:0 6px">+${sessCount - 1}</span>` : "";
    pill.innerHTML = `<span class="dot dot-green pulse"></span><span style="color:var(--md-success-ink);font-weight:500">${esc(accel)}</span><span style="color:var(--md-ink-muted)">·</span><span class="mono">${fmtDuration(billing.uptime_seconds)}</span>${extraBadge}`;
    navDot.className = "dot dot-green pulse";
    stopBtn.disabled = false;
    stopBtn.className = "pill-btn pill-danger-soft";
    const stopLabel = isSsh ? t("topbar.stopSafeSsh", "同步并释放服务") : (isAutodl ? t("topbar.stopSafeAutodl", "同步并安全关机") : t("topbar.stopSafe", "同步并停机"));
    stopBtn.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg><span>${esc(stopLabel)}</span>`;
  } else {
    const idleMsg = isSsh ? t("topbar.idleSsh", "SSH 待命 · 0 算力") : (isAutodl ? t("topbar.idleAutodl", "AutoDL 待命 · ¥0.00/h") : t("topbar.idleColab", "已停机 · 0.00 CU/h"));
    pill.innerHTML = `<span class="dot dot-gray"></span><span style="color:var(--md-ink-muted)">${esc(idleMsg)}</span>`;
    navDot.className = "dot dot-gray";
    stopBtn.disabled = true;
    stopBtn.className = "pill-btn pill-muted";
    stopBtn.innerHTML = `<span>${esc(t("topbar.stopped", "已停机"))}</span>`;
  }

  const pop = document.getElementById("provider-menu");
  if (pop) {
    pop.innerHTML = `<div class="provider-pop-title">${esc(t("provider.menuTitle", "算力后端"))}</div>` +
      state.providers.map((p) => {
        const lp = locProvider(p);
        const selected = p.id === pid;
        const canSelect = p.status === "active";
        const subMeta = p.meta?.detected_hosts?.length ? p.meta.detected_hosts.join(", ") : lp.subtitle;
        return `
          <button type="button" class="provider-item ${selected ? "active" : ""}" data-provider-select="${esc(p.id)}">
            <div style="display:flex;align-items:center;gap:10px;min-width:0">
              <span class="dot ${canSelect ? (selected ? "dot-green" : "dot-blue") : "dot-gray"}"></span>
              <div style="min-width:0">
                <div style="font-weight:600;color:var(--md-ink)">${esc(lp.name)}</div>
                <div style="color:var(--md-ink-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(subMeta)}</div>
              </div>
            </div>
            <span class="chip ${canSelect ? (selected ? "chip-success" : "chip-blue") : "chip-muted"}">${selected ? esc(t("provider.activeBadge", "默认")) : esc(lp.subtitle)}</span>
          </button>
        `;
      }).join("");
  }

  const tc = st?.toolchain;
  if (tc) {
    const chips = [];
    if (tc.colab) {
      const colabChip = tc.colab.ok ? "colab ✓" : (tc.colab.installed ? (isEn() ? "colab auth" : "colab 待登") : (isEn() ? "colab missing" : "colab 缺失"));
      chips.push(`<span class="mini-chip">${esc(colabChip)}</span>`);
    }
    if (tc.autodl) chips.push(`<span class="mini-chip">${esc(tc.autodl.ok ? "AutoDL ✓" : (isEn() ? "AutoDL unset" : "AutoDL 待配"))}</span>`);
    if (tc.rsync) chips.push(`<span class="mini-chip">${esc(tc.rsync.ok ? "rsync ✓" : (isEn() ? "tar sync" : "tar 同步"))}</span>`);
    if (tc.sibox_mcp) chips.push(`<span class="mini-chip">${esc(tc.sibox_mcp.ok ? "MCP ✓" : (isEn() ? "MCP unset" : "MCP 未配"))}</span>`);
    document.getElementById("sidebar-toolchain-chips").innerHTML = chips.join("");
  }
}

export function navigate(view) {
  state.view = view;
  updateChrome();
  renderCurrentView();
  document.querySelector(".workspace-sheet").scrollTop = 0;
}

export function renderCurrentView() {
  const root = document.getElementById("view-container");
  switch (state.view) {
    case "workbench": root.innerHTML = renderWorkbench(); break;
    case "profiles":  root.innerHTML = renderProfiles(); break;
    case "jobs":      root.innerHTML = renderJobs(); break;
    case "artifacts":
      root.innerHTML = renderArtifacts();
      mountActive3DViewer();
      break;
    case "compute":   root.innerHTML = renderCompute(); break;
    case "logs":      root.innerHTML = renderLogs(); break;
  }
  lastRenderSig = computeViewSignature();
}

export function mountActive3DViewer() {
  const box = document.getElementById("viewer-3d-canvas");
  if (!box || !window.SiboxViewer3D) return;
  const current = state.artifacts.find((a) => a.id === state.selectedArtifactId) || state.artifacts[0] || null;
  if (current && current.type_key === "3d") {
    window.SiboxViewer3D.mount(box, current.media_url, current.name);
  }
}

export function renderLogStreamOnly() {
  const container = document.getElementById("live-log-rows");
  if (!container) return;
  container.innerHTML = renderLogRowsHtml(state.view === "workbench" ? 6 : 120);
}

// ============================================================================
// Runtime, Jobs, Artifacts, Settings & Auth Actions
// ============================================================================
export async function submitLaunchDrawer() {
  try {
    if (state.drawerMode === "batch") {
      const res = await api("/api/jobs", {
        method: "POST",
        body: JSON.stringify({
          profile_id: state.drawerProfileId,
          provider_id: state.drawerProviderId,
          accelerator: state.drawerGpuId,
          params: state.drawerParams,
          input_local_path: state.drawerInputLocalPath,
          smoke: state.drawerSmoke,
          auto_stop: state.drawerBatchAutoStop,
          sync_interval_minutes: state.settings?.sync_interval_minutes || 10,
        }),
      });
      closeLaunchDrawer();
      showToast(`已提交批处理作业 ${res.job.id} (${res.job.provider_id}:${res.job.accelerator})`);
      await refreshAll(false);
      navigate("jobs");
    } else {
      const hasActive = Boolean((state.status?.sessions || []).length > 0 || state.status?.cloud?.vm_active);
      const res = await api("/api/runtime/start", {
        method: "POST",
        body: JSON.stringify({
          profile_id: state.drawerProfileId,
          provider_id: state.drawerProviderId,
          accelerator: state.drawerGpuId,
          params: state.drawerParams,
          auto_grab: state.drawerAutoGrab,
          interval_sec: state.drawerIntervalSec,
          max_attempts: state.drawerMaxAttempts,
          hf_token: state.drawerHfToken,
          mount_drive: state.drawerMountDrive,
          input_local_path: state.drawerInputLocalPath,
          smoke: state.drawerSmoke,
          source_tag: "ui",
          conflict_strategy: hasActive ? (state.drawerConflictStrategy || "replace") : "parallel",
          target_session_id: state.drawerTargetSessionId || null,
        }),
      });
      closeLaunchDrawer();
      showToast(`已启动部署：${res.profile_id} (${res.provider_id}:${res.accelerator})`);
      await refreshLight();
      navigate("workbench");
    }
  } catch (err) {
    showToast(`操作失败：${err.message}`);
  }
}

export async function confirmStopRuntime() {
  const syncFirst = document.getElementById("chk-sync-before-stop")?.checked ?? true;
  const releaseInstance = document.getElementById("chk-release-autodl")?.checked ?? false;
  const stopAll = Boolean(document.getElementById("chk-stop-all-sessions")?.checked);
  const targetSessionId = stopAll ? null : state.stopModalSessionId;
  state.stopModalSessionId = null;
  closeModal();
  try {
    showToast("正在执行同步并停机/释放...");
    await api("/api/runtime/stop", {
      method: "POST",
      body: JSON.stringify({
        sync_first: syncFirst,
        release_instance: releaseInstance,
        session_id: targetSessionId,
        stop_all: stopAll,
      }),
    });
    await refreshAll(true);
    showToast("已完成清理与同步。");
  } catch (err) {
    showToast(`停机异常：${err.message}`);
  }
}

export async function selectSession(sessionId) {
  if (!sessionId) return;
  try {
    await api("/api/sessions/select", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId }),
    });
    await refreshAll(false);
  } catch (err) {
    showToast(`切换实例失败：${err.message}`);
  }
}

function rerenderColabAuthHost(prefix) {
  if (prefix === "wiz" && !document.getElementById("m3-modal-backdrop").classList.contains("hidden")) {
    renderOnboardingWizard();
  } else {
    renderCurrentView();
  }
}

export async function installColabCliNow(prefix) {
  state.colabBusy = "install";
  rerenderColabAuthHost(prefix);
  try {
    const res = await api("/api/colab/install", { method: "POST" });
    if (res.auth) state.colabAuth = res.auth;
    await refreshAll(false);
    if (prefix === "wiz") state.onboarding = await api("/api/onboarding/status").catch(() => state.onboarding);
    showToast("已安装 google-colab-cli，现在可点击「连接 Google 账号」");
  } catch (err) {
    showToast(`安装失败：${err.message}`);
  } finally {
    state.colabBusy = "";
    rerenderColabAuthHost(prefix);
  }
}

export async function startColabOAuthNow(prefix) {
  state.colabBusy = "start";
  state.colabLogoutConfirm = null;
  rerenderColabAuthHost(prefix);
  try {
    const res = await api("/api/colab/auth/start", { method: "POST" });
    state.colabOAuthFlow = { flow_id: res.flow_id, auth_url: res.auth_url, prefix };
    window.open(res.auth_url, "_blank", "noopener,noreferrer");
    showToast("已生成并尝试打开 Google 授权页，请复制授权码粘贴回来");
  } catch (err) {
    showToast(`发起 Google 授权失败：${err.message}`);
  } finally {
    state.colabBusy = "";
    rerenderColabAuthHost(prefix);
    setTimeout(() => document.getElementById(`${prefix}-colab-code`)?.focus(), 60);
  }
}

export async function completeColabOAuthNow(prefix) {
  const flow = state.colabOAuthFlow;
  const rawCode = (document.getElementById(`${prefix}-colab-code`)?.value || "").trim();
  if (!flow?.flow_id) {
    showToast("请先点击「连接 Google 账号」生成授权链接");
    return;
  }
  if (!rawCode) {
    showToast("请先粘贴 Google 页面显示的授权码");
    return;
  }
  state.colabBusy = "complete";
  rerenderColabAuthHost(prefix);
  try {
    const res = await api("/api/colab/auth/complete", {
      method: "POST",
      body: JSON.stringify({ flow_id: flow.flow_id, code: rawCode }),
    });
    state.colabOAuthFlow = null;
    if (res.auth) state.colabAuth = res.auth;
    await refreshAll(true);
    if (prefix === "wiz") state.onboarding = await api("/api/onboarding/status").catch(() => state.onboarding);
    showToast("Google 账号授权成功！凭证已安全存入系统钥匙串");
  } catch (err) {
    showToast(`授权失败：${err.message}`);
  } finally {
    state.colabBusy = "";
    rerenderColabAuthHost(prefix);
  }
}

export function cancelColabOAuthFlow() {
  const prefix = state.colabOAuthFlow?.prefix || "compute";
  state.colabOAuthFlow = null;
  rerenderColabAuthHost(prefix);
}

export async function verifyColabAuthNow(prefix) {
  state.colabBusy = "verify";
  rerenderColabAuthHost(prefix);
  try {
    const res = await api("/api/colab/auth/status?live=1");
    state.colabAuth = res;
    if (state.onboarding?.providers) {
      state.onboarding.providers.colab_auth = res;
      state.onboarding.providers.colab_ok = Boolean(res.authenticated);
    }
    showToast(res.message || "Google Colab 状态已更新");
  } catch (err) {
    showToast(`校验失败：${err.message}`);
  } finally {
    state.colabBusy = "";
    rerenderColabAuthHost(prefix);
  }
}

export function confirmLogoutColabAuth(prefix) {
  state.colabLogoutConfirm = prefix;
  rerenderColabAuthHost(prefix);
}

export function cancelLogoutColabAuth() {
  state.colabLogoutConfirm = null;
  rerenderColabAuthHost(!document.getElementById("m3-modal-backdrop").classList.contains("hidden") ? "wiz" : "compute");
}

export async function logoutColabAuthNow(prefix) {
  state.colabBusy = "logout";
  rerenderColabAuthHost(prefix);
  try {
    const res = await api("/api/colab/auth/logout", { method: "POST" });
    state.colabLogoutConfirm = null;
    state.colabOAuthFlow = null;
    if (res.auth) state.colabAuth = res.auth;
    await refreshAll(true);
    if (prefix === "wiz") state.onboarding = await api("/api/onboarding/status").catch(() => state.onboarding);
    showToast("已清除 Google Colab 本地授权，可随时重新连接其他账号");
  } catch (err) {
    showToast(`退出授权失败：${err.message}`);
  } finally {
    state.colabBusy = "";
    rerenderColabAuthHost(prefix);
  }
}

export async function installMcpClientNow(clientId, keepWizard = false) {
  try {
    const res = await api("/api/mcp/install", {
      method: "POST",
      body: JSON.stringify({ client_id: clientId, dry_run: false }),
    });
    if (state.onboarding) state.onboarding.mcp_clients = res.clients || [];
    await refreshAll(false);
    if (keepWizard) renderOnboardingWizard();
    showToast(`已为 ${res.result?.name || clientId} 注册 sibox-mcp`);
  } catch (err) {
    showToast(`MCP 写入失败：${err.message}`);
  }
}

export async function toggleAutostartNow(enabled, keepWizard = false) {
  try {
    const res = await api("/api/autostart", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    });
    if (state.onboarding) state.onboarding.autostart = res;
    if (keepWizard) renderOnboardingWizard();
    else renderCurrentView();
    showToast(res.enabled ? "已开启 macOS 开机自启" : "已关闭 macOS 开机自启");
  } catch (err) {
    showToast(`自启设置失败：${err.message}`);
  }
}

export async function completeOnboardingNow() {
  try {
    await api("/api/onboarding/complete", { method: "POST", body: JSON.stringify({ completed: true }) });
  } catch {
    // ignore
  }
  closeModal();
  await refreshAll(false);
  showToast("引导完成！点击工作台「+ 新建运行」即可按需启动算力。");
}

export async function switchProvider(pid) {
  try {
    await api("/api/providers/select", { method: "POST", body: JSON.stringify({ provider_id: pid }) });
    await refreshAll(false);
    const label = pid === "ssh_host" ? "SSH 自建显卡节点" : (pid === "autodl" ? "AutoDL 算力云" : "Google Colab");
    showToast(`已切换至 ${label}`);
  } catch (err) {
    showToast(err.message);
  }
}

export async function saveSecretKey(key, inputId) {
  const el = document.getElementById(inputId);
  const val = (el?.value || "").trim();
  if (!val) {
    showToast("请先输入有效 Token 再保存");
    return;
  }
  try {
    await api("/api/secrets", { method: "POST", body: JSON.stringify({ key, value: val }) });
    if (el) el.value = "";
    state.autodlTestResult = null;
    await refreshAll(true);
    showToast(`${key} 已加密写入凭据库`);
  } catch (err) {
    showToast(`保存凭据失败：${err.message}`);
  }
}

export async function clearSecretKey(key) {
  try {
    await api("/api/secrets", { method: "POST", body: JSON.stringify({ key, value: "" }) });
    state.autodlTestResult = null;
    await refreshAll(true);
    showToast(`已从凭据库移除 ${key}`);
  } catch (err) {
    showToast(`清除凭据失败：${err.message}`);
  }
}

export async function testAutodlNow() {
  try {
    showToast("正在验证 AutoDL 开发者 Token 与余额...");
    const res = await api("/api/providers/autodl/test", { method: "POST" });
    state.autodlTestResult = res;
    renderCurrentView();
    showToast(res.ok ? `AutoDL 连通成功：余额 ¥${Number(res.balance_cny || 0).toFixed(2)}` : (res.error || "AutoDL 未连通"));
  } catch (err) {
    showToast(`测试失败：${err.message}`);
  }
}

export async function applyFallbackChoice(choice) {
  if (!choice) {
    await saveSettings({ fallback_provider: "", fallback_ssh_host: "" });
    return;
  }
  if (choice === "autodl") {
    await saveSettings({ fallback_provider: "autodl" });
    return;
  }
  if (choice.startsWith("ssh:")) {
    await saveSettings({ fallback_provider: "ssh_host", fallback_ssh_host: choice.slice(4) });
  }
}

export function downloadDiagnostics() {
  window.location.assign("/api/diagnostics/bundle");
  showToast("正在导出脱敏诊断包 (sibox-diagnostics.zip)...");
}

export async function probeSshHostsNow() {
  try {
    showToast("正在并发只读探测 ~/.ssh/config 显卡节点...");
    const res = await api("/api/providers/ssh-hosts?force=1");
    state.sshHostsProbed = res.hosts || [];
    state.sshAccelerators = res.accelerators || [];
    renderCurrentView();
    if (!document.getElementById("launch-drawer-backdrop").classList.contains("hidden")) {
      renderDrawerBody();
    }
    const onlineCnt = state.sshHostsProbed.filter((h) => h.online).length;
    showToast(`探测完成：${onlineCnt}/${state.sshHostsProbed.length} 台 SSH 节点在线`);
  } catch (err) {
    showToast(`探测失败：${err.message}`);
  }
}

export async function launchMenubarApp() {
  try {
    const res = await api("/api/menubar/launch", { method: "POST" });
    showToast(res.message || "已启动 SiboxBar");
  } catch (err) {
    showToast(err.message);
  }
}

export async function cancelDeploy() {
  try {
    await api("/api/runtime/cancel", { method: "POST" });
    showToast("已中止部署");
    await refreshAll(true);
  } catch (err) {
    showToast(err.message);
  }
}

export async function startTunnelOnly() {
  try {
    const res = await api("/api/tunnel/start", { method: "POST" });
    showToast(res.message || "隧道已启动");
    await refreshLight();
  } catch (err) {
    showToast(err.message);
  }
}

export async function stopTunnelOnly() {
  try {
    await api("/api/tunnel/stop", { method: "POST" });
    showToast("隧道已断开");
    await refreshLight();
  } catch (err) {
    showToast(err.message);
  }
}

export async function triggerSyncNow() {
  try {
    showToast("正在经 rsync 拉回云端产物...");
    const res = await api("/api/sync/now", { method: "POST" });
    if (!res.ok) throw new Error(res.error || "同步失败");
    await refreshAll(false);
    showToast(`同步完成 (${res.transport})：共 ${res.files} 个文件`);
  } catch (err) {
    showToast(err.message);
  }
}

export async function snoozeIdleGuard() {
  try {
    await api("/api/idle/snooze?minutes=20", { method: "POST" });
    await refreshLight();
    showToast("空闲自动停机已延后 20 分钟");
  } catch (err) {
    showToast(err.message);
  }
}

export async function reloadProfiles() {
  try {
    const res = await api("/api/profiles/reload", { method: "POST" });
    await refreshAll(false);
    showToast(`已热重载 ${res.count} 个场景配置`);
  } catch (err) {
    showToast(err.message);
  }
}

export async function cancelJob(id) {
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
    await refreshAll(false);
    showToast(`已中止 ${id}`);
  } catch (err) {
    showToast(err.message);
  }
}

export async function deleteJob(id) {
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" });
    await refreshAll(false);
  } catch (err) {
    showToast(err.message);
  }
}

export async function openArtifactsFolder() {
  try {
    await api("/api/artifacts/open-folder", { method: "POST" });
  } catch (err) {
    showToast(err.message);
  }
}

export async function relayLastFrame(relPath) {
  try {
    const res = await api("/api/artifacts/last-frame", { method: "POST", body: JSON.stringify({ video: relPath }) });
    await refreshAll(false);
    state.selectedArtifactId = res.output;
    renderCurrentView();
    showToast(`已提取尾帧 -> ${res.output}`);
  } catch (err) {
    showToast(err.message);
  }
}

export function addConcatClip(relPath) {
  if (!state.concatQueue.includes(relPath)) state.concatQueue.push(relPath);
  renderCurrentView();
  showToast(`已加入拼接队列 (当前 ${state.concatQueue.length} 段)`);
}

export async function runConcatQueue() {
  try {
    const res = await api("/api/artifacts/concat", { method: "POST", body: JSON.stringify({ clips: state.concatQueue }) });
    state.concatQueue = [];
    await refreshAll(false);
    state.selectedArtifactId = res.output;
    renderCurrentView();
    showToast(`拼接完成 -> ${res.output}`);
  } catch (err) {
    showToast(err.message);
  }
}

export async function relayUpscale(relPath) {
  try {
    showToast("正在调用远端 ComfyUI 跑 2× RealESRGAN 超分...");
    const res = await api("/api/artifacts/upscale", { method: "POST", body: JSON.stringify({ input: relPath }) });
    await refreshAll(false);
    state.selectedArtifactId = res.output;
    renderCurrentView();
    showToast(`2× 超分完成 -> ${res.output}`);
  } catch (err) {
    showToast(err.message);
  }
}

export async function saveSettings(patch) {
  try {
    state.settings = await api("/api/settings", { method: "POST", body: JSON.stringify(patch) });
    renderCurrentView();
    showToast("设置已保存");
  } catch (err) {
    showToast(err.message);
  }
}

export async function clearLogs() {
  await api("/api/logs/clear", { method: "POST" });
  state.logs = [];
  renderLogStreamOnly();
}

export async function toggleLanguageNow() {
  const next = state.uiLanguage === "en" ? "zh" : "en";
  state.uiLanguage = next;
  window.SiboxI18n?.setLang(next);
  updateChrome();
  renderCurrentView();
  if (!document.getElementById("launch-drawer-backdrop").classList.contains("hidden")) {
    renderDrawerBody();
  }
  try {
    state.settings = await api("/api/settings", { method: "POST", body: JSON.stringify({ ui_language: next }) });
    showToast(next === "en" ? "Switched UI language to English" : "界面已切换为简体中文");
  } catch {
    // ignore offline error
  }
}

export function onArtifactSearchInput(val) {
  state.artifactQuery = val;
  clearTimeout(artifactSearchTimer);
  artifactSearchTimer = setTimeout(refreshArtifactsOnly, 220);
}

export async function refreshArtifactsOnly() {
  try {
    const arts = await api(artifactsQueryUrl());
    state.artifacts = arts.artifacts || [];
    state.artifactSummary = arts.summary || state.artifactSummary;
    document.getElementById("nav-artifacts-count").textContent = String(state.artifacts.length);
    const wrap = document.getElementById("artifacts-content");
    if (wrap && state.view === "artifacts") {
      wrap.innerHTML = renderArtifactsContentHtml();
      mountActive3DViewer();
    } else {
      renderCurrentView();
    }
    lastRenderSig = computeViewSignature();
  } catch (err) {
    showToast(err.message);
  }
}

export async function saveArtifactMeta(relPath) {
  const rawTags = document.getElementById("meta-tags-input")?.value || "";
  const tags = rawTags.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
  const prompt = document.getElementById("meta-prompt-input")?.value || "";
  const seed = document.getElementById("meta-seed-input")?.value || "";
  const notes = document.getElementById("meta-notes-input")?.value || "";
  try {
    await api("/api/artifacts/meta", {
      method: "POST",
      body: JSON.stringify({ rel_path: relPath, tags, prompt, seed, notes }),
    });
    await refreshAll(false);
    showToast("实验元数据与标签已保存");
  } catch (err) {
    showToast(`保存失败：${err.message}`);
  }
}

export async function doDeleteArtifact(relPath) {
  closeModal();
  try {
    const encoded = relPath.split("/").map(encodeURIComponent).join("/");
    await api(`/api/artifacts/${encoded}`, { method: "DELETE" });
    if (state.selectedArtifactId === relPath) state.selectedArtifactId = null;
    await refreshAll(false);
    showToast("已删除产物");
  } catch (err) {
    showToast(`删除失败：${err.message}`);
  }
}

// ============================================================================
// Delegated Event Handlers + Window Globals (for static template callbacks)
// ============================================================================
function handleDelegatedAction(actionEl) {
  const act = actionEl.dataset.action;
  switch (act) {
    case "select-artifact-nav":
      state.selectedArtifactId = actionEl.dataset.id;
      navigate("artifacts");
      break;
    case "launch-profile":
      openLaunchDrawer(actionEl.dataset.profile, actionEl.dataset.mode || "interactive");
      break;
    case "launch-gpu":
      openLaunchDrawer(
        actionEl.dataset.profile || "comfyui",
        "interactive",
        actionEl.dataset.gpu || null,
        actionEl.dataset.provider || null
      );
      break;
    case "view-profile-yaml":
      openProfileYamlModal(actionEl.dataset.profile);
      break;
    case "filter-profile":
      state.profileFilter = actionEl.dataset.cat;
      renderCurrentView();
      break;
    case "filter-modality":
      state.artifactFilter = actionEl.dataset.modality;
      refreshArtifactsOnly();
      break;
    case "filter-tag":
      state.artifactTag = state.artifactTag === actionEl.dataset.tag ? "" : actionEl.dataset.tag;
      refreshArtifactsOnly();
      break;
    case "clear-artifact-tag":
      state.artifactTag = "";
      refreshArtifactsOnly();
      break;
    case "select-artifact":
      state.selectedArtifactId = actionEl.dataset.id;
      renderCurrentView();
      break;
    case "save-artifact-meta":
      saveArtifactMeta(actionEl.dataset.path);
      break;
    case "relay-last-frame":
      relayLastFrame(actionEl.dataset.path);
      break;
    case "relay-add-concat":
      addConcatClip(actionEl.dataset.path);
      break;
    case "relay-upscale":
      relayUpscale(actionEl.dataset.path);
      break;
    case "delete-artifact":
      confirmDeleteArtifact(actionEl.dataset.path);
      break;
    case "do-delete-artifact":
      doDeleteArtifact(actionEl.dataset.path);
      break;
    case "cancel-job":
      cancelJob(actionEl.dataset.id);
      break;
    case "delete-job":
      deleteJob(actionEl.dataset.id);
      break;
    case "switch-provider":
      switchProvider(actionEl.dataset.provider);
      break;
    case "clear-secret":
      clearSecretKey(actionEl.dataset.key);
      break;
    case "filter-logs":
      state.logFilter = actionEl.dataset.tag || "ALL";
      renderCurrentView();
      break;
    case "install-mcp":
      installMcpClientNow(actionEl.dataset.client, actionEl.dataset.wizard === "1");
      break;
    case "copy-mcp-snippet":
      copyText(state.mcpConfig?.snippet || "", "MCP JSON");
      break;
    case "copy":
      copyText(actionEl.dataset.value || "", actionEl.dataset.label || "");
      break;
    case "select-drawer-gpu":
      state.drawerGpuId = actionEl.dataset.gpu;
      renderDrawerBody();
      break;
    case "upload-for-profile":
      openUploadModal(actionEl.dataset.profile);
      break;
    case "colab-install":
      installColabCliNow(actionEl.dataset.prefix || "compute");
      break;
    case "colab-verify":
      verifyColabAuthNow(actionEl.dataset.prefix || "compute");
      break;
    case "colab-confirm-logout":
      confirmLogoutColabAuth(actionEl.dataset.prefix || "compute");
      break;
    case "colab-cancel-logout":
      cancelLogoutColabAuth();
      break;
    case "colab-logout":
      logoutColabAuthNow(actionEl.dataset.prefix || "compute");
      break;
    case "colab-start":
      startColabOAuthNow(actionEl.dataset.prefix || "compute");
      break;
    case "colab-complete":
      completeColabOAuthNow(actionEl.dataset.prefix || "compute");
      break;
    case "colab-cancel-flow":
      cancelColabOAuthFlow();
      break;
    case "select-conflict-strategy":
      state.drawerConflictStrategy = actionEl.dataset.strategy || "replace";
      renderDrawerBody();
      break;
    case "select-session":
      selectSession(actionEl.dataset.sessionId);
      break;
    case "stop-session":
      openStopModal(actionEl.dataset.sessionId || null);
      break;
  }
}

Object.assign(window, {
  state,
  navigate,
  renderCurrentView,
  refreshAll,
  refreshLight,
  copyText,
  openLaunchDrawer,
  switchDrawerProfile,
  selectDrawerTargetSession,
  switchDrawerProvider,
  closeLaunchDrawer,
  renderDrawerBody,
  submitLaunchDrawer,
  openUploadModal,
  openStopModal,
  confirmStopRuntime,
  openProfileYamlModal,
  renderProfileSpecModal,
  closeModal,
  openOnboardingWizard,
  renderOnboardingWizard,
  installColabCliNow,
  startColabOAuthNow,
  completeColabOAuthNow,
  cancelColabOAuthFlow,
  verifyColabAuthNow,
  confirmLogoutColabAuth,
  cancelLogoutColabAuth,
  logoutColabAuthNow,
  installMcpClientNow,
  toggleAutostartNow,
  completeOnboardingNow,
  switchProvider,
  saveSecretKey,
  clearSecretKey,
  testAutodlNow,
  applyFallbackChoice,
  downloadDiagnostics,
  probeSshHostsNow,
  launchMenubarApp,
  cancelDeploy,
  startTunnelOnly,
  stopTunnelOnly,
  triggerSyncNow,
  snoozeIdleGuard,
  reloadProfiles,
  cancelJob,
  deleteJob,
  openArtifactsFolder,
  relayLastFrame,
  addConcatClip,
  runConcatQueue,
  relayUpscale,
  saveSettings,
  clearLogs,
  onArtifactSearchInput,
  refreshArtifactsOnly,
  saveArtifactMeta,
  confirmDeleteArtifact,
  doDeleteArtifact,
});

// ============================================================================
// Wire Static Listeners & Boot
// ============================================================================
document.querySelectorAll("[data-nav]").forEach((btn) => {
  btn.addEventListener("click", () => navigate(btn.dataset.nav));
});

document.getElementById("btn-lang-toggle")?.addEventListener("click", toggleLanguageNow);
document.getElementById("btn-onboarding")?.addEventListener("click", () => openOnboardingWizard(1));
document.getElementById("btn-refresh-status").addEventListener("click", async () => {
  showToast("正在刷新算力与账户额度...");
  await refreshAll(true);
});

document.getElementById("btn-cu-pill").addEventListener("click", () => navigate("compute"));
document.getElementById("topbar-stop-btn").addEventListener("click", () => openStopModal(null));
document.getElementById("btn-check-toolchain").addEventListener("click", () => navigate("logs"));
document.getElementById("btn-sse-retry")?.addEventListener("click", () => {
  connectLogStream();
  refreshAll(false);
});

document.getElementById("drawer-close-btn").addEventListener("click", closeLaunchDrawer);
document.getElementById("drawer-cancel-btn").addEventListener("click", closeLaunchDrawer);
document.getElementById("drawer-submit-btn").addEventListener("click", submitLaunchDrawer);
document.getElementById("launch-drawer-backdrop").addEventListener("click", (e) => {
  if (e.target.id === "launch-drawer-backdrop") closeLaunchDrawer();
});
document.getElementById("m3-modal-backdrop").addEventListener("click", (e) => {
  if (e.target.id === "m3-modal-backdrop") closeModal();
});

const providerBtn = document.getElementById("provider-btn");
const providerMenu = document.getElementById("provider-menu");
providerBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  providerMenu.classList.toggle("hidden");
});
providerMenu.addEventListener("click", async (e) => {
  const item = e.target.closest("[data-provider-select]");
  if (!item) return;
  const pid = item.dataset.providerSelect;
  providerMenu.classList.add("hidden");
  await switchProvider(pid);
});

document.addEventListener("click", (e) => {
  if (!providerMenu.contains(e.target) && !providerBtn.contains(e.target)) {
    providerMenu.classList.add("hidden");
  }
  const actionEl = e.target.closest("[data-action]");
  if (actionEl) {
    handleDelegatedAction(actionEl);
  }
});

document.getElementById("omni-search").addEventListener("input", (e) => {
  state.searchQuery = e.target.value;
  if (state.searchQuery.trim() && state.view !== "profiles") {
    state.view = "profiles";
    state.profileFilter = "全部";
    updateChrome();
  }
  renderCurrentView();
});

document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    document.getElementById("omni-search").focus();
  }
  if (e.key === "Escape") {
    closeLaunchDrawer();
    closeModal();
  }
});

const _bootHash = (window.location.hash || "").replace(/^#/, "").trim();
if (["workbench", "profiles", "jobs", "artifacts", "compute", "logs"].includes(_bootHash)) {
  state.view = _bootHash;
}

window.addEventListener("hashchange", () => {
  const next = (window.location.hash || "").replace(/^#/, "").trim();
  if (["workbench", "profiles", "jobs", "artifacts", "compute", "logs"].includes(next) && next !== state.view) {
    navigate(next);
  }
});

connectLogStream();
refreshAll(false)
  .then(() => {
    const forceOb = new URLSearchParams(window.location.search).get("onboarding") === "1";
    if (forceOb || state.onboarding?.should_auto_open) {
      openOnboardingWizard(1);
    }
  })
  .catch((err) => showToast(`初始化失败：${err.message}`));
setInterval(refreshLight, 8000);
