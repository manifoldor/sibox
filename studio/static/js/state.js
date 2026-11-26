/* Sibox Studio Shared State, API Client, Formatting & Localization Helpers */

export const state = {
  view: "workbench",
  providerId: "colab",
  providers: [],
  accelerators: [],
  autodlAccelerators: [],
  autodlConfigured: false,
  autodlTestResult: null,
  secretsStatus: null,
  sshAccelerators: [],
  sshHostsProbed: [],
  profiles: [],
  status: null,
  jobsData: { jobs: [], stats: { running: 0, queued: 0, done: 0, estimated_saved_cu: 0 } },
  artifacts: [],
  artifactSummary: { count: 0, total_bytes: 0, total_human: "0 B", all_tags: [] },
  artifactQuery: "",
  artifactTag: "",
  ledger: { weekly: [], total_7d: 0, total_7d_cny: 0, recent: [] },
  settings: null,
  mcpConfig: null,
  logs: [],
  profileFilter: "全部",
  searchQuery: "",
  artifactFilter: "all",
  selectedArtifactId: null,
  concatQueue: [],
  logFilter: "ALL",
  catalogTab: "colab",
  ledgerTab: "cu",
  onboarding: null,
  onboardingStep: 1,
  colabAuth: null,
  colabOAuthFlow: null,
  colabLogoutConfirm: null,
  colabBusy: "",
  yamlModalTab: "yaml",
  yamlModalData: null,
  uiLanguage: "zh",
  drawerProfileId: "comfyui",
  drawerProviderId: "colab",
  drawerMode: "interactive",
  drawerGpuId: "G4",
  drawerAutoGrab: true,
  drawerIntervalSec: 60,
  drawerMaxAttempts: 60,
  drawerHfToken: "",
  drawerMountDrive: false,
  drawerInputLocalPath: "",
  drawerSmoke: false,
  drawerParams: {},
  drawerBatchAutoStop: true,
  drawerConflictStrategy: "replace",
  drawerTargetSessionId: "",
  stopModalSessionId: null,
};

let toastTimer = null;

export function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export async function api(path, opts = {}) {
  const isForm = opts.body instanceof FormData;
  const headers = isForm ? { ...(opts.headers || {}) } : { "Content-Type": "application/json", ...(opts.headers || {}) };
  const res = await fetch(path, { headers, ...opts });
  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    throw new Error((body && body.detail) || `HTTP ${res.status}`);
  }
  return body;
}

export function showToast(msg) {
  const el = document.getElementById("snackbar");
  const txt = document.getElementById("snackbar-text");
  if (!el || !txt) return;
  txt.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3400);
}

export function copyText(text, label = "") {
  navigator.clipboard?.writeText(text).catch(() => {});
  showToast(isEn() ? `Copied${label ? " " + label : ""}: ${text}` : `已复制${label ? " " + label : ""}：${text}`);
}

export function fmtDuration(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const h = String(Math.floor(s / 3600)).padStart(2, "0");
  const m = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  const r = String(s % 60).padStart(2, "0");
  return `${h}:${m}:${r}`;
}

export function getProfile(id) {
  return state.profiles.find((p) => p.id === id) || state.profiles[0] || null;
}

export function getAccelerator(id, providerId = null) {
  const pid = providerId || state.status?.provider_id || state.providerId;
  if (pid === "ssh_host") {
    return state.sshAccelerators.find((a) => a.id === id) || {
      id: id || "SSH",
      name: `${id || "SSH"} · ${isEn() ? "SSH Node" : "自建节点"}`,
      kind: "GPU",
      vram: isEn() ? "Persistent GPU" : "常驻显卡",
      rate_cu_hr: 0.0,
      rate_cny_hr: 0.0,
      currency: "SSH",
    };
  }
  if (pid === "autodl") {
    return state.autodlAccelerators.find((a) => a.id === id) || state.autodlAccelerators[2] || state.autodlAccelerators[0] || {
      id: id || "RTX-4090",
      name: id || "RTX 4090",
      kind: "GPU",
      vram: "24.0 GiB VRAM",
      rate_cu_hr: 0.0,
      rate_cny_hr: 2.18,
      currency: "CNY",
    };
  }
  return state.accelerators.find((a) => a.id === id) || state.accelerators[0] || null;
}

