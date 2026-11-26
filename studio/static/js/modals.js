/* Sibox Centered Dialogs & Launch Configuration Modal */
import {
  api,
  esc,
  getAccelerator,
  getProfile,
  isEn,
  locParam,
  locPortLabel,
  locProfile,
  showToast,
  state,
  t,
} from "./state.js";
import { renderColabAuthPanel } from "./views/compute.js";

let launchCloseTimer = null;
let modalCloseTimer = null;

function showModalBackdrop() {
  const backdrop = document.getElementById("m3-modal-backdrop");
  if (!backdrop) return;
  if (modalCloseTimer) {
    clearTimeout(modalCloseTimer);
    modalCloseTimer = null;
  }
  backdrop.classList.remove("hidden");
  requestAnimationFrame(() => backdrop.classList.add("open"));
}

export function openLaunchDrawer(profileId, mode = "interactive", overrideGpuId = null, overrideProvider = null) {
  const p = getProfile(profileId || "comfyui");
  if (!p) return;
  if (launchCloseTimer) {
    clearTimeout(launchCloseTimer);
    launchCloseTimer = null;
  }
  state.drawerProfileId = p.id;
  state.drawerProviderId = overrideProvider || state.providerId || "colab";
  state.drawerMode = mode === "batch" && p.supports_batch ? "batch" : "interactive";
  state.drawerConflictStrategy = "replace";
  const sessions = state.status?.sessions || [];
  state.drawerTargetSessionId = state.status?.active_session_id || (sessions[0]?.session_id || "");
  if (overrideGpuId) {
    state.drawerGpuId = overrideGpuId;
  } else if (state.drawerProviderId === "ssh_host") {
    state.drawerGpuId = state.sshAccelerators[0]?.id || "gpu-node-1";
  } else if (state.drawerProviderId === "autodl") {
    state.drawerGpuId = state.autodlAccelerators.find((a) => a.id === "RTX-4090")?.id || "RTX-4090";
  } else {
    state.drawerGpuId = p.recommended_gpu || "G4";
  }
  state.drawerParams = {};
  (p.params || []).forEach((f) => { state.drawerParams[f.key] = f.default; });

  renderDrawerBody();
  const backdrop = document.getElementById("launch-drawer-backdrop");
  backdrop.classList.remove("hidden");
  requestAnimationFrame(() => backdrop.classList.add("open"));
}

export function switchDrawerProfile(profileId) {
  const p = getProfile(profileId);
  if (!p) return;
  state.drawerProfileId = p.id;
  state.drawerMode = state.drawerMode === "batch" && p.supports_batch ? "batch" : "interactive";
  if (state.drawerProviderId === "colab" && !(p.alt_gpus || []).includes(state.drawerGpuId)) {
    state.drawerGpuId = p.recommended_gpu || "G4";
  }
  state.drawerParams = {};
  (p.params || []).forEach((f) => { state.drawerParams[f.key] = f.default; });
  renderDrawerBody();
}

export function selectDrawerTargetSession(sessionId) {
  state.drawerTargetSessionId = sessionId || "";
  renderDrawerBody();
}

export function switchDrawerProvider(pid) {
  state.drawerProviderId = pid;
  const p = getProfile(state.drawerProfileId);
  if (pid === "ssh_host") {
    state.drawerGpuId = state.sshAccelerators[0]?.id || "";
  } else if (pid === "autodl") {
    state.drawerGpuId = state.autodlAccelerators.find((a) => a.id === "RTX-4090")?.id || "RTX-4090";
  } else {
    state.drawerGpuId = p?.recommended_gpu || "G4";
  }
  renderDrawerBody();
}

export function closeLaunchDrawer() {
  const backdrop = document.getElementById("launch-drawer-backdrop");
  if (!backdrop) return;
  if (launchCloseTimer) clearTimeout(launchCloseTimer);
  backdrop.classList.remove("open");
  launchCloseTimer = setTimeout(() => {
    backdrop.classList.add("hidden");
    launchCloseTimer = null;
  }, 190);
}

