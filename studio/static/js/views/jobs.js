/* Sibox Batch Jobs View */
import { esc, getAccelerator, getProfile, locProfile, state, t } from "../state.js";

export function renderJobs() {
  const jobs = state.jobsData.jobs || [];
  const stats = state.jobsData.stats || { running: 0, queued: 0, done: 0, estimated_saved_cu: 0 };

  return `
    <div class="page-head">
      <div>
        <h1 class="page-title">${esc(t("jobs.title", "批处理队列"))}</h1>
        <p class="page-sub">${esc(t("jobs.subtitle", "自动完成开机、上传素材、运行脚本、同步产物与安全停机。"))}</p>
      </div>
      <button type="button" class="pill-btn pill-primary" onclick="openLaunchDrawer('llm-finetune', 'batch')">${esc(t("jobs.submit", "+ 提交作业"))}</button>
    </div>

    <section class="kpi-strip">
      <div class="kpi-cell">
        <div class="stat-k">${esc(t("jobs.running", "运行中"))}</div>
        <div class="kpi-value mono" style="color:var(--md-primary)">${stats.running}</div>
        <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${esc(t("jobs.runningHint", "独占串行执行"))}</div>
      </div>
      <div class="kpi-cell">
        <div class="stat-k">${esc(t("jobs.queued", "排队中"))}</div>
        <div class="kpi-value mono" style="color:var(--md-warning-ink)">${stats.queued}</div>
        <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${esc(t("jobs.queuedHint", "503 自动重抢"))}</div>
      </div>
      <div class="kpi-cell">
        <div class="stat-k">${esc(t("jobs.done", "已完成"))}</div>
        <div class="kpi-value mono" style="color:var(--md-success-ink)">${stats.done}</div>
        <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${esc(t("jobs.doneHint", "已归档至本地"))}</div>
      </div>
      <div class="kpi-cell">
        <div class="stat-k">${esc(t("jobs.saved", "估算节省"))}</div>
        <div class="kpi-value mono" style="color:var(--md-success-ink)">~${stats.estimated_saved_cu} CU</div>
        <div style="font-size:12px;color:var(--md-ink-muted);margin-top:4px">${esc(t("jobs.savedHint", "避免空转计费"))}</div>
      </div>
    </section>

    <div class="m3-table-wrap">
      <table class="m3-table">
        <thead>
          <tr>
            <th>${esc(t("jobs.thId", "作业 / 场景"))}</th>
            <th>${esc(t("jobs.thBackend", "后端 / 规格"))}</th>
            <th style="width:210px">${esc(t("jobs.thProgress", "进度"))}</th>
            <th>${esc(t("jobs.thSync", "同步状态"))}</th>
            <th>${esc(t("jobs.thPolicy", "停机策略"))}</th>
            <th style="text-align:right">${esc(t("jobs.thCost", "花费"))}</th>
            <th style="text-align:right">${esc(t("jobs.thActions", "操作"))}</th>
          </tr>
        </thead>
        <tbody>
          ${jobs.length === 0 ? `
            <tr>
              <td colspan="7" style="text-align:center;padding:36px 16px;color:var(--md-ink-muted)">
                ${esc(t("jobs.empty", "暂无批处理作业。点击右上角「+ 提交作业」开始。"))}
              </td>
            </tr>
          ` : jobs.map((j) => {
            const lp = locProfile(getProfile(j.profile_id) || { id: j.profile_id, name: j.profile_name });
            const isSsh = j.provider_id === "ssh_host";
            const isAuto = j.provider_id === "autodl";
            const accel = getAccelerator(j.accelerator, j.provider_id);
            const isTpu = !isSsh && !isAuto && accel?.kind === "TPU";
            const statusText = j.status === "done"
              ? `<span style="color:var(--md-success-ink);font-weight:600">✓ ${esc(j.stage_note)}</span>`
              : j.status === "failed" || j.status === "cancelled"
              ? `<span style="color:var(--md-danger-ink);font-weight:600">✕ ${esc(j.stage_note)}</span>`
              : j.status === "queued"
              ? `<span style="color:var(--md-warning-ink);font-weight:500">◷ ${esc(j.stage_note)}</span>`
              : `<span style="color:var(--md-primary);font-weight:600">● ${esc(j.stage_note)} (${j.progress}%)</span>`;
            const barClass = j.status === "done" ? "green" : j.status === "queued" ? "muted" : "";
            const badgeText = isSsh ? `SSH:${j.accelerator}` : (isAuto ? `AutoDL:${j.accelerator}` : j.accelerator);
            const costText = isSsh
              ? "0.00 (SSH)"
              : (isAuto ? `¥${Number(j.cost_amount || 0).toFixed(2)}` : `${Number(j.cost_amount ?? j.cu_cost ?? 0).toFixed(2)} CU`);
            const policyText = j.auto_stop
              ? (isSsh ? t("jobs.policyRelease", "跑完释放") : (isAuto ? t("jobs.policyPowerOff", "跑完关机") : t("jobs.policyStop", "跑完停机")))
              : t("jobs.policyKeep", "保持运行");
            return `
              <tr>
                <td>
                  <div class="mono" style="color:var(--md-ink-muted)">${esc(j.id)} · ${esc(j.created_at)}</div>
                  <div style="font-weight:600;color:var(--md-ink);margin-top:2px">${esc(lp.name || j.profile_name)}</div>
                </td>
                <td><span class="chip ${isTpu ? "chip-tpu" : (isSsh || isAuto ? "chip-blue" : "chip-muted")} mono">${esc(badgeText)}</span></td>
                <td>
                  <div style="margin-bottom:6px">${statusText}</div>
                  <div class="progress-track"><div class="progress-fill ${barClass}" style="width:${j.progress}%"></div></div>
                </td>
                <td style="color:var(--md-ink-secondary)">${esc(j.sync_note)}</td>
                <td><span class="chip ${j.auto_stop ? "chip-success" : "chip-muted"}">${esc(policyText)}</span></td>
                <td style="text-align:right" class="mono"><strong>${costText}</strong></td>
                <td style="text-align:right;white-space:nowrap">
                  ${["queued", "grabbing", "running"].includes(j.status)
                    ? `<button type="button" class="link-btn" style="color:var(--md-danger-ink)" data-action="cancel-job" data-id="${esc(j.id)}">${esc(t("jobs.abort", "中止"))}</button>`
                    : `<button type="button" class="link-btn" data-action="delete-job" data-id="${esc(j.id)}">${esc(t("jobs.remove", "移除"))}</button>`
                  }
                </td>
              </tr>
            `;
          }).join("")}
        </tbody>
      </table>
    </div>
  `;
}
