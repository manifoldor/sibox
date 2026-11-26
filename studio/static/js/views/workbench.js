/* Sibox Workbench View */
import {
  esc,
  fmtDuration,
  getAccelerator,
  getProfile,
  getProfileIcon,
  isEn,
  locModality,
  locPortLabel,
  locProfile,
  state,
  t,
} from "../state.js";

export function renderLogRowsHtml(limit) {
  let rows = state.logs;
  if (state.view === "logs" && state.logFilter !== "ALL") {
    rows = rows.filter((l) => l.source === state.logFilter);
  }
  const sliced = rows.slice(-limit).reverse();
  if (sliced.length === 0) {
    return `<div style="color:var(--md-ink-muted);padding:8px 0">${esc(t("logs.noLogs", "暂无日志。"))}</div>`;
  }
  return sliced.map((l) => `
    <div class="log-row mono">
      <span class="log-ts">${esc(l.ts)}</span>
      <span class="log-tag ${esc(l.source)}">${esc(l.source)}</span>
      <span class="log-msg">${esc(l.line)}</span>
    </div>
  `).join("");
}

export function renderQuickJobsHtml() {
  const jobs = state.jobsData.jobs || [];
  if (jobs.length === 0) {
    return `<div style="font-size:12.5px;color:var(--md-ink-muted)">${esc(t("wb.noJobs", "暂无批处理作业。"))}</div>`;
  }
  return jobs.slice(0, 2).map((j) => {
    const lp = locProfile(getProfile(j.profile_id) || { id: j.profile_id, name: j.profile_name });
    return `
      <div class="m3-hover-row" style="flex-direction:column;align-items:stretch;gap:6px" onclick="navigate('jobs')">
        <div class="kv-row">
          <span style="font-weight:500" class="trunc">${esc(lp.name || j.profile_name)} (${esc(j.accelerator)})</span>
          <span class="mono" style="color:var(--md-primary);font-weight:500">${j.progress}%</span>
        </div>
        <div class="progress-track"><div class="progress-fill ${j.status === "done" ? "green" : ""}" style="width:${j.progress}%"></div></div>
      </div>
    `;
  }).join("");
}

export function renderQuickArtifactsHtml() {
  if (state.artifacts.length === 0) {
    return `<div style="font-size:12.5px;color:var(--md-ink-muted)">${esc(t("wb.noArtifacts", "暂无本地产物，支持从远端拉回或运行任务生成。"))}</div>`;
  }
  return state.artifacts.slice(0, 2).map((a) => {
    const lp = locProfile(getProfile(a.profile_id) || { id: a.profile_id, name: a.profile_name });
    return `
      <div class="m3-hover-row" data-action="select-artifact-nav" data-id="${esc(a.id)}">
        <div style="min-width:0">
          <div style="font-size:13px;font-weight:500" class="trunc">${esc(a.name)}</div>
          <div style="font-size:12px;color:var(--md-ink-muted)">${esc(lp.name || a.profile_name)} · ${esc(a.size_human)}</div>
        </div>
        <span class="chip chip-muted">${esc(locModality(a.type_key, a.type_label))}</span>
      </div>
    `;
  }).join("");
}