export function renderDrawerBody() {
  const p = getProfile(state.drawerProfileId);
  if (!p) return;
  const lp = locProfile(p);
  const isSsh = state.drawerProviderId === "ssh_host";
  const isAutodl = state.drawerProviderId === "autodl";
  const g = getAccelerator(state.drawerGpuId, state.drawerProviderId);

  const sshCards = state.sshAccelerators || [];
  const autodlCards = state.autodlAccelerators || [];
  const colabCards = (p.alt_gpus || []).map((gid) => getAccelerator(gid, "colab")).filter(Boolean);
  const hfSaved = Boolean(state.secretsStatus?.keys?.hf_token?.configured);

  const activeSessions = state.status?.sessions || [];
  const focusedSession =
    activeSessions.find((s) => s.session_id === state.drawerTargetSessionId) ||
    activeSessions.find((s) => s.is_focused) ||
    activeSessions[0] ||
    (state.status?.cloud?.vm_active
      ? {
          session_id: state.status?.active_session_id || "",
          provider_id: state.status?.provider_id || state.providerId,
          profile_id: state.status?.active_profile_id || "comfyui",
          accelerator: state.status?.active_accelerator || state.status?.cloud?.hardware || "G4",
          session_name: state.status?.cloud?.session_name || "",
        }
      : null);
  const hasActiveRuntime = Boolean(focusedSession) && state.drawerMode === "interactive";
  const reuseAllowed = Boolean(
    focusedSession &&
      focusedSession.provider_id === state.drawerProviderId &&
      String(focusedSession.accelerator || "").toUpperCase() === String(state.drawerGpuId || "").toUpperCase()
  );
  if (state.drawerConflictStrategy === "reuse" && !reuseAllowed) {
    state.drawerConflictStrategy = "replace";
  }

  const eyebrow = document.getElementById("drawer-eyebrow");
  if (eyebrow) {
    eyebrow.textContent = isAutodl
      ? t("drawer.eyebrowAutodl", "AUTODL PRO")
      : (isSsh ? t("drawer.eyebrowSsh", "SSH GPU NODE") : t("drawer.eyebrowColab", "GOOGLE COLAB"));
  }
  document.getElementById("drawer-title").textContent = `${t("drawer.titleDefault", "新建运行")} · ${lp.name}`;
  const subEl = document.getElementById("drawer-subtitle");
  if (subEl) subEl.textContent = lp.summary || "";
  const targetChipEl = document.getElementById("drawer-target-chip");
  if (targetChipEl) {
    const chipLabel = [g?.id || state.drawerGpuId, g?.vram].filter(Boolean).join(" · ");
    targetChipEl.textContent = chipLabel;
    targetChipEl.classList.toggle("hidden", !chipLabel);
  }
  document.getElementById("drawer-est-rate").textContent = isSsh
    ? (isEn() ? "$0.00/hr (SSH)" : "0.00 CU/h (SSH)")
    : (isAutodl ? `¥${Number(g?.rate_cny_hr || 0).toFixed(2)}/h` : `${Number(g?.rate_cu_hr || 0).toFixed(2)} CU/h`);
  let submitTxt = isSsh
    ? t("drawer.submitSsh", "连接并启动")
    : (isAutodl ? t("drawer.submitAutodl", "开机并部署") : t("drawer.submit", "启动服务"));
  if (state.drawerMode === "batch") {
    submitTxt = t("drawer.submitBatch", "提交作业");
  } else if (hasActiveRuntime) {
    if (state.drawerConflictStrategy === "parallel") submitTxt = t("drawer.submitParallel", "并行新开");
    else if (state.drawerConflictStrategy === "reuse") submitTxt = t("drawer.submitReuse", "同机复用部署");
    else submitTxt = t("drawer.submitReplace", "停旧并切换");
  }
  document.getElementById("drawer-submit-label").textContent = submitTxt;

  const focusedProf = focusedSession ? getProfile(focusedSession.profile_id) : null;
  const focusedProfName = focusedProf ? locProfile(focusedProf).name : (focusedSession?.profile_id || "");

  const gpuCardsHtml = isSsh
    ? (sshCards.length
      ? sshCards.map((hw) => {
        const active = state.drawerGpuId === hw.id;
        return `
          <button type="button" class="accel-pick ${active ? "active" : ""}" data-action="select-drawer-gpu" data-gpu="${esc(hw.id)}">
            <div class="kv-row">
              <strong>${esc(hw.id)}</strong>
              <span class="chip ${hw.online === true ? "chip-success" : (hw.online === false ? "chip-danger" : "chip-muted")}" style="padding:1px 7px">${esc(hw.badge)}</span>
            </div>
            <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px" class="trunc">${esc(hw.vram)}</div>
            <div class="mono" style="font-size:12px;font-weight:600;color:var(--md-primary);margin-top:4px">0.00 CU/h</div>
          </button>
        `;
      }).join("")
      : `<div style="font-size:12px;color:var(--md-ink-muted)">${esc(t("drawer.noSshNodes", "~/.ssh/config 未发现可用节点"))}</div>`)
    : isAutodl
      ? autodlCards.map((hw) => {
        const active = state.drawerGpuId === hw.id;
        return `
          <button type="button" class="accel-pick ${active ? "active" : ""}" data-action="select-drawer-gpu" data-gpu="${esc(hw.id)}">
            <div class="kv-row">
              <strong>${esc(hw.name)}</strong>
              <span class="chip chip-blue" style="padding:1px 7px">${esc(hw.badge)}</span>
            </div>
            <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${esc(hw.vram)}</div>
            <div class="mono" style="font-size:12px;font-weight:600;color:var(--md-primary);margin-top:4px">¥${Number(hw.rate_cny_hr || 0).toFixed(2)} / h</div>
          </button>
        `;
      }).join("")
      : colabCards.map((hw) => {
        const active = state.drawerGpuId === hw.id;
        const isRec = p.recommended_gpu === hw.id;
        return `
          <button type="button" class="accel-pick ${active ? "active" : ""}" data-action="select-drawer-gpu" data-gpu="${esc(hw.id)}">
            <div class="kv-row">
              <strong>${esc(hw.id)}</strong>
              ${isRec ? `<span class="chip chip-blue" style="padding:1px 7px">${esc(t("prof.rec", "推荐"))}</span>` : `<span class="chip chip-muted" style="padding:1px 7px">${esc(hw.kind)}</span>`}
            </div>
            <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${esc(hw.vram)}</div>
            <div class="mono" style="font-size:12px;font-weight:600;color:var(--md-primary);margin-top:4px">${hw.rate_cu_hr.toFixed(2)} CU/h</div>
          </button>
        `;
      }).join("");

  const paramsHtml = (p.params || []).map((f) => {
    const val = state.drawerParams[f.key] ?? f.default;
    const pf = locParam(f);
    if (f.type === "select") {
      return `
        <div>
          <label class="form-label" style="font-weight:500">${esc(pf.label)}</label>
          <select class="form-control" data-param-key="${esc(f.key)}" onchange="state.drawerParams[this.dataset.paramKey]=this.value">
            ${(pf.options || []).map((o) => `<option value="${esc(o.value)}" ${String(val) === String(o.value) ? "selected" : ""}>${esc(o.label)}</option>`).join("")}
          </select>
        </div>
      `;
    }
    if (f.type === "boolean") {
      return `
        <label class="launch-option-row">
          <span>${esc(pf.label)}</span>
          <input type="checkbox" ${val ? "checked" : ""} data-param-key="${esc(f.key)}" onchange="state.drawerParams[this.dataset.paramKey]=this.checked" style="width:16px;height:16px;accent-color:var(--md-primary)" />
        </label>
      `;
    }
    return `
      <div>
        <label class="form-label" style="font-weight:500">${esc(pf.label)}</label>
        <input type="text" class="form-control mono" value="${esc(val)}" placeholder="${esc(f.placeholder)}"
          data-param-key="${esc(f.key)}" oninput="state.drawerParams[this.dataset.paramKey]=this.value" />
      </div>
    `;
  }).join("");

  const body = document.getElementById("drawer-body");
  body.innerHTML = `
    ${hasActiveRuntime ? `
      <div class="m3-card" style="background:var(--md-warning-bg);border:1px solid #F5E0A3;padding:12px 14px;display:flex;flex-direction:column;gap:10px">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:12.5px">
          <strong style="color:var(--md-warning-ink)">${esc(t("drawer.conflictTitle", "检测到已有运行中实例"))}</strong>
          ${activeSessions.length >= 2 ? `
            <select class="form-control" style="height:28px;padding:0 8px;font-size:12px;max-width:240px" onchange="selectDrawerTargetSession(this.value)">
              ${activeSessions.map((s) => {
                const sp = getProfile(s.profile_id);
                const spName = sp ? locProfile(sp).name : s.profile_id;
                return `<option value="${esc(s.session_id)}" ${s.session_id === focusedSession.session_id ? "selected" : ""}>${esc(spName)} · ${esc(s.accelerator || s.provider_id)}</option>`;
              }).join("")}
            </select>
          ` : `<span class="chip chip-outline mono" style="padding:1px 8px">${esc(focusedProfName)} · ${esc(focusedSession.accelerator || "")}</span>`}
        </div>
        <div class="strategy-list">
          <button type="button" class="strategy-opt ${state.drawerConflictStrategy === "replace" ? "active" : ""}"
            data-action="select-conflict-strategy" data-strategy="replace">
            <div style="font-size:12.5px;font-weight:600;color:var(--md-ink)">${esc(t("drawer.strategyReplace", "安全切换（同步停旧后启动）"))}</div>
            <div style="font-size:11.5px;color:var(--md-ink-muted)">${esc(t("drawer.strategyReplaceDesc", "先拉回旧实例产物并关停，再启动新场景，避免重复计费。"))}</div>
          </button>
          <button type="button" class="strategy-opt ${state.drawerConflictStrategy === "parallel" ? "active" : ""}"
            data-action="select-conflict-strategy" data-strategy="parallel">
            <div style="font-size:12.5px;font-weight:600;color:var(--md-ink)">${esc(t("drawer.strategyParallel", "并行新开（独立容器与隧道）"))}</div>
            <div style="font-size:11.5px;color:var(--md-ink-muted)">${esc(t("drawer.strategyParallelDesc", "保留当前实例继续运行，新开独立实例并将冲突端口自动顺延。"))}</div>
          </button>
          <button type="button" class="strategy-opt ${state.drawerConflictStrategy === "reuse" ? "active" : ""}" ${reuseAllowed ? "" : "disabled"}
            data-action="select-conflict-strategy" data-strategy="reuse">
            <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 8px">
              <span style="font-size:12.5px;font-weight:600;color:var(--md-ink)">${esc(t("drawer.strategyReuse", "同机复用（在当前实例叠加部署）"))}</span>
              ${reuseAllowed ? "" : `<span class="chip chip-muted" style="padding:1px 6px;font-size:11px;flex-shrink:0">${esc(t("drawer.strategyReuseMismatch", "需同后端与同卡"))}</span>`}
            </div>
            <div style="font-size:11.5px;color:var(--md-ink-muted)">${esc(t("drawer.strategyReuseDesc", "免重开 VM，在同一台在线机器启动并追加新服务端口。"))}</div>
          </button>
        </div>
      </div>
    ` : ""}

    ${(isAutodl && !state.autodlConfigured) ? `
      <div class="m3-card" style="background:var(--md-warning-bg);border-color:#F5E0A3;padding:10px 14px;display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:12.5px">
        <span style="color:var(--md-warning-ink)">${esc(t("drawer.missingAutodl", "尚未配置 AutoDL Token"))}</span>
        <button type="button" class="link-btn" onclick="closeLaunchDrawer(); navigate('compute')">${esc(t("drawer.goConfig", "前往配置 →"))}</button>
      </div>
    ` : ""}

    <div class="launch-grid">
      <!-- Left Column: Compute Provider, Accelerator Cards & Forwarded Ports -->
      <div class="launch-col">
        <div class="launch-section-card">
          <div class="launch-section-title">
            <span>${esc(t("drawer.providerLabel", "算力后端"))}</span>
          </div>
          <div class="seg-switch-3">
            <button type="button" class="seg-btn ${!isSsh && !isAutodl ? "active" : ""}" onclick="switchDrawerProvider('colab')">
              Google Colab
            </button>
            <button type="button" class="seg-btn ${isAutodl ? "active" : ""}" onclick="switchDrawerProvider('autodl')">
              AutoDL (CNY)
            </button>
            <button type="button" class="seg-btn ${isSsh ? "active" : ""}" onclick="switchDrawerProvider('ssh_host')">
              ${isEn() ? `SSH (${sshCards.length})` : `SSH 节点 (${sshCards.length})`}
            </button>
          </div>
        </div>

        <div class="launch-section-card">
          <div class="launch-section-title">
            <span>${isSsh ? esc(t("drawer.gpuLabelSsh", "SSH 显卡节点")) : (isAutodl ? esc(t("drawer.gpuLabelAutodl", "AutoDL GPU 规格")) : esc(t("drawer.gpuLabelColab", "Colab GPU / TPU")))}</span>
            ${isSsh ? `<button type="button" class="link-btn" onclick="probeSshHostsNow()">${esc(t("compute.probeHosts", "探测节点"))}</button>` : (isAutodl ? "" : `<span style="font-size:11.5px;font-weight:400;color:var(--md-ink-muted)">${esc(t("prof.compat", "支持"))} ${(p.alt_gpus || []).join(" / ")}</span>`)}
          </div>
          <div class="launch-accel-grid">
            ${gpuCardsHtml}
          </div>
        </div>

        <div class="launch-section-card" style="padding:12px 16px;gap:8px">
          <div class="launch-section-title">
            <span>${esc(t("drawer.portsTitle", "本地转发端口"))}</span>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px">
            ${(p.ports || []).map((pt) => `<span class="chip chip-muted mono">:${pt.local} ${esc(locPortLabel(pt.label))}</span>`).join("")}
          </div>
        </div>
      </div>

      <!-- Right Column: Workload, Params, Inputs & Launch Options -->
      <div class="launch-col">
        <div class="launch-section-card">
          <div>
            <label class="form-label">${esc(t("drawer.profileLabel", "工作负载"))}</label>
            <select class="form-control" onchange="switchDrawerProfile(this.value)">
              ${state.profiles.map((x) => {
                const lx = locProfile(x);
                return `<option value="${esc(x.id)}" ${x.id === p.id ? "selected" : ""}>${esc(lx.name)} — ${esc(lx.category_badge)}</option>`;
              }).join("")}
            </select>
          </div>
          <div>
            <label class="form-label">${esc(t("drawer.modeLabel", "运行模式"))}</label>
            <div class="seg-switch">
              <button type="button" class="seg-btn ${state.drawerMode === "interactive" ? "active" : ""}" onclick="state.drawerMode='interactive'; renderDrawerBody()">
                ${esc(t("drawer.modeInteractive", "交互界面"))}
              </button>
              <button type="button" class="seg-btn ${state.drawerMode === "batch" ? "active" : ""}" ${p.supports_batch ? "" : "disabled"}
                onclick="state.drawerMode='batch'; renderDrawerBody()">
                ${esc(t("drawer.modeBatch", "批处理（跑完自动停止）"))}
              </button>
            </div>
          </div>
        </div>

        <div class="launch-section-card">
          <div class="launch-section-title" style="color:var(--md-primary)">
            <span>${esc(t("drawer.paramsTitle", "场景参数"))}</span>
          </div>
          ${paramsHtml}
          <div>
            <div class="kv-row" style="margin-bottom:4px">
              <label class="form-label" style="font-weight:500;margin:0">${esc(t("drawer.hfLabel", "HF_TOKEN（可选）"))}</label>
              ${hfSaved ? `<span class="chip chip-success" style="padding:1px 7px">${esc(t("drawer.hfSaved", "Keychain 已存"))}</span>` : ""}
            </div>
            <input type="password" class="form-control mono" value="${esc(state.drawerHfToken)}" placeholder="${hfSaved ? esc(t("drawer.hfPlaceholderSaved", "留空自动使用 Keychain")) : esc(t("drawer.hfPlaceholderEmpty", "hf_...（留空跳过）"))}"
              oninput="state.drawerHfToken=this.value" />
          </div>
        </div>

        <div class="launch-section-card">
          <div class="launch-section-title">
            <span>${esc(t("drawer.inputsLabel", "输入素材（开机时自动推送）"))}</span>
            <button type="button" class="link-btn" data-action="upload-for-profile" data-profile="${esc(p.id)}">${esc(t("drawer.pickFiles", "上传 / 拖拽文件"))}</button>
          </div>
          <input type="text" class="form-control mono" value="${esc(state.drawerInputLocalPath)}" placeholder="${esc(t("drawer.inputPathPlaceholder", "可选本地目录路径，如 ~/datasets/audio"))}"
            oninput="state.drawerInputLocalPath=this.value" />
          <div style="border-top:1px solid var(--md-outline);padding-top:10px" class="launch-options-list">
            ${(!isSsh && !isAutodl && state.drawerMode === "interactive") ? `
              <label class="launch-option-row">
                <span>${esc(t("drawer.optAutoGrab", "503 自动重试重抢"))}</span>
                <input type="checkbox" ${state.drawerAutoGrab ? "checked" : ""} onchange="state.drawerAutoGrab=this.checked" style="width:16px;height:16px;accent-color:var(--md-primary)" />
              </label>
              <label class="launch-option-row">
                <span>${esc(t("drawer.optDrive", "挂载 Google Drive (/content/drive)"))}</span>
                <input type="checkbox" ${state.drawerMountDrive ? "checked" : ""} onchange="state.drawerMountDrive=this.checked" style="width:16px;height:16px;accent-color:var(--md-primary)" />
              </label>
            ` : ""}
            ${state.drawerMode === "batch" ? `
              <label class="launch-option-row">
                <span>${esc(t("drawer.optBatchStop", "完成后拉回产物并自动停止"))}</span>
                <input type="checkbox" ${state.drawerBatchAutoStop ? "checked" : ""} onchange="state.drawerBatchAutoStop=this.checked" style="width:16px;height:16px;accent-color:var(--md-primary)" />
              </label>
            ` : ""}
            <label class="launch-option-row">
              <span>${esc(t("drawer.optSmoke", "轻量冒烟（跳过大权重）"))}</span>
              <input type="checkbox" ${state.drawerSmoke ? "checked" : ""} onchange="state.drawerSmoke=this.checked" style="width:16px;height:16px;accent-color:var(--md-primary)" />
            </label>
          </div>
        </div>
      </div>
    </div>
  `;
}

