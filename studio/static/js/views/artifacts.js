/* Sibox Multimodal Artifacts View */
import { esc, getProfile, isEn, locModality, locProfile, state, t } from "../state.js";

export function renderArtifacts() {
  const filters = [
    { key: "all", label: t("artifacts.all", "全部") },
    { key: "video", label: t("artifacts.video", "视频") },
    { key: "image", label: t("artifacts.image", "图像") },
    { key: "audio", label: t("artifacts.audio", "音频") },
    { key: "3d", label: t("artifacts.3d", "3D 模型") },
    { key: "weights", label: t("artifacts.weights", "权重") },
    { key: "docs", label: t("artifacts.docs", "文档") },
  ];
  const vmActive = Boolean(state.status?.cloud?.vm_active);
  const summary = state.artifactSummary || { count: state.artifacts.length, total_human: "0 B", all_tags: [] };
  const allTags = summary.all_tags || [];

  return `
    <div class="page-head">
      <div>
        <h1 class="page-title">${esc(t("artifacts.title", "产物库"))}</h1>
        <p class="page-sub">${esc(t("artifacts.subtitle", "管理同步产物、离线 3D 预览、视频接力与实验元数据。"))}</p>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:8px">
        <button type="button" class="pill-btn pill-sm pill-white" onclick="openUploadModal()">${esc(t("artifacts.upload", "上传素材"))}</button>
        <button type="button" class="pill-btn pill-sm pill-white" onclick="openArtifactsFolder()">${esc(t("artifacts.openFolder", "打开目录"))}</button>
        <button type="button" class="pill-btn pill-sm pill-primary" onclick="triggerSyncNow()" ${vmActive ? "" : "disabled"}>${esc(t("artifacts.syncNow", "拉回产物"))}</button>
      </div>
    </div>

    <div style="display:flex;flex-direction:column;gap:12px">
      <div class="vault-toolbar">
        <div class="vault-search-box">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#5F6368" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
          <input id="artifacts-search" type="text" value="${esc(state.artifactQuery)}"
            placeholder="${esc(t("artifacts.searchPlaceholder", "搜索文件名、标签、Prompt 或备注…"))}"
            oninput="onArtifactSearchInput(this.value)" />
          ${state.artifactQuery ? `<button type="button" class="link-btn" onclick="state.artifactQuery=''; document.getElementById('artifacts-search').value=''; refreshArtifactsOnly()">${esc(t("artifacts.clear", "清空"))}</button>` : ""}
        </div>
        <div style="display:flex;align-items:center;gap:8px;font-size:12px">
          <span class="chip chip-muted mono">${summary.count || 0} ${isEn() ? "items" : "个产物"} · ${esc(summary.total_human || "0 B")}</span>
          ${state.artifactTag ? `<button type="button" class="chip chip-blue" style="border:none;cursor:pointer" data-action="clear-artifact-tag">#${esc(state.artifactTag)} ✕</button>` : ""}
        </div>
      </div>

      <div class="filter-row">
        ${filters.map((f) => `
          <button type="button" class="filter-chip ${state.artifactFilter === f.key ? "active" : ""}"
            data-action="filter-modality" data-modality="${esc(f.key)}">
            ${esc(f.label)}
          </button>
        `).join("")}
      </div>

      ${allTags.length > 0 ? `
        <div class="filter-row">
          <span style="font-size:12px;color:var(--md-ink-muted)">${esc(t("artifacts.tagFilter", "标签："))}</span>
          ${allTags.map((tg) => `
            <button type="button" class="filter-chip ${state.artifactTag === tg ? "active" : ""}" style="height:28px;padding:0 10px"
              data-action="filter-tag" data-tag="${esc(tg)}">
              #${esc(tg)}
            </button>
          `).join("")}
        </div>
      ` : ""}
    </div>

    <div id="artifacts-content">${renderArtifactsContentHtml()}</div>
  `;
}

export function renderArtifactsContentHtml() {
  const current = state.artifacts.find((a) => a.id === state.selectedArtifactId) || state.artifacts[0] || null;
  if (state.artifacts.length === 0) {
    return `
      <div class="m3-card-subtle" style="text-align:center;padding:48px 24px">
        <div style="font-size:16px;font-weight:600;color:var(--md-ink)">${(state.artifactQuery || state.artifactTag) ? esc(t("artifacts.emptyFiltered", "未找到匹配的产物")) : esc(t("artifacts.emptyTitle", "产物库为空"))}</div>
        <p class="page-sub" style="margin:8px auto 18px auto;max-width:520px">${esc(t("artifacts.emptyDesc", "通过 rsync 同步后，视频、图像、音频、3D 模型与权重将自动归档于此。"))}</p>
        <div style="display:inline-flex;gap:10px">
          <button type="button" class="pill-btn pill-white" onclick="openUploadModal()">${esc(t("artifacts.upload", "上传素材"))}</button>
          <button type="button" class="pill-btn pill-primary" onclick="navigate('profiles')">${esc(t("artifacts.browseProfiles", "浏览场景"))}</button>
        </div>
      </div>
    `;
  }

  const curProf = current ? locProfile(getProfile(current.profile_id) || { id: current.profile_id, name: current.profile_name }) : null;
  const curType = current ? locModality(current.type_key, current.type_label) : "";

  return `
    <div class="artifacts-split">
      <div class="grid-2" style="align-content:start">
        ${state.artifacts.map((a) => {
          const selected = current && a.id === current.id;
          const lp = locProfile(getProfile(a.profile_id) || { id: a.profile_id, name: a.profile_name });
          const tLabel = locModality(a.type_key, a.type_label);
          const chipCls = a.type_key === "3d" ? "chip-tpu" : a.type_key === "audio" ? "chip-danger" : a.type_key === "weights" ? "chip-warning" : "chip-blue";
          return `
            <div class="m3-card m3-card-hover ${selected ? "m3-card-selected" : ""}" style="cursor:pointer;display:flex;flex-direction:column;gap:10px"
              data-action="select-artifact" data-id="${esc(a.id)}">
              <div class="kv-row">
                <span class="chip ${chipCls}">${esc(tLabel)}</span>
                <span class="mono" style="color:var(--md-ink-muted)">${esc(a.size_human)}</span>
              </div>
              <div>
                <div style="font-size:13px;font-weight:500" class="trunc" title="${esc(a.name)}">${esc(a.name)}</div>
                <div style="font-size:12px;color:var(--md-ink-muted);margin-top:2px">${esc(lp.name || a.profile_name)} · ${esc(a.time_str)}</div>
              </div>
              ${(a.tags || []).length > 0 ? `
                <div style="display:flex;flex-wrap:wrap;gap:4px">
                  ${a.tags.slice(0, 4).map((tg) => `<span class="chip chip-blue" style="padding:1px 7px;font-size:11px">#${esc(tg)}</span>`).join("")}
                </div>
              ` : ""}
              <div class="trunc" style="font-size:12px;color:var(--md-ink-secondary)">${esc(a.prompt || a.meta)}</div>
            </div>
          `;
        }).join("")}
      </div>

      ${current ? `
        <aside class="m3-card inspector-sticky" style="display:flex;flex-direction:column;gap:16px">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
            <div style="min-width:0">
              <div style="font-size:12px;font-weight:500;color:var(--md-primary)">${esc(t("artifacts.inspector", "详情"))} · ${esc(curType)}</div>
              <h2 style="margin:2px 0 0 0;font-size:16px;font-weight:500;word-break:break-all">${esc(current.name)}</h2>
            </div>
            <span class="chip chip-muted mono">${esc(current.size_human)}</span>
          </div>

          <div class="media-preview-box">${renderMediaPreview(current)}</div>

          <div style="border-top:1px solid var(--md-outline);padding-top:14px;display:flex;flex-direction:column;gap:8px">
            <div class="kv-row"><span style="color:var(--md-ink-muted)">${esc(t("artifacts.source", "来源场景"))}</span><span style="font-weight:500">${esc(curProf?.name || current.profile_name)}</span></div>
            <div class="kv-row"><span style="color:var(--md-ink-muted)">${esc(t("artifacts.assetInfo", "规格"))}</span><span>${esc(current.meta)}</span></div>
            <div>
              <div style="font-size:12px;color:var(--md-ink-muted);margin-bottom:4px">${esc(t("artifacts.localPath", "本地路径"))}</div>
              <div class="mono" style="font-size:12px;background:var(--md-surface);padding:8px 10px;border-radius:10px;word-break:break-all">${esc(current.local_path)}</div>
            </div>
          </div>

          <div style="border-top:1px solid var(--md-outline);padding-top:14px;display:flex;flex-direction:column;gap:8px">
            <div class="kv-row">
              <span style="font-size:13px;font-weight:500">${esc(t("artifacts.metaTitle", "实验元数据"))}</span>
              ${current.seed ? `<span class="chip chip-muted mono">Seed: ${esc(current.seed)}</span>` : ""}
            </div>
            <input id="meta-tags-input" type="text" class="form-control mono" value="${esc((current.tags || []).join(", "))}" placeholder="${esc(t("artifacts.tagsPlaceholder", "标签 (逗号分隔，如: lora, 3dgs)"))}" />
            <input id="meta-prompt-input" type="text" class="form-control" value="${esc(current.prompt || "")}" placeholder="${esc(t("artifacts.promptPlaceholder", "Prompt / 参数摘要"))}" />
            <div class="grid-2" style="gap:8px">
              <input id="meta-seed-input" type="text" class="form-control mono" value="${esc(current.seed || "")}" placeholder="${esc(t("artifacts.seedPlaceholder", "Seed / Step"))}" />
              <input id="meta-notes-input" type="text" class="form-control" value="${esc(current.notes || "")}" placeholder="${esc(t("artifacts.notesPlaceholder", "备注"))}" />
            </div>
            <button type="button" class="pill-btn pill-xs pill-tonal" style="align-self:flex-end" data-action="save-artifact-meta" data-path="${esc(current.rel_path)}">${esc(t("artifacts.saveMeta", "保存"))}</button>
          </div>

          <div style="border-top:1px solid var(--md-outline);padding-top:14px">
            ${renderArtifactActions(current)}
          </div>
        </aside>
      ` : ""}
    </div>
  `;
}

export function renderMediaPreview(a) {
  if (a.type_key === "video") {
    return `<video controls preload="metadata" src="${esc(a.media_url)}"></video>`;
  }
  if (a.type_key === "image") {
    return `<img src="${esc(a.media_url)}" alt="${esc(a.name)}" />`;
  }
  if (a.type_key === "audio") {
    return `
      <div style="padding:12px 8px">
        <div style="font-size:12px;font-weight:500;color:var(--md-ink-secondary)">${esc(t("artifacts.audioPreview", "音频试听"))} · ${esc(a.name)}</div>
        <audio controls src="${esc(a.media_url)}"></audio>
      </div>
    `;
  }
  if (a.type_key === "3d") {
    return `
      <div id="viewer-3d-canvas" style="min-height:220px"></div>
      <div style="font-size:11px;color:var(--md-ink-muted);margin-top:6px">${esc(t("artifacts.3dHint", "拖拽旋转 · 滚轮缩放"))}</div>
    `;
  }
  return `<div style="padding:18px;text-align:center;font-size:12px;color:var(--md-ink-muted)">${esc(t("artifacts.binaryHint", "二进制权重 / 数据文件"))} (${esc(a.size_human)})</div>`;
}

export function renderArtifactActions(a) {
  const btns = [];
  if (a.type_key === "video") {
    btns.push(`<button type="button" class="pill-btn pill-sm pill-primary" data-action="relay-last-frame" data-path="${esc(a.rel_path)}">${esc(t("artifacts.relayLastFrame", "提取尾帧"))}</button>`);
    btns.push(`<button type="button" class="pill-btn pill-sm pill-tonal" data-action="relay-add-concat" data-path="${esc(a.rel_path)}">${esc(t("artifacts.relayAddConcat", "加入拼接"))} (${state.concatQueue.length})</button>`);
    btns.push(`<button type="button" class="pill-btn pill-sm pill-white" data-action="relay-upscale" data-path="${esc(a.rel_path)}">${esc(t("artifacts.relayUpscale", "2× 超分"))}</button>`);
    if (state.concatQueue.length >= 2) {
      btns.push(`<button type="button" class="pill-btn pill-sm pill-neutral" onclick="runConcatQueue()">${esc(t("artifacts.relayRunConcat", "执行拼接"))} (${state.concatQueue.length})</button>`);
    }
  } else {
    btns.push(`<a href="${esc(a.media_url)}" download="${esc(a.name)}" class="pill-btn pill-sm pill-primary" style="text-decoration:none">${esc(t("artifacts.download", "下载"))}</a>`);
  }
  btns.push(`<button type="button" class="pill-btn pill-sm pill-white" onclick="openArtifactsFolder()">${esc(t("artifacts.revealFinder", "打开所在目录"))}</button>`);
  btns.push(`<button type="button" class="pill-btn pill-sm pill-danger-soft" data-action="delete-artifact" data-path="${esc(a.rel_path)}">${esc(t("artifacts.deleteBtn", "删除"))}</button>`);
  return `<div><div class="stat-k" style="margin-bottom:8px">${esc(t("artifacts.postActions", "后处理"))}</div><div style="display:flex;flex-wrap:wrap;gap:8px">${btns.join("")}</div></div>`;
}