export function renderWorkbench() {
  const st = state.status || {};
  const cloud = st.cloud || {};
  const billing = st.billing || {};
  const hw = st.hardware || {};
  const sync = st.sync || {};
  const guard = st.idle_guard || {};
  const prog = st.progress || {};
  const pid = st.provider_id || state.providerId;
  const isSsh = pid === "ssh_host";
  const isAutodl = pid === "autodl";
  const bUnit = billing.billing_unit || (isAutodl ? "CNY" : "CU");
  const profile = getProfile(st.active_profile_id || state.activeProfileId) || state.profiles[0];
  const lProf = locProfile(profile);
  const accel = getAccelerator(st.active_accelerator || profile?.recommended_gpu || "G4", pid);
  const vmActive = Boolean(cloud.vm_active);
  const runtimeBusy = Boolean(st.runtime_busy);
  const sessions = st.sessions || [];
  const focusedSession =
    sessions.find((s) => s.is_focused) ||
    sessions.find((s) => s.session_id === st.active_session_id) ||
    sessions[0] ||
    null;
  const dep = st.deploying || null;
  const depPid = dep?.provider_id || pid;
  const depIsSsh = depPid === "ssh_host";
  const depIsAutodl = depPid === "autodl";
  const depProfile = dep ? (getProfile(dep.profile_id) || profile) : profile;
  const depLProf = locProfile(depProfile);
  const depAccel = dep ? getAccelerator(dep.accelerator, depPid) : accel;

  const sessionStripHtml =
    sessions.length > 1 || (sessions.length >= 1 && runtimeBusy)
      ? `
      <div class="session-strip">
        <span class="stat-k" style="margin-right:4px">${esc(t("wb.activeInstances", "运行中实例"))} (${sessions.length})</span>
        ${sessions
          .map((s) => {
            const sp = locProfile(getProfile(s.profile_id) || { id: s.profile_id, name: s.profile_id });
            const isActiveSess = s.session_id === (focusedSession?.session_id || st.active_session_id);
            const coCount = (s.profile_ids || []).length;
            return `
            <div class="session-pill-group ${isActiveSess ? "active" : ""}">
              <button type="button" class="session-pill-main" data-action="select-session" data-session-id="${esc(s.session_id)}">
                <span class="dot ${s.tunnel_active ? "dot-green" : "dot-blue"}"></span>
                <span>${esc(sp.name)}</span>
                <span class="mono" style="opacity:0.75">${esc(s.accelerator || s.provider_id)}${coCount > 1 ? ` · +${coCount - 1}` : ""}</span>
              </button>
              <button type="button" class="session-pill-stop" data-action="stop-session" data-session-id="${esc(s.session_id)}" title="${esc(t("wb.stopThis", "停止此实例"))}">✕</button>
            </div>
          `;
          })
          .join("")}
      </div>
    `
      : "";

  let deployHtml = "";
  if (runtimeBusy) {
    const sNum = prog.stage_num || 1;
    const steps = isEn() ? [
      { n: 1, label: depIsSsh ? "Probe Host" : (depIsAutodl ? "Boot AutoDL" : "Allocate VM"), sub: depIsSsh ? esc(depAccel?.id || "") : (prog.attempt ? `Attempt ${prog.attempt}` : "Checking") },
      { n: 2, label: "Environment", sub: depIsSsh ? "uv venv" : (depIsAutodl ? "/root/autodl-tmp" : "Packages") },
      { n: 3, label: "Weights & Inputs", sub: prog.percent ? `${prog.percent}% · ${prog.speed || ""}` : "Staging" },
      { n: 4, label: "SSH Tunnel", sub: "Port forwarding" },
      { n: 5, label: "Health Check", sub: "Ready" },
    ] : [
      { n: 1, label: depIsSsh ? "节点探测" : (depIsAutodl ? "AutoDL 开机" : "抢卡分配"), sub: depIsSsh ? esc(depAccel?.id || "") : (prog.attempt ? `第 ${prog.attempt} 轮` : "检查会话") },
      { n: 2, label: "环境依赖", sub: depIsSsh ? "uv 独立 venv" : (depIsAutodl ? "/root/autodl-tmp" : "系统包与框架") },
      { n: 3, label: "权重与素材", sub: prog.percent ? `${prog.percent}% · ${prog.speed || ""}` : "准备下载" },
      { n: 4, label: "SSH 隧道", sub: "端口复用" },
      { n: 5, label: "服务就绪", sub: "健康检测" },
    ];
    deployHtml = `
      <section class="hero-deploying">
        <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px">
          <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px">
            <span class="chip chip-warning"><span class="dot dot-amber pulse"></span> ${esc(t("wb.deploying", "正在部署"))} · ${esc(depLProf.name || "")}</span>
            <span class="chip chip-outline mono">${esc(depAccel?.id || "")} · ${esc(dep?.session_name || cloud.session_name || "")}</span>
          </div>
          <button type="button" class="pill-btn pill-sm pill-danger-soft" onclick="cancelDeploy()">${esc(t("wb.abortDeploy", "中止部署"))}</button>
        </div>

        <div class="stepper-grid">
          ${steps.map((step) => {
            const cls = step.n < sNum ? "done" : step.n === sNum ? "active" : "";
            const badge = step.n < sNum ? "✓" : String(step.n);
            return `
              <div class="step-item ${cls}">
                <div style="font-weight:600"><span class="step-num">${badge}</span>${esc(step.label)}</div>
                <div style="margin-top:4px;opacity:0.9" class="trunc">${esc(step.sub)}</div>
              </div>
            `;
          }).join("")}
        </div>

        <div class="m3-card-subtle" style="padding:12px 14px;display:flex;flex-direction:column;gap:8px">
          <div style="display:flex;justify-content:space-between;gap:12px;font-size:12px">
            <span style="font-weight:500">${esc(prog.message || (isEn() ? "Initializing remote runtime..." : "正在初始化远端环境…"))}${prog.current_file ? " · " + esc(prog.current_file) : ""}</span>
            <span class="mono" style="color:var(--md-primary);font-weight:600">${prog.percent || 0}%${prog.speed ? " · " + esc(prog.speed) : ""}${prog.eta ? " · ETA " + esc(prog.eta) : ""}</span>
          </div>
          <div class="progress-track"><div class="progress-fill" style="width:${prog.percent || 12}%"></div></div>
        </div>
      </section>
    `;
  }

  let heroHtml = "";
  if (vmActive) {
    const primaryPort = (st.tunnel?.ports || []).find((p) => p.primary) || (st.tunnel?.ports || [])[0];
    const openUrl = primaryPort?.url || "#";
    const provTitle = isSsh ? (isEn() ? "SSH" : "SSH 节点") : (isAutodl ? "AutoDL" : "Google Colab");
    const rateDisplay = bUnit === "CNY" ? `¥${Number(billing.usage_rate || 0).toFixed(2)}` : Number(billing.usage_rate || 0).toFixed(2);
    const rateUnit = bUnit === "CNY" ? "CNY/h" : "CU/h";
    const costDisplay = bUnit === "CNY" ? `¥${Number(billing.estimated_cost || 0).toFixed(2)}` : Number(billing.estimated_cost || 0).toFixed(2);
    const costUnit = bUnit === "CNY" ? "CNY" : "CU";
    const coHosted = (focusedSession?.profile_ids || []).filter((x) => x !== profile?.id);
    const runningHtml = `
      <section class="hero-running">
        <div style="min-width:0;flex:1">
          <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px">
            <span class="chip chip-success"><span class="dot dot-green pulse"></span> ${esc(t("wb.running", "运行中"))} · ${provTitle} ${esc(accel?.id || cloud.hardware || "")}</span>
            <span class="chip chip-blue">${esc(lProf.category_badge || "")}</span>
            <span class="chip chip-muted mono">${isSsh ? "host: " : "vm: "}${esc(cloud.session_name || "")}</span>
            ${coHosted.map((cid) => {
              const cp = locProfile(getProfile(cid) || { id: cid, name: cid });
              return `<span class="chip chip-primary">+ ${esc(cp.name)}</span>`;
            }).join("")}
          </div>
          <div class="hero-identity">
            <div class="profile-icon-box" style="background:${esc(profile?.accent_bg || "#EDF2FA")}">
              ${getProfileIcon(profile?.icon, profile?.accent_ink || "#0B57D0")}
            </div>
            <div style="min-width:0">
              <h1 style="margin:0;font-size:20px;font-weight:600" class="trunc">${esc(lProf.name || "")}</h1>
              <p class="page-sub trunc">${esc(accel?.name || cloud.hardware || "")} · ${esc(accel?.vram || "")}${cloud.shape ? " · " + esc(cloud.shape) : ""}</p>
            </div>
          </div>
        </div>

        <div style="display:flex;flex-wrap:wrap;align-items:center;gap:12px">
          <div class="hero-stats-box">
            <div><div class="stat-k">${esc(t("wb.uptime", "运行时长"))}</div><div class="stat-v mono">${fmtDuration(billing.uptime_seconds)}</div></div>
            <div class="stat-sep"></div>
            <div><div class="stat-k">${esc(t("wb.rate", "费率"))}</div><div class="stat-v mono">${rateDisplay} <span style="font-size:12px;font-weight:400;color:var(--md-ink-muted)">${rateUnit}</span></div></div>
            <div class="stat-sep"></div>
            <div><div class="stat-k">${esc(t("wb.estCost", "预估"))}</div><div class="stat-v mono" style="color:var(--md-primary)">${costDisplay} <span style="font-size:12px;font-weight:400;color:var(--md-ink-muted)">${costUnit}</span></div></div>
          </div>
          <button id="wb-running-new-run-btn" type="button" class="pill-btn pill-white" onclick="openLaunchDrawer(state.status?.active_profile_id || 'comfyui')">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>
            <span>${esc(t("wb.newRun", "新建运行"))}</span>
          </button>
          <button type="button" class="pill-btn pill-neutral" onclick="triggerSyncNow()">${esc(t("wb.syncNowBtn", "拉回产物"))}</button>
          <a href="${esc(openUrl)}" target="_blank" rel="noopener" class="pill-btn pill-primary" style="text-decoration:none">
            <span>${esc(t("wb.openMainUi", "打开主界面 ↗"))}</span>
          </a>
        </div>
      </section>
    `;
    heroHtml = `${sessionStripHtml}${deployHtml}${runningHtml}`;
  } else if (runtimeBusy) {
    heroHtml = `${sessionStripHtml}${deployHtml}`;
  } else {
    const quickIds = ["comfyui", "llm-serve", "robotics-sim", "remote-dev"];
    const balPart = isAutodl
      ? (billing.balance != null
        ? `AutoDL <strong class="mono" style="color:var(--md-ink)">¥${Number(billing.balance).toFixed(2)}</strong>`
        : `AutoDL <strong style="color:var(--md-warning-ink)">${state.autodlConfigured ? (isEn() ? "Connecting" : "连接中") : (isEn() ? "Unset" : "待配置")}</strong>`)
      : `Colab <strong class="mono" style="color:var(--md-ink)">${billing.balance != null ? Number(billing.balance).toFixed(2) + " CU" : (isEn() ? "Checking" : "检测中")}</strong>`;
    const autoPart = isEn()
      ? `AutoDL ${state.autodlConfigured ? "Ready" : "Pay-as-you-go"}`
      : `AutoDL ${state.autodlConfigured ? "已配置" : "按量计费"}`;
    const sshNodesStr = esc(state.sshAccelerators.map((x) => x.id).join(", ") || (isEn() ? "none" : "无"));
    const sshPart = isEn()
      ? `<strong class="mono">${state.sshAccelerators.length}</strong> SSH nodes (<span class="mono">${sshNodesStr}</span>)`
      : `<strong class="mono">${state.sshAccelerators.length}</strong> 台 SSH 节点（<span class="mono">${sshNodesStr}</span>）`;
    const offlinePill = isSsh ? t("wb.offlineSsh", "SSH 节点就绪") : (isAutodl ? t("wb.offlineAutodl", "AutoDL 待机 · ¥0.00/h") : t("wb.offlineColab", "Colab 待机 · 0.00 CU/h"));
    const heroSub = `${balPart} · ${autoPart} · ${sshPart}`;
    heroHtml = `
      <section class="hero-offline">
        <div class="hero-offline-top">
          <div style="max-width:680px">
            <span class="chip chip-muted"><span class="dot dot-gray"></span> ${esc(offlinePill)}</span>
            <h1 class="hero-title">${esc(t("wb.heroTitle", "按需启动云端 GPU / TPU / SSH 工作站"))}</h1>
            <p class="page-sub">${heroSub}</p>
          </div>
          <div style="display:flex;align-items:center;gap:8px;flex-shrink:0">
            <button id="wb-new-run-btn" type="button" class="pill-btn pill-primary" onclick="openLaunchDrawer(state.status?.active_profile_id || 'comfyui')">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>
              <span>${esc(t("fab.newRun", "新建运行"))}</span>
            </button>
            <button type="button" class="pill-btn pill-white" onclick="navigate('profiles')">${esc(t("wb.browseAll", "全部场景"))} (${state.profiles.length})</button>
          </div>
        </div>
        <div class="hero-quick-row">
          <span style="font-size:12px;color:var(--md-ink-muted)">${esc(t("wb.quickStart", "快速启动："))}</span>
          ${quickIds.map((id) => {
            const p = getProfile(id);
            if (!p) return "";
            const lp = locProfile(p);
            const shortName = lp.name.replace(/\s*\([^)]*\)/g, "").trim();
            return `
              <button type="button" class="pill-btn pill-sm pill-soft-white" data-action="launch-profile" data-profile="${esc(p.id)}">
                <span class="dot" style="background:${esc(p.accent_ink)}"></span>
                <span>${esc(shortName)}</span>
                <span class="mono" style="color:var(--md-ink-muted)">${esc(p.recommended_gpu)}</span>
              </button>
            `;
          }).join("")}
        </div>
      </section>
    `;
  }

  const idleBanner = guard.warning_active ? `
    <div class="m3-card" style="background:var(--md-warning-bg);border-color:#F5E0A3;display:flex;align-items:center;justify-content:space-between;gap:12px">
      <div style="font-size:12px;color:var(--md-warning-ink);font-weight:500">
        ${isEn()
          ? `Idle auto-stop in <strong>${guard.auto_stop_in_sec}s</strong> (GPU below threshold).`
          : `GPU 利用率持续低于阈值，将在 <strong>${guard.auto_stop_in_sec} 秒</strong> 后自动拉回产物并停机。`}
      </div>
      <button type="button" class="pill-btn pill-sm pill-white" onclick="snoozeIdleGuard()">${esc(t("wb.idleBannerBtn", "延后 20 分钟"))}</button>
    </div>
  ` : "";

  const ports = st.tunnel?.ports || (profile?.ports || []).map((p) => ({
    local: p.local,
    remote: p.remote,
    label: p.label,
    protocol: p.protocol,
    url: `http://127.0.0.1:${p.local}${p.url_suffix || ""}`,
    tcp_open: false,
    ready: false,
  }));
  const notes = profile?.endpoint_notes || [];

  const vramPct = hw.vram_total_gib ? Math.round((hw.vram_used_gib / hw.vram_total_gib) * 100) : 0;
  const gpuUtilPct = hw.gpu_util_pct != null ? hw.gpu_util_pct : 0;
  const diskPct = hw.disk_total_gb ? Math.round((hw.disk_used_gb / hw.disk_total_gb) * 100) : 0;

  return `
    ${idleBanner}
    ${heroHtml}

    <div class="grid-wb">
      <div class="col-stack">
        <section>
          <div class="m3-section-head">
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px">
              <h2 class="card-title">${esc(t("wb.portsTitle", "服务端口"))} · ${esc(lProf.name || "")}</h2>
              <span class="chip chip-success">${esc(t("wb.portsBadge", "SSH 复用隧道"))}</span>
            </div>
            <div style="display:flex;align-items:center;gap:8px">
              ${vmActive ? `
                <button type="button" class="pill-btn pill-xs pill-tonal" onclick="startTunnelOnly()">${esc(t("wb.reconnectTunnel", "重连"))}</button>
                <button type="button" class="pill-btn pill-xs pill-ghost" onclick="stopTunnelOnly()">${esc(t("wb.disconnectTunnel", "断开"))}</button>
              ` : ""}
              <button type="button" class="link-btn" data-action="launch-profile" data-profile="${esc(profile?.id || "comfyui")}">${esc(t("wb.switchProfile", "切换场景"))}</button>
            </div>
          </div>

          <div class="grid-2">
            ${ports.map((pt) => {
              const ptLabel = locPortLabel(pt.label);
              return `
              <div class="port-card">
                <div class="port-card-head">
                  <div style="display:flex;align-items:center;gap:6px;min-width:0">
                    <span class="dot ${pt.ready ? "dot-green" : pt.tcp_open ? "dot-amber" : "dot-gray"}"></span>
                    <span style="font-size:13.5px;font-weight:500" class="trunc">${esc(ptLabel)}</span>
                  </div>
                  <span class="mono" style="font-size:12px;font-weight:500;color:var(--md-primary)">:${pt.local}${(pt.remote && Number(pt.local) !== Number(pt.remote)) ? ` ← :${pt.remote}` : ""}</span>
                </div>
                <div class="port-card-foot">
                  <div class="mono trunc" style="font-size:12px;color:var(--md-ink-muted)">${esc(pt.url)}</div>
                  <div style="display:flex;align-items:center;gap:4px;flex-shrink:0">
                    <button type="button" class="pill-btn pill-xs pill-ghost" data-action="copy" data-value="${esc(pt.url)}" data-label="${esc(ptLabel)}">${esc(t("wb.copy", "复制"))}</button>
                    <a href="${esc(pt.url)}" target="_blank" rel="noopener" class="pill-btn pill-xs ${pt.tcp_open ? "pill-tonal" : "pill-muted"}" style="text-decoration:none;${pt.tcp_open ? "" : "pointer-events:none;opacity:0.65"}">${esc(t("wb.open", "打开 ↗"))}</a>
                  </div>
                </div>
              </div>
            `;
            }).join("")}

            ${notes.map((n) => {
              const nLabel = locPortLabel(n.label);
              return `
              <div class="port-card">
                <div class="port-card-head">
                  <div style="display:flex;align-items:center;gap:6px;min-width:0">
                    <span class="dot dot-blue"></span>
                    <span style="font-size:13.5px;font-weight:500" class="trunc">${esc(nLabel)}</span>
                  </div>
                  <span class="chip chip-blue mono" style="padding:1px 7px">${esc(n.key)}</span>
                </div>
                <div class="port-card-foot">
                  <div class="mono trunc" style="font-size:12px;color:var(--md-ink-muted)">${esc(n.value)}</div>
                  <button type="button" class="pill-btn pill-xs pill-ghost" style="flex-shrink:0" data-action="copy" data-value="${esc(n.value)}" data-label="${esc(nLabel)}">${esc(t("wb.copy", "复制"))}</button>
                </div>
              </div>
            `;
            }).join("")}
          </div>
        </section>

        <section class="kpi-strip">
          <div class="kpi-cell">
            <div>
              <div class="stat-k">${esc(t("wb.vram", "显存"))} (${esc(accel?.id || "GPU")})</div>
              <div class="stat-v mono" style="margin-top:4px">${hw.available && hw.vram_total_gib != null ? `${hw.vram_used_gib} / ${hw.vram_total_gib} GiB` : `-- / ${esc(accel?.vram?.replace(" VRAM", "") || "--")}`}</div>
            </div>
            <div class="progress-track" style="margin-top:12px"><div class="progress-fill" style="width:${vramPct}%"></div></div>
          </div>

          <div class="kpi-cell">
            <div>
              <div class="stat-k">${esc(t("wb.gpuUtil", "GPU 利用率"))}</div>
              <div class="stat-v mono" style="margin-top:4px">${hw.available && hw.gpu_util_pct != null ? `${hw.gpu_util_pct}%` : (vmActive ? esc(t("wb.checking", "检测中")) : "0%")}</div>
            </div>
            <div class="progress-track" style="margin-top:12px"><div class="progress-fill green" style="width:${gpuUtilPct}%"></div></div>
          </div>

          <div class="kpi-cell">
            <div>
              <div class="stat-k">${esc(t("wb.diskFree", "工作盘可用"))}</div>
              <div class="stat-v mono" style="margin-top:4px">${hw.available && hw.disk_free_gb != null ? `${hw.disk_free_gb} / ${hw.disk_total_gb} GB` : (vmActive ? esc(t("wb.checking", "检测中")) : esc(t("wb.waitingMount", "未挂载")))}</div>
            </div>
            <div class="progress-track" style="margin-top:12px"><div class="progress-fill" style="width:${diskPct}%"></div></div>
          </div>

          <div class="kpi-cell">
            <div>
              <div class="stat-k">${esc(t("wb.idleGuard", "空闲停机"))}</div>
              <div class="stat-v mono" style="margin-top:4px;color:${guard.enabled ? "var(--md-success-ink)" : "var(--md-ink-muted)"}">${state.settings?.idle_minutes || 20} ${esc(t("wb.minutesThreshold", "分钟"))}</div>
            </div>
            <div style="font-size:12px;color:var(--md-ink-muted);margin-top:8px" class="trunc">
              ${guard.enabled ? (isEn() ? `GPU < ${state.settings?.idle_gpu_threshold || 5}% auto-stop` : `GPU < ${state.settings?.idle_gpu_threshold || 5}% 自动停机`) : esc(t("wb.idleGuardOff", "护栏已关闭"))}
            </div>
          </div>
        </section>

        <section class="light-console">
          <div class="console-head">
            <div style="display:flex;align-items:center;gap:8px;font-size:13px;font-weight:500">
              <span class="dot dot-blue"></span>
              <span>${esc(t("wb.consoleTitle", "运行日志"))}</span>
            </div>
            <button type="button" class="link-btn" onclick="navigate('logs')">${esc(t("wb.consoleLink", "诊断与 MCP →"))}</button>
          </div>
          <div class="console-body" id="live-log-rows">
            ${renderLogRowsHtml(6)}
          </div>
        </section>
      </div>

      <div class="col-stack">
        <section class="m3-card" style="display:flex;flex-direction:column;gap:14px">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
            <h2 class="card-title">${esc(t("wb.rsyncTitle", "文件同步"))}</h2>
            <span class="chip chip-blue mono">${esc(sync.last_transport || "rsync")}</span>
          </div>
          <p class="page-sub" style="margin:0">${esc(t("wb.rsyncDesc", "经由复用隧道上传本地素材，并拉回远端产物至本地。"))}</p>
          <div style="border-top:1px solid var(--md-outline);padding-top:12px;display:flex;flex-direction:column;gap:8px">
            <div class="kv-row"><span style="color:var(--md-ink-muted)">${esc(t("wb.lastSync", "上次同步"))}</span><span style="font-weight:500;color:var(--md-success-ink)">${esc((!sync.last_sync_str || sync.last_sync_str === "尚未同步") ? t("wb.notSynced", "尚未同步") : sync.last_sync_str)}</span></div>
            <div class="kv-row"><span style="color:var(--md-ink-muted)">${esc(t("wb.stagedFiles", "待传文件"))}</span><span class="mono" style="font-weight:500">${sync.staged_files || 0}${isEn() ? "" : " 个"}</span></div>
            <div class="kv-row"><span style="color:var(--md-ink-muted)">${esc(t("wb.syncInterval", "同步周期"))}</span><span style="font-weight:500">${isEn() ? `${state.settings?.sync_interval_minutes || 10} min` : `每 ${state.settings?.sync_interval_minutes || 10} 分钟`}</span></div>
          </div>
          <div class="grid-2" style="gap:8px">
            <button type="button" class="pill-btn pill-soft-white" onclick="openUploadModal()">${esc(t("wb.uploadBtn", "上传素材"))}</button>
            <button type="button" class="pill-btn pill-tonal" onclick="triggerSyncNow()" ${vmActive ? "" : "disabled"}>${esc(t("wb.syncNowBtn", "拉回产物"))}</button>
          </div>
        </section>

        <section class="m3-card" style="display:flex;flex-direction:column;gap:12px">
          <div style="display:flex;align-items:center;justify-content:space-between">
            <h2 class="card-title">${esc(t("wb.jobsVaultTitle", "作业与产物"))}</h2>
            <button type="button" class="link-btn" onclick="navigate('jobs')">${esc(t("wb.allJobs", "全部作业"))}</button>
          </div>
          ${renderQuickJobsHtml()}
          <div style="border-top:1px solid var(--md-outline);padding-top:12px;display:flex;flex-direction:column;gap:6px">
            <div class="kv-row">
              <span style="color:var(--md-ink-muted);font-weight:500">${esc(t("wb.recentArtifacts", "最新产物"))} (${state.artifacts.length})</span>
              <button type="button" class="link-btn" onclick="navigate('artifacts')">${esc(t("wb.openVault", "全部 →"))}</button>
            </div>
            ${renderQuickArtifactsHtml()}
          </div>
        </section>
      </div>
    </div>
  `;
}