export function openUploadModal(targetProfileId = null) {
  const pid = targetProfileId || state.status?.active_profile_id || "comfyui";
  const modal = document.getElementById("m3-modal-card");
  modal.innerHTML = `
    <div class="modal-header">
      <h3 style="margin:0;font-size:18px;font-weight:600">${esc(t("upload.title", "上传输入素材"))}</h3>
      <button type="button" class="icon-close" onclick="closeModal()">✕</button>
    </div>
    <div>
      <label class="form-label">${esc(t("upload.profileLabel", "目标场景"))}</label>
      <select id="upload-profile-select" class="form-control">
        ${state.profiles.map((p) => `<option value="${esc(p.id)}" ${p.id === pid ? "selected" : ""}>${esc(locProfile(p).name)} (${esc(p.id)})</option>`).join("")}
      </select>
    </div>
    <div id="upload-dropzone" class="upload-dropzone">
      <div style="font-weight:600;color:var(--md-ink)">${esc(t("upload.dropTitle", "点击或拖拽文件到此处"))}</div>
      <div class="page-sub">${esc(t("upload.dropSub", "实例在线时立即推送；待机时暂存本地并于开机时自动同步。"))}</div>
      <input id="upload-file-input" type="file" multiple class="hidden" />
    </div>
    <div id="upload-status-line" style="font-size:12px;color:var(--md-ink-muted)">${esc(t("upload.hint", "支持图片、音频、视频、JSONL 数据集等任意文件。"))}</div>
    <div class="modal-footer">
      <button type="button" class="pill-btn pill-primary" onclick="closeModal()">${esc(t("upload.done", "完成"))}</button>
    </div>
  `;
  showModalBackdrop();

  const dz = document.getElementById("upload-dropzone");
  const inp = document.getElementById("upload-file-input");
  dz.addEventListener("click", () => inp.click());
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    if (e.dataTransfer?.files?.length) handleUploadFiles(e.dataTransfer.files);
  });
  inp.addEventListener("change", () => {
    if (inp.files?.length) handleUploadFiles(inp.files);
  });
}

