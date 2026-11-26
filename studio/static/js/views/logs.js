/* Sibox Logs, Toolchain & MCP Integrations View */
import { esc, isEn, locTcLabel, state, t } from "../state.js";
import { renderLogRowsHtml } from "./workbench.js";

export function renderLogs() {
  const tc = state.status?.toolchain || {};
  const paths = state.status?.storage_paths || {};
  const checks = [
    { key: "colab", ...(tc.colab || { ok: false, label: "colab CLI" }) },
    { key: "autodl", ...(tc.autodl || { ok: false, label: "AutoDL Token" }) },
    { key: "keychain", ...(tc.keychain || { ok: true, label: "macOS Keychain" }) },
    { key: "sqlite", ...(tc.sqlite || { ok: true, label: "SQLite WAL" }) },
    { key: "ssh_key", ...(tc.ssh_key || { ok: false, label: isEn() ? "SSH Key" : "SSH 密钥" }) },
    { key: "rsync", ...(tc.rsync || { ok: false, label: "rsync" }) },
    { key: "sibox_mcp", ...(tc.sibox_mcp || { ok: false, label: "sibox-mcp" }) },
    { key: "menubar", ...(tc.menubar || { ok: false, label: "SiboxBar" }) },
  ];
  const tags = ["ALL", "SIBOX", "GRAB", "TUNNEL", "SYNC", "SSH", "JOB", "GUARD", "EXEC", "ERROR"];
  const mcpInfo = state.mcpConfig || { registered: false, command: "", snippet: "", tools: [], clients: [] };
  const clients = state.onboarding?.mcp_clients || mcpInfo.clients || [];
  const autostart = state.onboarding?.autostart || { enabled: false, plist_path: "~/Library/LaunchAgents/dev.sibox.studio.plist" };

  return `
    <div class="page-head">
      <div>
        <h1 class="page-title">${esc(t("logs.title", "日志与诊断"))}</h1>
        <p class="page-sub">${esc(t("logs.subtitle", "检查工具链、配置 MCP 客户端、管理开机自启与导出脱敏日志。"))}</p>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:8px">
        <button type="button" class="pill-btn pill-sm pill-white" onclick="openOnboardingWizard(1)">${esc(t("logs.wizardBtn", "配置向导"))}</button>
        <button type="button" class="pill-btn pill-sm pill-white" onclick="downloadDiagnostics()">${esc(t("logs.diagBtn", "导出诊断包"))}</button>
        <button type="button" class="pill-btn pill-sm pill-tonal" onclick="launchMenubarApp()">${esc(t("logs.menubarBtn", "启动菜单栏"))}</button>
      </div>
    </div>

    <div class="grid-auto">
      ${checks.map((c) => `
        <div class="m3-card" style="padding:12px">
          <div style="display:flex;align-items:center;gap:6px;font-size:12px;font-weight:600">
            <span class="dot ${c.ok ? "dot-green" : "dot-amber"}"></span>
            <span class="trunc">${esc(locTcLabel(c.key, c.label))}</span>
          </div>
          <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${c.ok ? esc(t("logs.ready", "就绪")) : (c.installed ? esc(t("logs.needLogin", "待授权")) : esc(t("logs.needSetup", "待配置")))}</div>
        </div>
      `).join("")}
    </div>

    <div class="m3-card grid-3" style="padding:14px 16px">
      <div style="min-width:0">
        <div class="stat-k">${esc(t("logs.dataDir", "数据目录"))}</div>
        <div class="mono trunc" style="font-size:12px;margin-top:4px" title="${esc(paths.data_dir || "--")}">${esc(paths.data_dir || "--")}</div>
      </div>
      <div style="min-width:0">
        <div class="stat-k">${esc(t("logs.logsDir", "日志目录"))}</div>
        <div class="mono trunc" style="font-size:12px;margin-top:4px" title="${esc(paths.logs_dir || "--")}">${esc(paths.logs_dir || "--")}</div>
      </div>
      <div style="min-width:0">
        <div class="stat-k">${esc(t("logs.artifactsDir", "产物目录"))}</div>
        <div class="mono trunc" style="font-size:12px;margin-top:4px" title="${esc(paths.artifacts_dir || "--")}">${esc(paths.artifacts_dir || "--")}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="m3-card" style="display:flex;flex-direction:column;gap:12px">
        <div class="kv-row">
          <strong class="card-title">${esc(t("logs.mcpTitle", "MCP 客户端接入"))}</strong>
          <span class="chip ${mcpInfo.registered ? "chip-success" : "chip-warning"}">${(mcpInfo.tools || []).length} ${esc(t("logs.mcpTools", "个工具"))}</span>
        </div>
        <p class="page-sub" style="margin:0">${esc(t("logs.mcpDesc", "安全合并写入客户端配置，保留已有服务并自动生成 .bak 备份。"))}</p>
        <div style="border-top:1px solid var(--md-outline);padding-top:6px">
          ${clients.map((cl) => `
            <div class="m3-hover-row" style="cursor:default;padding:10px 6px">
              <div style="min-width:0">
                <div style="display:flex;align-items:center;gap:6px;font-size:13px;font-weight:500">
                  <span>${esc(cl.name)}</span>
                  <span class="chip ${cl.registered ? "chip-success" : "chip-muted"}" style="padding:1px 7px">${cl.registered ? esc(t("logs.registered", "已注册 ✓")) : esc(t("logs.unregistered", "未注册"))}</span>
                </div>
                <div class="mono trunc" style="font-size:12px;color:var(--md-ink-muted);margin-top:2px">${esc(cl.path)}</div>
              </div>
              <button type="button" class="pill-btn pill-xs ${cl.registered ? "pill-ghost" : "pill-tonal"}" style="flex-shrink:0"
                data-action="install-mcp" data-client="${esc(cl.id)}" data-wizard="0">${cl.registered ? esc(t("logs.update", "更新")) : esc(t("logs.register", "一键接入"))}</button>
            </div>
          `).join("")}
        </div>
        <div style="display:flex;gap:8px;margin-top:auto">
          <button type="button" class="pill-btn pill-sm pill-soft-white" data-action="copy-mcp-snippet">${esc(t("logs.copyJson", "复制 JSON 配置"))}</button>
          <button type="button" class="pill-btn pill-sm pill-tonal" onclick="launchMenubarApp()">${esc(t("logs.menubarBtn", "启动菜单栏"))}</button>
        </div>
      </div>

      <div style="display:flex;flex-direction:column;gap:14px">
        <div class="m3-card" style="display:flex;flex-direction:column;gap:10px">
          <div class="kv-row">
            <strong class="card-title">${esc(t("logs.autostartTitle", "登录自启"))}</strong>
            <button type="button" class="chip ${autostart.enabled ? "chip-success" : "chip-muted"}" style="border:none;cursor:pointer"
              onclick="toggleAutostartNow(${!autostart.enabled})">
              ${autostart.enabled ? esc(t("logs.enabled", "已开启 ✓")) : esc(t("logs.clickEnable", "开启"))}
            </button>
          </div>
          <div class="mono trunc" style="font-size:12px;color:var(--md-ink-muted)">${esc(autostart.plist_path || "")}</div>
        </div>

        <div class="m3-card" style="display:flex;flex-direction:column;gap:8px">
          <strong class="card-title">${esc(t("logs.endpointsTitle", "本地接入端点"))}</strong>
          ${(() => {
            let comfyPort = 8188;
            let llmPort = 8000;
            (state.status?.sessions || []).forEach((s) => {
              (s.port_bindings || []).forEach((b) => {
                if (Number(b.remote) === 8188 && (b.profile_id === "comfyui" || s.profile_id === "comfyui")) {
                  comfyPort = Number(b.local) || 8188;
                }
                if (Number(b.remote) === 8000 && (b.profile_id === "llm-serve" || s.profile_id === "llm-serve")) {
                  llmPort = Number(b.local) || 8000;
                }
              });
            });
            return [
              { k: "ComfyUI MCP", v: `COMFYUI_URL=http://127.0.0.1:${comfyPort}` },
              { k: "OpenAI API", v: `OPENAI_BASE_URL=http://127.0.0.1:${llmPort}/v1` },
              { k: "Remote-SSH", v: "ssh sibox-colab" },
            ];
          })().map((ep) => `
            <div class="m3-hover-row" style="cursor:default;padding:8px 6px">
              <div style="min-width:0">
                <div style="font-size:12px;color:var(--md-ink-muted)">${esc(ep.k)}</div>
                <div class="mono" style="font-size:12.5px;font-weight:500;word-break:break-all">${esc(ep.v)}</div>
              </div>
              <button type="button" class="pill-btn pill-xs pill-ghost" data-action="copy" data-value="${esc(ep.v)}" data-label="${esc(ep.k)}">${esc(t("wb.copy", "复制"))}</button>
            </div>
          `).join("")}
        </div>
      </div>
    </div>

    <div class="light-console">
      <div class="console-head">
        <div class="filter-row">
          ${tags.map((tag) => `
            <button type="button" class="filter-chip ${state.logFilter === tag ? "active" : ""}" style="height:28px;padding:0 12px"
              data-action="filter-logs" data-tag="${tag}">
              ${tag === "ALL" ? esc(t("logs.allLogs", "全部")) : tag}
            </button>
          `).join("")}
        </div>
        <button type="button" class="link-btn" onclick="clearLogs()">${esc(t("logs.clearLogs", "清空"))}</button>
      </div>
      <div class="console-body tall" id="live-log-rows">
        ${renderLogRowsHtml(200)}
      </div>
    </div>
  `;
}