export function getProfileIcon(icon, color) {
  const c = `width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="${esc(color)}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"`;
  switch (icon) {
    case "video":
      return `<svg ${c}><rect width="14" height="12" x="2" y="6" rx="2"/><path d="m16 10 5-3v10l-5-3Z"/></svg>`;
    case "cpu":
      return `<svg ${c}><rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/><path d="M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2"/></svg>`;
    case "sliders":
      return `<svg ${c}><line x1="4" x2="4" y1="21" y2="14"/><line x1="4" x2="4" y1="10" y2="3"/><line x1="12" x2="12" y1="21" y2="12"/><line x1="12" x2="12" y1="8" y2="3"/><line x1="20" x2="20" y1="21" y2="16"/><line x1="20" x2="20" y1="12" y2="3"/><line x1="2" x2="6" y1="14" y2="14"/><line x1="10" x2="14" y1="8" y2="8"/><line x1="18" x2="22" y1="16" y2="16"/></svg>`;
    case "bot":
      return `<svg ${c}><path d="M12 8V4H8"/><rect width="16" height="12" x="4" y="8" rx="2"/><path d="M2 14h2M20 14h2M15 13v2M9 13v2"/></svg>`;
    case "terminal":
      return `<svg ${c}><polyline points="4 17 10 11 4 5"/><line x1="12" x2="20" y1="19" y2="19"/></svg>`;
    case "audio":
      return `<svg ${c}><path d="M2 10v3M6 6v11M10 3v18M14 8v7M18 5v13M22 10v3"/></svg>`;
    case "cube":
    default:
      return `<svg ${c}><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5M12 22V12"/></svg>`;
  }
}

export function t(key, fallback) {
  return window.SiboxI18n ? window.SiboxI18n.t(key, fallback) : (fallback || key);
}

export function isEn() {
  return Boolean(window.SiboxI18n && window.SiboxI18n.isEn && window.SiboxI18n.isEn());
}

export function locProvider(p) {
  return window.SiboxI18n ? window.SiboxI18n.localizeProvider(p) : {
    name: p?.name || "",
    subtitle: p?.subtitle || "",
    description: p?.description || "",
  };
}

export function locProfile(p) {
  return window.SiboxI18n ? window.SiboxI18n.localizeProfile(p) : {
    name: p?.name || "",
    summary: p?.summary || "",
    category_badge: p?.category_badge || "",
    modes: p?.modes || [],
  };
}

export function locProfileTitle(rawName) {
  return window.SiboxI18n?.localizeProfileTitle ? window.SiboxI18n.localizeProfileTitle(rawName) : (rawName || "");
}

export function locModality(typeKey, fallback) {
  return window.SiboxI18n ? window.SiboxI18n.localizeModality(typeKey, fallback) : (fallback || typeKey || "");
}

export function locPortLabel(label) {
  return window.SiboxI18n ? window.SiboxI18n.localizePortLabel(label) : (label || "");
}

export function locBadge(badge) {
  return window.SiboxI18n?.localizeBadge ? window.SiboxI18n.localizeBadge(badge) : (badge || "");
}

export function locDay(dayLabel) {
  return window.SiboxI18n?.localizeDayLabel ? window.SiboxI18n.localizeDayLabel(dayLabel) : (dayLabel || "");
}

export function locTcLabel(key, label) {
  return window.SiboxI18n?.localizeToolchainLabel ? window.SiboxI18n.localizeToolchainLabel(key, label) : (label || "");
}

export function locParam(f) {
  return window.SiboxI18n?.localizeParam ? window.SiboxI18n.localizeParam(f) : { label: f.label, options: f.options || [] };
}

export function artifactsQueryUrl() {
  const qs = new URLSearchParams();
  qs.set("modality", state.artifactFilter || "all");
  if (state.artifactQuery.trim()) qs.set("q", state.artifactQuery.trim());
  if (state.artifactTag.trim()) qs.set("tag", state.artifactTag.trim());
  return `/api/artifacts?${qs.toString()}`;
}