export async function handleUploadFiles(fileList) {
  const pid = document.getElementById("upload-profile-select")?.value || "comfyui";
  const statusEl = document.getElementById("upload-status-line");
  const fd = new FormData();
  fd.append("profile_id", pid);
  for (const f of fileList) fd.append("files", f);
  if (statusEl) statusEl.textContent = "正在上传至本地暂存区并检测 rsync...";
  try {
    const res = await api("/api/sync/upload", { method: "POST", body: fd });
    const msg = res.pushed?.ok
      ? `已暂存并实时 rsync 推送 ${res.saved.length} 个文件至 ${res.pushed.remote_dir}`
      : `已暂存 ${res.saved.length} 个文件至 data/staging/${pid}（当前暂存总计 ${res.staged_count} 个）`;
    if (statusEl) statusEl.innerHTML = `<span style="color:var(--md-success-ink);font-weight:600">✓ ${esc(msg)}</span>`;
    showToast(msg);
    if (window.refreshLight) await window.refreshLight();
  } catch (err) {
    if (statusEl) statusEl.innerHTML = `<span style="color:var(--md-danger-ink)">上传失败：${esc(err.message)}</span>`;
  }
}

export function openStopModal(sessionId = null) {
  const cleanId = typeof sessionId === "string" && sessionId.trim() ? sessionId : null;
  state.stopModalSessionId = cleanId;
  const sessions = state.status?.sessions || [];
  const target =
    (cleanId && sessions.find((s) => s.session_id === cleanId)) ||
    sessions.find((s) => s.is_focused) ||
    sessions[0] ||
    null;
  const pid = target?.provider_id || state.status?.provider_id || state.providerId;
  const isSsh = pid === "ssh_host";
  const isAutodl = pid === "autodl";
  const targetProf = target ? getProfile(target.profile_id) : null;
  const targetDesc = target
    ? `${targetProf ? locProfile(targetProf).name : target.profile_id} · ${target.session_name} (${target.accelerator})`
    : "";
  const modal = document.getElementById("m3-modal-card");
  modal.innerHTML = `
    <div style="display:flex;align-items:center;gap:12px">
      <div style="width:40px;height:40px;border-radius:9999px;background:var(--md-danger-bg);color:var(--md-danger-ink);display:flex;align-items:center;justify-content:center;flex-shrink:0">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>
      </div>
      <div>
        <h3 style="margin:0;font-size:17px;font-weight:600">${isSsh ? esc(t("stop.titleSsh", "同步产物并释放服务？")) : (isAutodl ? esc(t("stop.titleAutodl", "同步产物并关机 AutoDL？")) : esc(t("stop.titleColab", "同步产物并停机？")))}</h3>
        ${targetDesc ? `<div class="mono" style="font-size:12px;color:var(--md-ink-secondary);margin-top:2px">${esc(targetDesc)}</div>` : ""}
        <p class="page-sub">${isSsh ? esc(t("stop.subSsh", "仅清理 Sibox 启动的进程，不影响宿主机其他任务。")) : (isAutodl ? esc(t("stop.subAutodl", "执行安全关机：停止计费并保留 /root/autodl-tmp 缓存。")) : esc(t("stop.subColab", "停机后立即停止 CU 计费，临时盘文件将被回收。")))}</p>
      </div>
    </div>
    <label class="m3-card-subtle" style="display:flex;align-items:flex-start;gap:10px;font-size:12px;cursor:pointer">
      <input id="chk-sync-before-stop" type="checkbox" checked style="margin-top:2px;width:16px;height:16px;accent-color:var(--md-primary)" />
      <div>
        <strong>${esc(t("stop.chkSync", "停机前自动拉回远端产物"))}</strong>
        <div style="color:var(--md-ink-muted);margin-top:2px">${esc(t("stop.chkSyncSub", "通过复用隧道同步最新产物到本地目录。"))}</div>
      </div>
    </label>
    ${sessions.length > 1 ? `
      <label class="m3-card-subtle" style="display:flex;align-items:flex-start;gap:10px;font-size:12px;cursor:pointer">
        <input id="chk-stop-all-sessions" type="checkbox" style="margin-top:2px;width:16px;height:16px;accent-color:var(--md-danger-ink)" />
        <div>
          <strong>${esc(t("stop.stopAll", "同时停止全部运行中实例"))} (${sessions.length})</strong>
          <div style="color:var(--md-ink-muted);margin-top:2px">${esc(t("stop.stopAllSub", "同步产物并关闭所有在线云端或 SSH 会话。"))}</div>
        </div>
      </label>
    ` : ""}
    ${isAutodl ? `
      <label class="m3-card-subtle" style="display:flex;align-items:flex-start;gap:10px;font-size:12px;cursor:pointer;border-color:#F6AEA9;background:var(--md-danger-bg)">
        <input id="chk-release-autodl" type="checkbox" style="margin-top:2px;width:16px;height:16px;accent-color:var(--md-danger-ink)" />
        <div>
          <strong style="color:var(--md-danger-ink)">${esc(t("stop.chkRelease", "永久销毁实例 (pro/release)"))}</strong>
          <div style="color:var(--md-danger-ink);margin-top:2px">${esc(t("stop.chkReleaseSub", "勾选将清除实例及全部临时盘数据，日常勿选。"))}</div>
        </div>
      </label>
    ` : ""}
    <div class="modal-footer">
      <button type="button" class="pill-btn pill-outline" onclick="closeModal()">${esc(t("drawer.cancel", "取消"))}</button>
      <button type="button" class="pill-btn pill-danger" onclick="confirmStopRuntime()">${isSsh ? esc(t("stop.confirmRelease", "确认释放")) : (isAutodl ? esc(t("stop.confirmPowerOff", "确认关机")) : esc(t("stop.confirmStop", "确认停机")))}</button>
    </div>
  `;
  showModalBackdrop();
}

