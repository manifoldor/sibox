/* Sibox Compute & Ledger View (+ Colab OAuth2 Auth Card) */
import { esc, isEn, locBadge, locDay, locProfileTitle, locProvider, state, t } from "../state.js";

export function renderColabAuthPanel(prefix, opts = {}) {
  const ca = state.colabAuth || state.onboarding?.providers?.colab_auth || {
    state: "not_installed",
    installed: false,
    authenticated: false,
    install_cmd: "uv tool install google-colab-cli",
  };
  const authState = ca.state || (ca.authenticated ? "authorized" : (ca.installed ? "not_logged_in" : "not_installed"));
  const flow = state.colabOAuthFlow;
  const confirmLogout = state.colabLogoutConfirm === prefix;
  const busy = state.colabBusy;
  const bal = ca.balance_cu != null ? ca.balance_cu : (state.status?.billing_unit === "CU" ? state.status?.balance : null);

  let statusChip = `<span class="chip chip-warning">${esc(t("colab.notInstalled", "未装 CLI"))}</span>`;
  if (authState === "authorized") statusChip = `<span class="chip chip-success">${esc(t("colab.authorized", "已授权 ✓"))}</span>`;
  else if (authState === "not_logged_in") statusChip = `<span class="chip chip-warning">${esc(t("colab.signIn", "待登录"))}</span>`;
  else if (authState === "expired") statusChip = `<span class="chip chip-danger">${esc(t("colab.expired", "已过期"))}</span>`;

  let bodyHtml = "";
  if (authState === "not_installed") {
    const cmd = ca.install_cmd || "uv tool install google-colab-cli";
    bodyHtml = `
      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px">
        <div style="font-size:12px;color:var(--md-ink-muted)">${esc(t("colab.installDesc", "需安装官方 CLI（无需自建 GCP 应用），或直接使用 AutoDL / SSH。"))}</div>
        <div style="display:flex;gap:8px;flex-shrink:0">
          <button type="button" class="pill-btn pill-sm pill-white" data-action="copy" data-value="${esc(cmd)}" data-label="CLI">${esc(t("colab.copyCmd", "复制命令"))}</button>
          <button type="button" class="pill-btn pill-sm pill-primary" ${busy === "install" ? "disabled" : ""} data-action="colab-install" data-prefix="${esc(prefix)}">${busy === "install" ? esc(t("colab.installing", "安装中…")) : esc(t("colab.installBtn", "安装 CLI"))}</button>
        </div>
      </div>
      <div class="mono" style="font-size:12px;background:var(--md-surface);padding:7px 10px;border-radius:8px;border:1px solid var(--md-outline)">${esc(cmd)}</div>
    `;
  } else if (authState === "authorized") {
    bodyHtml = `
      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px">
        <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:12px;color:var(--md-ink-muted)">
          <span>${esc(t("colab.keychainDesc", "加密存放在系统钥匙串（google-colab-cli），自动续期。"))}</span>
          ${bal != null ? `<span class="chip chip-primary mono">${esc(t("colab.balance", "余额"))} ${Number(bal).toFixed(2)} CU</span>` : ""}
          ${ca.network_error ? `<span class="chip chip-warning">${esc(t("colab.netBlocked", "实时校验受限"))}</span>` : ""}
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;flex-shrink:0">
          <button type="button" class="pill-btn pill-xs pill-tonal" ${busy === "verify" ? "disabled" : ""} data-action="colab-verify" data-prefix="${esc(prefix)}">${busy === "verify" ? esc(t("colab.verifying", "校验中…")) : esc(t("colab.verifyBtn", "校验连通"))}</button>
          ${confirmLogout ? `
            <button type="button" class="pill-btn pill-xs pill-danger" ${busy === "logout" ? "disabled" : ""} data-action="colab-logout" data-prefix="${esc(prefix)}">${busy === "logout" ? esc(t("colab.clearing", "清除中…")) : esc(t("colab.confirmSignOut", "确认退出"))}</button>
            <button type="button" class="pill-btn pill-xs pill-white" data-action="colab-cancel-logout">${esc(t("drawer.cancel", "取消"))}</button>
          ` : `
            <button type="button" class="pill-btn pill-xs pill-white" data-action="colab-confirm-logout" data-prefix="${esc(prefix)}">${esc(t("colab.switchBtn", "切换 / 退出"))}</button>
          `}
        </div>
      </div>
      ${confirmLogout ? `<div style="font-size:12px;color:var(--md-danger)">${esc(t("colab.logoutWarn", "将清除本地 Keychain 凭证，随后可重新授权其他账号。"))}</div>` : ""}
    `;
  } else {
    bodyHtml = `
      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px">
        <div style="font-size:12px;color:var(--md-ink-muted)">${esc(t("colab.oauthDesc", "打开 Google 官方授权页并登录，将授权码粘贴至下方。"))}</div>
        <button type="button" class="pill-btn pill-sm pill-primary" style="flex-shrink:0" ${busy === "start" ? "disabled" : ""} data-action="colab-start" data-prefix="${esc(prefix)}">${busy === "start" ? esc(t("colab.starting", "生成中…")) : (flow ? esc(t("colab.reopenBtn", "重新打开")) : esc(t("colab.connectBtn", "连接账号")))}</button>
      </div>
      ${flow ? `
        <div style="background:var(--md-surface);border:1px solid var(--md-primary);border-radius:10px;padding:10px 12px;display:flex;flex-direction:column;gap:8px">
          <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;font-size:12px">
            <span style="font-weight:600;color:var(--md-ink)">${esc(t("colab.stepHint", "1/2 登录 Google 并复制授权码"))}</span>
            <div style="display:flex;gap:8px">
              <a href="${esc(flow.auth_url)}" target="_blank" rel="noopener noreferrer" class="link-btn" style="text-decoration:none">${esc(t("colab.openPage", "打开授权页 ↗"))}</a>
              <button type="button" class="link-btn" data-action="copy" data-value="${esc(flow.auth_url)}" data-label="OAuth URL">${esc(t("colab.copyUrl", "复制链接"))}</button>
            </div>
          </div>
          <div style="display:flex;gap:8px">
            <input id="${esc(prefix)}-colab-code" type="text" class="form-control mono" placeholder="${esc(t("colab.codePlaceholder", "粘贴授权码（如 4/0A...）"))}" />
            <button type="button" class="pill-btn pill-sm pill-primary" style="flex-shrink:0" ${busy === "complete" ? "disabled" : ""} data-action="colab-complete" data-prefix="${esc(prefix)}">${busy === "complete" ? esc(t("colab.exchanging", "验证中…")) : esc(t("colab.submitCode", "提交"))}</button>
            <button type="button" class="pill-btn pill-sm pill-white" style="flex-shrink:0" data-action="colab-cancel-flow">${esc(t("drawer.cancel", "取消"))}</button>
          </div>
        </div>
      ` : ""}
    `;
  }

  const wrapAttr = opts.flat ? "" : `class="m3-card-subtle"`;
  return `
    <div ${wrapAttr} style="display:flex;flex-direction:column;gap:8px;${opts.flat ? "" : "padding:14px 16px;"}">
      <div class="kv-row">
        <div style="display:flex;align-items:center;gap:8px">
          <label class="form-label" style="margin:0">${esc(t("compute.colabAuthTitle", "Google Colab 账号授权 (OAuth2)"))}</label>
          ${ca.colab_version ? `<span class="chip chip-muted mono" style="padding:1px 7px">${esc(ca.colab_version)}</span>` : ""}
        </div>
        ${statusChip}
      </div>
      ${bodyHtml}
    </div>
  `;
}

