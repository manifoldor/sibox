/* Sibox Profiles View */
import { esc, getAccelerator, getProfileIcon, isEn, locProfile, state, t } from "../state.js";

export function renderProfiles() {
  const categories = [
    { key: "全部", label: t("prof.catAll", "全部") },
    { key: "视觉与3D", label: t("prof.catVision", "视觉与 3D") },
    { key: "大模型", label: t("prof.catLlm", "大模型") },
    { key: "具身与科研", label: t("prof.catRobotics", "具身与科研") },
    { key: "音频与开发", label: t("prof.catAudio", "音频与开发") },
  ];
  const q = state.searchQuery.trim().toLowerCase();
  const filtered = state.profiles.filter((p) => {
    const lp = locProfile(p);
    const matchCat = state.profileFilter === "全部" || p.category === state.profileFilter;
    const hay = `${p.name} ${lp.name} ${p.stack} ${p.summary} ${lp.summary} ${p.category_badge} ${(p.ports || []).map((x) => x.local + " " + x.label).join(" ")}`.toLowerCase();
    return matchCat && (!q || hay.includes(q));
  });

  const extSpanClass = filtered.length % 3 === 1 ? "span-2" : (filtered.length % 3 === 0 ? "span-full" : "");
  const runningProfileIds = new Set();
  (state.status?.sessions || []).forEach((s) => {
    if (s.profile_id) runningProfileIds.add(s.profile_id);
    (s.profile_ids || []).forEach((pid) => runningProfileIds.add(pid));
  });
  if (runningProfileIds.size === 0 && state.status?.cloud?.vm_active && state.status?.active_profile_id) {
    runningProfileIds.add(state.status.active_profile_id);
  }

  return `
    <div class="page-head">
      <div>
        <h1 class="page-title">${esc(t("nav.profiles", "场景库"))} · ${state.profiles.length} ${esc(t("profiles.titleSuffix", "个预设工作负载"))}</h1>
        <p class="page-sub">${esc(t("prof.subtitle", "支持 Google Colab、AutoDL 与 SSH 节点，声明式配置端口、依赖与算力规格。"))}</p>
      </div>
      <div class="filter-row">
        ${categories.map((c) => `
          <button type="button" class="filter-chip ${state.profileFilter === c.key ? "active" : ""}"
            data-action="filter-profile" data-cat="${esc(c.key)}">
            ${esc(c.label)}${c.key === "全部" ? ` (${state.profiles.length})` : ""}
          </button>
        `).join("")}
      </div>
    </div>

    <div class="grid-3">
      ${filtered.map((p) => {
        const lp = locProfile(p);
        const isCurrent = runningProfileIds.has(p.id);
        const recSpec = getAccelerator(p.recommended_gpu, "colab");
        const isTpu = recSpec && recSpec.kind === "TPU";
        return `
          <article class="m3-card m3-card-hover profile-card ${isCurrent ? "m3-card-selected" : ""}">
            <div>
              <div class="profile-card-head">
                <div class="profile-icon-box" style="background:${esc(p.accent_bg)}">
                  ${getProfileIcon(p.icon, p.accent_ink)}
                </div>
                <div style="display:flex;flex-wrap:wrap;gap:6px;justify-content:flex-end">
                  ${isCurrent ? `<span class="chip chip-success">${esc(t("prof.active", "运行中"))}</span>` : ""}
                  ${p.constraints_locked ? `<span class="chip chip-blue">${esc(t("prof.locked", "依赖已锁"))} (${p.constraints_count || 0})</span>` : ""}
                  <span class="chip ${isTpu ? "chip-tpu" : "chip-muted"}">${esc(t("prof.rec", "推荐"))} ${esc(p.recommended_gpu)}</span>
                </div>
              </div>
              <div style="margin-top:12px">
                <h3 class="profile-card-title">${esc(lp.name)}</h3>
                <div class="profile-card-stack">${esc(p.stack)}</div>
                <p class="profile-card-desc">${esc(lp.summary)}</p>
              </div>
            </div>

            <div class="profile-card-foot">
              <div style="display:flex;flex-wrap:wrap;gap:6px">
                ${(p.ports || []).slice(0, 3).map((pt) => `<span class="chip chip-muted mono" style="border-radius:8px;padding:2px 8px">:${pt.local}</span>`).join("")}
                ${(lp.modes || []).map((m) => `<span class="chip chip-muted">${esc(m)}</span>`).join("")}
              </div>
              <div style="font-size:12px;color:var(--md-ink-muted)" class="trunc">${esc(t("prof.compat", "支持"))}${isEn() ? ": " : "："}${esc((p.alt_gpus || []).join(" / "))} + SSH</div>
              <div style="display:flex;align-items:center;justify-content:flex-end;gap:8px">
                <button type="button" class="pill-btn pill-sm pill-ghost" data-action="view-profile-yaml" data-profile="${esc(p.id)}">YAML</button>
                <button type="button" class="pill-btn pill-sm pill-tonal" data-action="launch-profile" data-profile="${esc(p.id)}">${esc(t("prof.launchBtn", "启动"))}</button>
              </div>
            </div>
          </article>
        `;
      }).join("")}

      <article class="m3-card-dashed profile-card ${extSpanClass}">
        <div>
          <span class="chip chip-muted">${esc(t("prof.extBadge", "自定义"))}</span>
          <h3 class="profile-card-title" style="margin-top:10px">${esc(t("prof.extTitle", "自定义场景 (profiles/<name>/)"))}</h3>
          <p class="profile-card-desc">${esc(t("prof.extDesc", "放入 profile.yaml 与 bootstrap.sh，热重载接入隧道、队列与 MCP。"))}</p>
        </div>
        <div class="profile-card-foot" style="flex-direction:row;align-items:center;justify-content:space-between">
          <span class="mono" style="font-size:12px;color:var(--md-ink-muted)">PDF OCR · JAX TPU · MCP</span>
          <div style="display:flex;gap:8px">
            <button type="button" class="pill-btn pill-sm pill-white" onclick="reloadProfiles()">${esc(t("prof.reload", "热重载"))}</button>
            <button type="button" class="pill-btn pill-sm pill-tonal" data-action="view-profile-yaml" data-profile="robotics-sim">${esc(t("prof.viewSpec", "查看规范"))}</button>
          </div>
        </div>
      </article>
    </div>
  `;
}