export async function openProfileYamlModal(profileId) {
  try {
    const [yamlData, consData] = await Promise.all([
      api(`/api/profiles/${encodeURIComponent(profileId)}/yaml`),
      api(`/api/profiles/${encodeURIComponent(profileId)}/constraints`).catch(() => ({ constraints: "", count: 0, version: "2026.11" })),
    ]);
    state.yamlModalTab = "yaml";
    state.yamlModalData = { profileId, yaml: yamlData.yaml, constraints: consData.constraints || "", count: consData.count || 0, version: consData.version || "2026.11" };
    renderProfileSpecModal();
    showModalBackdrop();
  } catch (err) {
    showToast(`读取配置失败：${err.message}`);
  }
}

export function renderProfileSpecModal() {
  const d = state.yamlModalData;
  if (!d) return;
  const isYaml = state.yamlModalTab !== "constraints";
  const modal = document.getElementById("m3-modal-card");
  modal.classList.add("modal-card-wide");
  modal.innerHTML = `
    <div class="modal-header">
      <h3 style="margin:0;font-size:17px;font-weight:600">profiles/${esc(d.profileId)}/${isYaml ? "profile.yaml" : "constraints.txt"}</h3>
      <button type="button" class="icon-close" onclick="closeModal()">✕</button>
    </div>
    <div class="filter-row">
      <button type="button" class="filter-chip ${isYaml ? "active" : ""}" style="height:28px;padding:0 12px"
        onclick="state.yamlModalTab='yaml'; renderProfileSpecModal()">profile.yaml</button>
      <button type="button" class="filter-chip ${!isYaml ? "active" : ""}" style="height:28px;padding:0 12px"
        onclick="state.yamlModalTab='constraints'; renderProfileSpecModal()">constraints.txt (${d.count})</button>
    </div>
    <pre class="m3-card-subtle mono" style="margin:0;max-height:50vh;overflow:auto;font-size:12px;white-space:pre-wrap">${esc(isYaml ? d.yaml : (d.constraints || "# Empty"))}</pre>
    <div class="modal-footer between">
      <span style="font-size:12px;color:var(--md-ink-muted)">${isEn() ? 'Pinned on launch via <span class="mono">SIBOX_PINNED_DEPS=1</span>.' : '启动时通过 <span class="mono">SIBOX_PINNED_DEPS=1</span> 自动锁定依赖。'}</span>
      <button type="button" class="pill-btn pill-primary" onclick="closeModal()">${isEn() ? "Close" : "关闭"}</button>
    </div>
  `;
}