export function renderCompute() {
  const s = state.settings || {
    idle_guard_enabled: true,
    idle_minutes: 20,
    idle_gpu_threshold: 5,
    budget_alert_cu: 50,
    budget_alert_cny: 30,
    mcp_max_budget_cu: 30,
    mcp_max_budget_cny: 15,
    mcp_block_dangerous_exec: true,
    fallback_ssh_host: "",
    fallback_provider: "",
    fallback_autodl_gpu: "RTX-4090",
    fallback_after_attempts: 5,
    sync_enabled: true,
    sync_interval_minutes: 10,
    autodl_default_image_uuid: "",
    autodl_default_region: "",
    autodl_expand_disk_gb: 0,
    autodl_enable_turbo: true,
  };
  const billing = state.status?.billing || {};
  const bal = billing.balance;
  const bUnit = billing.billing_unit || (state.providerId === "autodl" ? "CNY" : "CU");
  const secKeys = state.secretsStatus?.keys || {};
  const secBackend = state.secretsStatus?.backend || "macos-keychain";
  const weekly = state.ledger?.weekly || [];
  const isCnyLedger = state.ledgerTab === "cny";
  const maxTrend = Math.max(
    isCnyLedger ? 5 : 10,
    ...weekly.map((w) => Number((isCnyLedger ? w.cny : w.cu) || 0))
  );
  const recent = state.ledger?.recent || [];
  const sshHostsList = state.sshAccelerators || [];

  return `
    <div>
      <h1 class="page-title">${esc(t("compute.title", "算力与账本"))}</h1>
      <p class="page-sub">${esc(t("compute.subtitle", "管理算力后端、系统钥匙串凭据、成本护栏与消费账本。"))}</p>
    </div>

    <section>
      <h2 class="section-label">${esc(t("compute.providers", "算力后端"))}</h2>
      <div class="grid-3">
        ${state.providers.map((p) => {
          const lp = locProvider(p);
          const isCurrent = p.id === state.providerId;
          const isSsh = p.id === "ssh_host";
          const isAutodl = p.id === "autodl";
          const isColab = p.id === "colab";
          const ca = state.colabAuth || state.onboarding?.providers?.colab_auth || {};
          const colabBadgeText = ca.authenticated ? t("colab.authorized", "已授权 ✓") : (ca.installed ? t("colab.signIn", "待登录") : t("colab.notInstalled", "未装 CLI"));
          const badgeClass = isAutodl
            ? (state.autodlConfigured ? "chip-success" : "chip-warning")
            : (isColab ? (ca.authenticated ? "chip-success" : "chip-warning") : "chip-success");
          const badgeText = isAutodl ? lp.subtitle : (isColab ? colabBadgeText : lp.subtitle);
          return `
            <div class="m3-card flex-card ${isCurrent ? "m3-card-selected" : ""}">
              <div>
                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
                  <strong style="font-weight:500;font-size:15px">${esc(lp.name)}</strong>
                  <span class="chip ${badgeClass}">${esc(badgeText)}</span>
                </div>
                <p class="page-sub" style="margin-top:8px;line-height:1.5">${esc(lp.description)}</p>
                ${isSsh && sshHostsList.length ? `
                  <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px">
                    ${sshHostsList.map((h) => `
                      <span class="chip ${h.online === true ? "chip-success" : (h.online === false ? "chip-danger" : "chip-outline")} mono">
                        ${esc(h.id)}${h.online === true ? " ✓" : ""}
                      </span>
                    `).join("")}
                  </div>
                ` : ""}
              </div>
              <div style="padding-top:10px;border-top:1px solid var(--md-outline)" class="kv-row">
                ${isSsh ? `
                  <button type="button" class="link-btn" onclick="probeSshHostsNow()">${esc(t("compute.probeHosts", "探测节点"))}</button>
                  <button type="button" class="pill-btn pill-xs ${isCurrent ? "pill-tonal" : "pill-white"}" data-action="switch-provider" data-provider="${esc(p.id)}">${isCurrent ? esc(t("compute.isDefault", "当前默认")) : esc(t("compute.setDefault", "设为默认"))}</button>
                ` : isAutodl ? `
                  <button type="button" class="link-btn" onclick="testAutodlNow()">${state.autodlConfigured ? esc(t("compute.testConn", "连通性自检")) : esc(t("compute.needsToken", "待填 Token"))}</button>
                  <button type="button" class="pill-btn pill-xs ${isCurrent ? "pill-tonal" : "pill-white"}" data-action="switch-provider" data-provider="autodl">${isCurrent ? esc(t("compute.isDefault", "当前默认")) : esc(t("compute.setDefault", "设为默认"))}</button>
                ` : `
                  ${ca.authenticated
                    ? `<span class="mono" style="font-weight:500;color:var(--md-primary)">${(bUnit === "CU" && bal != null) ? Number(bal).toFixed(2) + " CU" : "Colab OAuth2"}</span>`
                    : `<button type="button" class="link-btn" onclick="document.getElementById('compute-colab-auth-box')?.scrollIntoView({behavior:'smooth', block:'center'})">${ca.installed ? esc(t("compute.connectGoogle", "授权账号")) : esc(t("compute.installCli", "安装 CLI"))}</button>`}
                  <button type="button" class="pill-btn pill-xs ${isCurrent ? "pill-tonal" : "pill-white"}" data-action="switch-provider" data-provider="colab">${isCurrent ? esc(t("compute.isDefault", "当前默认")) : esc(t("compute.setDefault", "设为默认"))}</button>
                `}
              </div>
            </div>
          `;
        }).join("")}
      </div>
    </section>

    <section class="m3-panel">
      <div class="m3-list-row">
        <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px">
          <div>
            <h2 class="card-title">${esc(t("compute.keychainTitle", "凭据管理"))}</h2>
            <p class="page-sub" style="margin:2px 0 0 0">${esc(t("compute.keychainSub", "OAuth2 与 API Token 加密存入系统钥匙串并自动脱敏。"))} (<span class="mono">${esc(secBackend)}</span>)</p>
          </div>
          <button type="button" class="pill-btn pill-sm pill-tonal" onclick="testAutodlNow()">${esc(t("compute.testAutodl", "测试 AutoDL"))}</button>
        </div>
      </div>

      <div id="compute-colab-auth-box" class="m3-list-row">
        ${renderColabAuthPanel("compute", { flat: true })}
      </div>

      <div class="m3-list-row">
        <div class="grid-2" style="gap:20px">
          <div style="display:flex;flex-direction:column;gap:8px">
            <div class="kv-row">
              <label class="form-label" style="margin:0">${esc(t("compute.autodlToken", "AutoDL Token"))}</label>
              <span class="chip ${secKeys.autodl_token?.configured ? "chip-success" : "chip-warning"} mono">${secKeys.autodl_token?.configured ? esc(secKeys.autodl_token.masked) : esc(t("compute.unset", "未配置"))}</span>
            </div>
            <div style="display:flex;gap:8px">
              <input id="input-autodl-token" type="password" class="form-control mono" placeholder="${esc(t("compute.autodlPlaceholder", "粘贴 AutoDL 开发者 Token"))}" />
              <button type="button" class="pill-btn pill-sm pill-primary" style="flex-shrink:0" onclick="saveSecretKey('autodl_token', 'input-autodl-token')">${esc(t("compute.saveBtn", "保存"))}</button>
              ${secKeys.autodl_token?.configured ? `<button type="button" class="pill-btn pill-sm pill-ghost" style="flex-shrink:0" data-action="clear-secret" data-key="autodl_token">${esc(t("compute.clearBtn", "清除"))}</button>` : ""}
            </div>
          </div>

          <div style="display:flex;flex-direction:column;gap:8px">
            <div class="kv-row">
              <label class="form-label" style="margin:0">${esc(t("compute.hfToken", "HuggingFace Token"))}</label>
              <span class="chip ${secKeys.hf_token?.configured ? "chip-success" : "chip-muted"} mono">${secKeys.hf_token?.configured ? esc(secKeys.hf_token.masked) : esc(t("compute.unset", "未配置"))}</span>
            </div>
            <div style="display:flex;gap:8px">
              <input id="input-hf-token" type="password" class="form-control mono" placeholder="${esc(t("compute.hfPlaceholder", "hf_...（用于受限模型权重）"))}" />
              <button type="button" class="pill-btn pill-sm pill-primary" style="flex-shrink:0" onclick="saveSecretKey('hf_token', 'input-hf-token')">${esc(t("compute.saveBtn", "保存"))}</button>
              ${secKeys.hf_token?.configured ? `<button type="button" class="pill-btn pill-sm pill-ghost" style="flex-shrink:0" data-action="clear-secret" data-key="hf_token">${esc(t("compute.clearBtn", "清除"))}</button>` : ""}
            </div>
          </div>
        </div>
      </div>

      <div class="m3-list-row">
        <details class="m3-disclosure" ${(state.providerId === "autodl" || state.autodlConfigured) ? "open" : ""}>
          <summary>${esc(t("compute.autodlAdv", "AutoDL 实例默认选项（镜像 / 地区 / 扩容 / 加速）"))}</summary>
          <div class="m3-disclosure-body">
            <div class="grid-4">
              <div>
                <label class="form-label">${esc(t("compute.imgUuid", "默认镜像 UUID"))}</label>
                <input type="text" class="form-control mono" value="${esc(s.autodl_default_image_uuid || "")}" placeholder="${esc(t("compute.imgPlaceholder", "image-xxx（留空用默认）"))}"
                  onchange="saveSettings({ autodl_default_image_uuid: this.value.trim() })" />
              </div>
              <div>
                <label class="form-label">${esc(t("compute.regionLabel", "优先地区"))}</label>
                <input type="text" class="form-control mono" value="${esc(s.autodl_default_region || "")}" placeholder="${esc(t("compute.regionPlaceholder", "如 westDC3,beijingDC2"))}"
                  onchange="saveSettings({ autodl_default_region: this.value.trim() })" />
              </div>
              <div>
                <label class="form-label">${esc(t("compute.diskLabel", "系统盘扩容 (GB)"))}</label>
                <input type="number" class="form-control mono" value="${s.autodl_expand_disk_gb || 0}" min="0" max="500"
                  onchange="saveSettings({ autodl_expand_disk_gb: Number(this.value) })" />
              </div>
              <div style="display:flex;flex-direction:column;justify-content:flex-end">
                <label class="m3-check-field">
                  <span>${esc(t("compute.turboLabel", "学术加速"))}</span>
                  <input type="checkbox" ${s.autodl_enable_turbo !== false ? "checked" : ""} onchange="saveSettings({ autodl_enable_turbo: this.checked })" style="width:16px;height:16px;accent-color:var(--md-primary)" />
                </label>
              </div>
            </div>
          </div>
        </details>

        ${state.autodlTestResult ? `
          <div style="font-size:12px;color:${state.autodlTestResult.ok ? "var(--md-success-ink)" : "var(--md-danger-ink)"}">
            ${state.autodlTestResult.ok
              ? `✓ AutoDL OK · ¥${Number(state.autodlTestResult.balance_cny || 0).toFixed(2)} · ${state.autodlTestResult.instances_count} instances`
              : `✕ ${esc(state.autodlTestResult.error || "Connection failed")}`}
          </div>
        ` : `<div style="font-size:12px;color:var(--md-ink-muted)">${esc(t("compute.sshKeyHint", "将 ~/.ssh/id_ed25519.pub 添加至 AutoDL 控制台即可免密同步。"))}</div>`}
      </div>
    </section>

    <section>
      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin-bottom:10px">
        <h2 class="section-label" style="margin:0">${esc(t("compute.catalogTitle", "算力规格"))}</h2>
        <div class="filter-row">
          <button type="button" class="filter-chip ${state.catalogTab === "colab" ? "active" : ""}" style="height:30px;padding:0 12px"
            onclick="state.catalogTab='colab'; renderCurrentView()">Google Colab (CU)</button>
          <button type="button" class="filter-chip ${state.catalogTab === "autodl" ? "active" : ""}" style="height:30px;padding:0 12px"
            onclick="state.catalogTab='autodl'; renderCurrentView()">AutoDL (CNY ¥)</button>
        </div>
      </div>

      ${state.catalogTab === "autodl" ? `
        <div class="grid-4">
          ${state.autodlAccelerators.map((hw) => `
            <div class="m3-card flex-card ${hw.id === "RTX-4090" ? "m3-card-selected" : ""}" style="padding:14px">
              <div>
                <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
                  <strong style="font-size:13px;font-weight:500">${esc(hw.name)}</strong>
                  <span class="chip chip-blue">${esc(locBadge(hw.badge))}</span>
                </div>
                <div style="font-size:12px;color:var(--md-ink-muted);margin-top:6px">${esc(hw.vram)} · ${esc(hw.ram)}</div>
              </div>
              <div style="padding-top:8px;border-top:1px solid var(--md-outline)" class="kv-row">
                <span class="mono" style="font-weight:500">¥${Number(hw.rate_cny_hr || 0).toFixed(2)} / h</span>
                <button type="button" class="link-btn" data-action="launch-gpu" data-profile="comfyui" data-gpu="${esc(hw.id)}" data-provider="autodl">${esc(t("compute.launchCard", "启动"))}</button>
              </div>
            </div>
          `).join("")}
        </div>
      ` : `
        <div class="grid-4">
          ${state.accelerators.map((hw) => {
            const isTpu = hw.kind === "TPU";
            return `
              <div class="m3-card flex-card ${hw.id === "G4" ? "m3-card-selected" : ""}" style="padding:14px">
                <div>
                  <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
                    <strong style="font-size:13px;font-weight:500">${esc(hw.name)}</strong>
                    <span class="chip ${isTpu ? "chip-tpu" : "chip-blue"}">${esc(locBadge(hw.badge))}</span>
                  </div>
                  <div style="font-size:12px;color:var(--md-ink-muted);margin-top:6px">${esc(hw.vram)} · ${esc(hw.ram)}</div>
                </div>
                <div style="padding-top:8px;border-top:1px solid var(--md-outline)" class="kv-row">
                  <span class="mono" style="font-weight:500">${hw.rate_cu_hr.toFixed(2)} CU/h</span>
                  <button type="button" class="link-btn" data-action="launch-gpu" data-profile="${isTpu ? "robotics-sim" : "comfyui"}" data-gpu="${esc(hw.id)}" data-provider="colab">${esc(t("compute.launchCard", "启动"))}</button>
                </div>
              </div>
            `;
          }).join("")}

          <div class="m3-card-subtle flex-card" style="padding:14px">
            <div>
              <div class="stat-k">${esc(t("compute.quotaTitle", "账户余额"))}</div>
              <div style="font-size:20px;font-weight:500;color:var(--md-success-ink);margin-top:4px" class="mono">
                ${(bUnit === "CU" && bal != null) ? Number(bal).toFixed(2) + " CU" : (bUnit === "CNY" && bal != null ? "¥" + Number(bal).toFixed(2) : "--")}
              </div>
            </div>
            <div style="font-size:12px;color:var(--md-ink-muted);padding-top:8px;border-top:1px solid var(--md-outline)">
              ${(bUnit === "CU" && bal != null) ? (isEn() ? `~<strong>${(bal / 10.05).toFixed(1)}h</strong> on G4 (96G)` : `约合 G4 运行 <strong>${(bal / 10.05).toFixed(1)} 小时</strong>`) : esc(t("compute.refreshHint", "点击顶部刷新最新余额"))}
            </div>
          </div>
        </div>
      `}
    </section>

    <div class="grid-compute-bottom">
      <div class="m3-card" style="display:flex;flex-direction:column;gap:14px">
        <div style="display:flex;align-items:center;justify-content:space-between">
          <h3 class="card-title">${esc(t("compute.guardrailsTitle", "成本护栏与回退"))}</h3>
          <button type="button" class="chip ${s.idle_guard_enabled ? "chip-success" : "chip-muted"}" style="border:none;cursor:pointer"
            onclick="saveSettings({ idle_guard_enabled: ${!s.idle_guard_enabled} })">
            ${s.idle_guard_enabled ? esc(t("compute.idleOn", "空闲停机：开")) : esc(t("compute.idleOff", "空闲停机：关"))}
          </button>
        </div>

        <div>
          <div class="kv-row" style="margin-bottom:6px">
            <span>${esc(t("compute.idleThreshold", "空闲时长阈值"))}</span>
            <strong class="mono" style="color:var(--md-primary)">${s.idle_minutes} ${esc(t("wb.minutesThreshold", "分钟"))}</strong>
          </div>
          <input type="range" min="10" max="60" step="5" value="${s.idle_minutes}" style="width:100%;accent-color:var(--md-primary)"
            onchange="saveSettings({ idle_minutes: Number(this.value) })" />
        </div>

        <div class="grid-2">
          <div>
            <label class="form-label">${esc(t("compute.mcpColabCap", "MCP Colab 上限 (CU/h)"))}</label>
            <input type="number" class="form-control mono" value="${s.mcp_max_budget_cu ?? 30}" min="0" max="5000"
              onchange="saveSettings({ mcp_max_budget_cu: Number(this.value) })" />
          </div>
          <div>
            <label class="form-label">${esc(t("compute.mcpAutodlCap", "MCP AutoDL 上限 (¥/h)"))}</label>
            <input type="number" class="form-control mono" value="${s.mcp_max_budget_cny ?? 15}" min="0" max="10000"
              onchange="saveSettings({ mcp_max_budget_cny: Number(this.value) })" />
          </div>
        </div>

        <div class="grid-2">
          <div>
            <label class="form-label">${esc(t("compute.budgetAlert", "AutoDL 预算提醒 (¥)"))}</label>
            <input type="number" class="form-control mono" value="${s.budget_alert_cny ?? 30}" min="0" max="10000"
              onchange="saveSettings({ budget_alert_cny: Number(this.value) })" />
          </div>
          <div>
            <label class="form-label">${esc(t("compute.fallbackLabel", "Colab 503 自动回退"))}</label>
            <select class="form-control" onchange="applyFallbackChoice(this.value)">
              <option value="" ${!s.fallback_provider && !s.fallback_ssh_host ? "selected" : ""}>${esc(t("compute.fallbackNone", "不启用"))}</option>
              <option value="autodl" ${s.fallback_provider === "autodl" ? "selected" : ""}>${isEn() ? `After ${s.fallback_after_attempts || 5}× 503 -> AutoDL (${esc(s.fallback_autodl_gpu || "RTX-4090")})` : `连续 ${s.fallback_after_attempts || 5} 轮 503 转 AutoDL (${esc(s.fallback_autodl_gpu || "RTX-4090")})`}</option>
              ${sshHostsList.map((h) => `<option value="ssh:${esc(h.id)}" ${s.fallback_ssh_host === h.id && s.fallback_provider !== "autodl" ? "selected" : ""}>${isEn() ? `After ${s.fallback_after_attempts || 5}× 503 -> SSH:${esc(h.id)}` : `连续 ${s.fallback_after_attempts || 5} 轮 503 转 SSH:${esc(h.id)}`}</option>`).join("")}
            </select>
          </div>
        </div>

        <div class="grid-2">
          <div>
            <label class="form-label">${esc(t("compute.syncLabel", "同步间隔 (分钟)"))}</label>
            <input type="number" class="form-control mono" value="${s.sync_interval_minutes}" min="1" max="180"
              onchange="saveSettings({ sync_interval_minutes: Number(this.value) })" />
          </div>
          <div style="display:flex;flex-direction:column;justify-content:flex-end">
            <label class="m3-check-field">
              <span>${esc(t("compute.blockExec", "拦截高危命令"))}</span>
              <input type="checkbox" ${s.mcp_block_dangerous_exec !== false ? "checked" : ""} onchange="saveSettings({ mcp_block_dangerous_exec: this.checked })" style="width:16px;height:16px;accent-color:var(--md-primary)" />
            </label>
          </div>
        </div>
      </div>

      <div class="m3-card" style="display:flex;flex-direction:column;gap:14px">
        <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px">
          <h3 class="card-title">${esc(t("compute.trendTitle", "近 7 日消耗"))} (${isCnyLedger ? "CNY ¥" : "Colab CU"})</h3>
          <div class="filter-row">
            <button type="button" class="filter-chip ${!isCnyLedger ? "active" : ""}" style="height:26px;padding:0 10px"
              onclick="state.ledgerTab='cu'; renderCurrentView()">CU (${Number(state.ledger?.total_7d || 0).toFixed(2)})</button>
            <button type="button" class="filter-chip ${isCnyLedger ? "active" : ""}" style="height:26px;padding:0 10px"
              onclick="state.ledgerTab='cny'; renderCurrentView()">CNY (¥${Number(state.ledger?.total_7d_cny || 0).toFixed(2)})</button>
          </div>
        </div>
        <div class="chart-bars">
          ${weekly.map((d) => {
            const val = Number((isCnyLedger ? d.cny : d.cu) || 0);
            const pct = Math.max(4, Math.round((val / maxTrend) * 100));
            return `
              <div class="chart-col">
                <span class="mono" style="color:${d.is_today ? "var(--md-primary)" : "var(--md-ink-muted)"};font-weight:${d.is_today ? 600 : 400}">${isCnyLedger ? "¥" + val.toFixed(1) : val.toFixed(1)}</span>
                <div class="chart-bar ${d.is_today ? "today" : ""}" style="height:${val > 0 ? pct : 4}%"></div>
                <span style="color:var(--md-ink-secondary)">${esc(locDay(d.day_label))}</span>
              </div>
            `;
          }).join("")}
        </div>
        ${recent.length > 0 ? `
          <div style="font-size:12px;color:var(--md-ink-muted)">
            ${esc(t("compute.recentLabel", "最近记录："))}${recent.slice(0, 3).map((r) => {
              const unitStr = r.currency === "CNY" ? `¥${Number(r.amount || 0).toFixed(2)}` : `${r.cu_spent} CU`;
              return `${esc(r.ts)} ${esc(locProfileTitle(r.profile_name))} (${esc(r.accelerator)}) ${unitStr}`;
            }).join(" · ")}
          </div>
        ` : `<div style="font-size:12px;color:var(--md-ink-muted)">${esc(t("compute.recentEmpty", "SSH 节点不计云费用；停机后的真实消费将记录至此。"))}</div>`}
      </div>
    </div>
  `;
}