export function closeModal() {
  const backdrop = document.getElementById("m3-modal-backdrop");
  const modal = document.getElementById("m3-modal-card");
  if (!backdrop) return;
  if (modalCloseTimer) clearTimeout(modalCloseTimer);
  backdrop.classList.remove("open");
  modalCloseTimer = setTimeout(() => {
    backdrop.classList.add("hidden");
    if (modal) modal.classList.remove("modal-card-wide");
    modalCloseTimer = null;
  }, 170);
}

export async function openOnboardingWizard(step = 1) {
  state.onboardingStep = step;
  try {
    state.onboarding = await api("/api/onboarding/status");
  } catch {
    // fallback cleanly with cached status
  }
  renderOnboardingWizard();
  showModalBackdrop();
}

export function renderOnboardingWizard() {
  const modal = document.getElementById("m3-modal-card");
  modal.classList.add("modal-card-wide");
  const step = state.onboardingStep || 1;
  const ob = state.onboarding || {};
  const tc = ob.env?.toolchain || state.status?.toolchain || {};
  const pubkey = ob.env?.ssh_pubkey || null;
  const prov = ob.providers || {};
  const clients = ob.mcp_clients || state.mcpConfig?.clients || [];
  const auto = ob.autostart || { enabled: false, plist_path: "" };
  const secKeys = state.secretsStatus?.keys || {};

  const stepsMeta = [
    { n: 1, title: t("wiz.step1", "1. 环境检查"), done: Boolean(tc.rsync?.ok && pubkey) },
    { n: 2, title: t("wiz.step2", "2. 算力接入"), done: Boolean(prov.colab_ok || state.autodlConfigured || (prov.ssh_hosts || []).length) },
    { n: 3, title: t("wiz.step3", "3. MCP 与自启"), done: Boolean(clients.some((c) => c.registered)) },
  ];

  let stepBody = "";
  if (step === 1) {
    const ca = state.colabAuth || prov.colab_auth || {};
    const colabReady = Boolean(ca.authenticated ?? tc.colab?.ok);
    const colabInst = Boolean(ca.installed ?? tc.colab?.installed);
    const colabVer = ca.colab_version || tc.colab?.version || "";
    const items = [
      {
        ok: colabReady,
        title: "Google Colab CLI",
        detail: colabReady
          ? `${colabVer || "CLI"} · ${t("colab.authorized", "已授权 ✓")}`
          : (colabInst ? `${colabVer || "CLI"} · ${t("colab.signIn", "待登录")}` : (isEn() ? "Not installed (optional)" : "未安装（可选）")),
      },
      {
        ok: Boolean(tc.rsync?.ok),
        title: "rsync",
        detail: tc.rsync?.ok ? (isEn() ? "Incremental sync ready" : "增量同步就绪") : (isEn() ? "Falls back to tar sync" : "降级 tar 同步"),
      },
      {
        ok: Boolean(tc.ffmpeg?.ok),
        title: "ffmpeg / ffprobe",
        detail: tc.ffmpeg?.ok ? (isEn() ? "Video relay ready" : "视频后处理就绪") : (isEn() ? "Optional" : "未安装（可选）"),
      },
      {
        ok: Boolean(tc.keychain?.ok ?? true),
        title: "macOS Keychain",
        detail: (tc.keychain?.ok ?? true) ? (isEn() ? "Encrypted storage ready" : "系统钥匙串就绪") : (isEn() ? "Local file vault" : "本地安全存储"),
      },
    ];
    stepBody = `
      <div class="grid-2">
        ${items.map((x) => `
          <div class="m3-card-subtle" style="padding:12px 14px">
            <div style="display:flex;align-items:center;gap:8px;font-size:13px;font-weight:500">
              <span class="dot ${x.ok ? "dot-green" : "dot-amber"}"></span>
              <span>${esc(x.title)}</span>
            </div>
            <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${esc(x.detail)}</div>
          </div>
        `).join("")}
      </div>

      <div class="m3-card" style="display:flex;flex-direction:column;gap:8px">
        <div class="kv-row">
          <strong style="font-size:13px">${isEn() ? "Local SSH Public Key" : "本机 SSH 公钥"}</strong>
          <span class="chip ${pubkey ? "chip-success" : "chip-warning"}">${pubkey ? esc(pubkey.name) : (isEn() ? "Missing" : "未检测到")}</span>
        </div>
        ${pubkey ? `
          <div class="mono" style="font-size:12px;background:var(--md-surface-subtle);padding:8px 10px;border-radius:8px;border:1px solid var(--md-outline);word-break:break-all">${esc(pubkey.pubkey)}</div>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
            <span style="font-size:12px;color:var(--md-ink-muted)">${esc(t("compute.sshKeyHint", "将 ~/.ssh/id_ed25519.pub 添加至 AutoDL 控制台即可免密同步。"))}</span>
            <button type="button" class="pill-btn pill-xs pill-tonal" data-action="copy" data-value="${esc(pubkey.pubkey)}" data-label="SSH Pubkey">${esc(t("wb.copy", "复制"))}</button>
          </div>
        ` : `
          <div style="font-size:12px;color:var(--md-ink-muted)">${isEn() ? 'No key in <span class="mono">~/.ssh/</span>. Generate one:' : '未在 <span class="mono">~/.ssh/</span> 找到公钥，可运行：'}</div>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;background:var(--md-surface-subtle);padding:8px 10px;border-radius:8px;border:1px solid var(--md-outline)">
            <code class="mono" style="font-size:12px">ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519</code>
            <button type="button" class="pill-btn pill-xs pill-white" data-action="copy" data-value="ssh-keygen -t ed25519 -N &quot;&quot; -f ~/.ssh/id_ed25519" data-label="ssh-keygen">${esc(t("wb.copy", "复制"))}</button>
          </div>
        `}
      </div>
    `;
  } else if (step === 2) {
    const ca = state.colabAuth || prov.colab_auth || {};
    const colabReady = Boolean(ca.authenticated ?? prov.colab_ok);
    const colabInst = Boolean(ca.installed ?? prov.colab_installed);
    const colabBadge = colabReady ? t("colab.authorized", "已授权 ✓") : (colabInst ? t("colab.signIn", "待登录") : t("colab.notInstalled", "未装 CLI"));
    stepBody = `
      <div class="grid-3">
        <div class="m3-card-subtle" style="display:flex;flex-direction:column;gap:8px">
          <div class="kv-row"><strong>Google Colab</strong><span class="chip ${colabReady ? "chip-success" : "chip-warning"}">${esc(colabBadge)}</span></div>
          <div style="font-size:12px;color:var(--md-ink-muted)">${isEn() ? "OAuth2 sign-in for G4, H100 & TPU." : "OAuth2 登录，支持 G4 / H100 / TPU。"}</div>
        </div>
        <div class="m3-card-subtle" style="display:flex;flex-direction:column;gap:8px">
          <div class="kv-row"><strong>AutoDL</strong><span class="chip ${secKeys.autodl_token?.configured ? "chip-success" : "chip-warning"}">${secKeys.autodl_token?.configured ? (isEn() ? "Saved" : "已配置") : esc(t("compute.needsToken", "待填 Token"))}</span></div>
          <div style="font-size:12px;color:var(--md-ink-muted)">${isEn() ? "Pay-as-you-go CNY GPUs with persistent cache." : "按量计费，自动挂载持久化缓存盘。"}</div>
        </div>
        <div class="m3-card-subtle" style="display:flex;flex-direction:column;gap:8px">
          <div class="kv-row"><strong>${isEn() ? "SSH Nodes" : "SSH 节点"}</strong><span class="chip ${(prov.ssh_hosts || []).length ? "chip-success" : "chip-muted"}">${(prov.ssh_hosts || []).length}</span></div>
          <div style="font-size:12px;color:var(--md-ink-muted)">${isEn() ? "Reads ~/.ssh/config with isolated venvs." : "读取 ~/.ssh/config，独立 venv 隔离。"}</div>
        </div>
      </div>

      ${renderColabAuthPanel("wiz", { compact: true })}

      <div class="m3-card" style="display:flex;flex-direction:column;gap:10px">
        <div class="kv-row">
          <strong style="font-size:13px">${esc(t("compute.autodlToken", "AutoDL Token"))} (${isEn() ? "Optional" : "可选"})</strong>
          <button type="button" class="link-btn" onclick="testAutodlNow()">${esc(t("compute.testConn", "连通性自检"))}</button>
        </div>
        <div style="display:flex;gap:8px">
          <input id="wiz-autodl-token" type="password" class="form-control mono" placeholder="${secKeys.autodl_token?.configured ? esc(secKeys.autodl_token.masked) : esc(t("compute.autodlPlaceholder", "粘贴 AutoDL 开发者 Token"))}" />
          <button type="button" class="pill-btn pill-sm pill-primary" style="flex-shrink:0" onclick="saveSecretKey('autodl_token', 'wiz-autodl-token')">${esc(t("compute.saveBtn", "保存"))}</button>
        </div>
        <div style="display:flex;align-items:center;justify-content:space-between;font-size:12px">
          <span style="color:var(--md-ink-muted)">${isEn() ? "SSH Hosts:" : "SSH 节点："}${esc((prov.ssh_hosts || []).join(", ") || (isEn() ? "none" : "暂无"))}</span>
          <button type="button" class="link-btn" onclick="probeSshHostsNow()">${esc(t("compute.probeHosts", "探测节点"))}</button>
        </div>
      </div>
    `;
  } else {
    stepBody = `
      <div class="m3-card" style="display:flex;flex-direction:column;gap:10px">
        <strong style="font-size:13px">${esc(t("logs.mcpTitle", "MCP 客户端接入"))}</strong>
        <div style="display:flex;flex-direction:column;gap:8px">
          ${clients.map((cl) => `
            <div class="m3-card-subtle" style="padding:10px 12px;display:flex;align-items:center;justify-content:space-between;gap:8px">
              <div style="min-width:0">
                <div style="display:flex;align-items:center;gap:6px;font-size:12px;font-weight:600">
                  <span>${esc(cl.name)}</span>
                  <span class="chip ${cl.registered ? "chip-success" : "chip-muted"}" style="padding:1px 7px">${cl.registered ? esc(t("logs.registered", "已注册 ✓")) : esc(t("logs.unregistered", "未注册"))}</span>
                </div>
                <div class="mono trunc" style="font-size:12px;color:var(--md-ink-muted);margin-top:2px">${esc(cl.path)}</div>
              </div>
              <button type="button" class="pill-btn pill-xs ${cl.registered ? "pill-white" : "pill-primary"}" style="flex-shrink:0"
                data-action="install-mcp" data-client="${esc(cl.id)}" data-wizard="1">${cl.registered ? esc(t("logs.update", "更新")) : esc(t("logs.register", "一键接入"))}</button>
            </div>
          `).join("")}
        </div>
      </div>

      <div class="m3-card-subtle" style="padding:12px;display:flex;align-items:center;justify-content:space-between;gap:12px">
        <div>
          <div style="font-size:13px;font-weight:600">${esc(t("logs.autostartTitle", "登录自启"))}</div>
          <div style="font-size:12px;color:var(--md-ink-muted)">${isEn() ? "Start Sibox Studio & menubar companion at login." : "登录 macOS 后自动启动 Sibox 与菜单栏助手。"}</div>
        </div>
        <button type="button" class="pill-btn pill-sm ${auto.enabled ? "pill-tonal" : "pill-white"}" onclick="toggleAutostartNow(${!auto.enabled}, true)">
          ${auto.enabled ? esc(t("logs.enabled", "已开启 ✓")) : esc(t("logs.clickEnable", "开启"))}
        </button>
      </div>
    `;
  }

  modal.innerHTML = `
    <div class="modal-header">
      <div>
        <div style="font-size:11px;font-weight:600;color:var(--md-primary);letter-spacing:0.04em">${esc(t("wiz.eyebrow", "SIBOX SETUP"))} · v${esc(ob.version || "1.0.0")}</div>
        <h3 style="margin:2px 0 0 0;font-size:18px;font-weight:600">${esc(t("wiz.heading", "快速配置指南"))}</h3>
      </div>
      <button type="button" class="icon-close" onclick="closeModal()">✕</button>
    </div>

    <div class="wizard-steps">
      ${stepsMeta.map((s) => `
        <button type="button" class="wizard-step-tab ${step === s.n ? "active" : (s.done ? "done" : "")}"
          onclick="state.onboardingStep=${s.n}; renderOnboardingWizard()">
          <div style="font-size:12px;font-weight:600">${esc(s.title)}</div>
          <div style="font-size:11px;opacity:0.85;margin-top:2px">${s.done ? esc(t("wiz.ready", "已就绪 ✓")) : esc(t("wiz.review", "待配置"))}</div>
        </button>
      `).join("")}
    </div>

    ${stepBody}

    <div class="modal-footer between">
      <button type="button" class="pill-btn pill-outline" ${step <= 1 ? "disabled" : ""} onclick="state.onboardingStep=${Math.max(1, step - 1)}; renderOnboardingWizard()">${esc(t("wiz.prev", "上一步"))}</button>
      <div style="display:flex;gap:8px">
        <button type="button" class="pill-btn pill-white" onclick="closeModal()">${esc(t("wiz.later", "稍后再说"))}</button>
        ${step < 3
          ? `<button type="button" class="pill-btn pill-primary" onclick="state.onboardingStep=${step + 1}; renderOnboardingWizard()">${esc(t("wiz.next", "下一步 →"))}</button>`
          : `<button type="button" class="pill-btn pill-primary" onclick="completeOnboardingNow()">${esc(t("wiz.finish", "完成引导"))}</button>`}
      </div>
    </div>
  `;
}

export function confirmDeleteArtifact(relPath) {
  const modal = document.getElementById("m3-modal-card");
  modal.innerHTML = `
    <div class="modal-header">
      <h3 style="margin:0;font-size:17px;font-weight:600">${esc(t("artifacts.deleteTitle", "删除本地产物？"))}</h3>
      <button type="button" class="icon-close" onclick="closeModal()">✕</button>
    </div>
    <div class="m3-card-subtle mono" style="padding:10px;font-size:12px;word-break:break-all">${esc(relPath)}</div>
    <p class="page-sub" style="margin:0">${esc(t("artifacts.deleteWarn", "将从本地磁盘永久移除该文件及实验元数据，无法恢复。"))}</p>
    <div class="modal-footer">
      <button type="button" class="pill-btn pill-outline" onclick="closeModal()">${esc(t("drawer.cancel", "取消"))}</button>
      <button type="button" class="pill-btn pill-danger" data-action="do-delete-artifact" data-path="${esc(relPath)}">${esc(t("artifacts.deleteConfirm", "确认删除"))}</button>
    </div>
  `;
  showModalBackdrop();
}
