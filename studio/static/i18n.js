/* Sibox Studio Bilingual i18n Dictionary (zh / en) */
(function () {
  "use strict";

  const PROFILE_I18N = {
    comfyui: {
      zh: {
        name: "ComfyUI 工作流",
        summary: "视频与图像生成工作流，支持 MCP 桥接与本地尾帧/拼接/超分。",
        category_badge: "视频 / 图像",
        modes: ["交互界面", "批处理"],
      },
      en: {
        name: "ComfyUI",
        summary: "Video & image generation with MCP bridge and local relay tools.",
        category_badge: "Video & Image",
        modes: ["Interactive", "Batch"],
      },
    },
    "llm-serve": {
      zh: {
        name: "大模型推理",
        summary: "部署 vLLM / SGLang，提供本地 OpenAI 兼容 /v1 接口与 WebUI。",
        category_badge: "OpenAI API",
        modes: ["交互 API", "压测"],
      },
      en: {
        name: "LLM Serving",
        summary: "Deploy vLLM / SGLang with local OpenAI /v1 API and WebUI.",
        category_badge: "OpenAI API",
        modes: ["API Server", "Benchmark"],
      },
    },
    "llm-finetune": {
      zh: {
        name: "模型微调",
        summary: "可视化 SFT / DPO / LoRA 训练，定时增量同步 Checkpoint。",
        category_badge: "训练 / 对齐",
        modes: ["交互微调", "批处理"],
      },
      en: {
        name: "Fine-tuning",
        summary: "SFT / DPO / LoRA training with scheduled checkpoint sync.",
        category_badge: "Training",
        modes: ["Interactive", "Batch"],
      },
    },
    "robotics-sim": {
      zh: {
        name: "机器人仿真",
        summary: "GPU / TPU 并行物理仿真与 RL 训练，本地浏览器实时预览 3D。",
        category_badge: "具身智能 / RL",
        modes: ["3D 调试", "RL 批处理"],
      },
      en: {
        name: "Robotics Sim",
        summary: "Parallel GPU / TPU physics & RL with live browser 3D view.",
        category_badge: "Robotics & RL",
        modes: ["3D Debug", "RL Batch"],
      },
    },
    "remote-dev": {
      zh: {
        name: "远程开发",
        summary: "一键接入 Cursor / VS Code Remote-SSH 与 JupyterLab 开发环境。",
        category_badge: "IDE / 沙盒",
        modes: ["交互开发"],
      },
      en: {
        name: "Remote Dev",
        summary: "One-click Cursor / VS Code Remote-SSH and JupyterLab sandbox.",
        category_badge: "IDE Sandbox",
        modes: ["Interactive"],
      },
    },
    "audio-studio": {
      zh: {
        name: "音频工坊",
        summary: "高精度语音转写字幕、声音克隆配音与 AI 音乐生成。",
        category_badge: "语音 / 音乐",
        modes: ["交互界面", "批处理"],
      },
      en: {
        name: "Audio Studio",
        summary: "Speech transcription, voice cloning, and AI music generation.",
        category_badge: "Speech & Music",
        modes: ["Interactive", "Batch"],
      },
    },
    "spatial-3d": {
      zh: {
        name: "3D 重建与生成",
        summary: "单图或多视角重建 3DGS 与 PBR Mesh，导出 .glb / .ply。",
        category_badge: "3DGS / 资产",
        modes: ["交互预览", "批处理"],
      },
      en: {
        name: "3D Spatial",
        summary: "Reconstruct 3DGS & PBR meshes from images or multi-view video.",
        category_badge: "3DGS & Mesh",
        modes: ["Interactive", "Batch"],
      },
    },
  };

  const PORT_LABEL_EN = {
    "ComfyUI WebUI": "ComfyUI WebUI",
    "显存与推理监控": "GPU Telemetry",
    "Jupyter 文件管理": "Jupyter Files",
    "comfy-mcp 本地 Agent 桥": "comfy-mcp Bridge",
    "OpenAI 兼容 API (/v1)": "OpenAI API (/v1)",
    "Open WebUI 对话界面": "Open WebUI",
    "Jupyter 文件与压测": "Jupyter & Bench",
    "本地 Agent API 变量": "Agent API Env",
    "LLaMA-Factory WebUI": "LLaMA-Factory WebUI",
    "TensorBoard Loss 曲线": "TensorBoard",
    "Jupyter 数据集与配置": "Jupyter Datasets",
    "Checkpoint 自动落盘": "Checkpoint Sync",
    "Viser Web 3D 实时视图": "Viser 3D Viewer",
    "Reward / Success TensorBoard": "TensorBoard",
    "JupyterLab / URDF 编辑器": "JupyterLab / URDF",
    "策略权重与评估视频": "Policy & Eval Sync",
    "JupyterLab Notebook": "JupyterLab",
    "实验监控 / TensorBoard": "TensorBoard",
    "Audio Studio WebUI": "Audio Studio WebUI",
    "Jupyter 音频批处理目录": "Jupyter Audio",
    "输出自动归档": "Output Sync",
    "Nerfstudio / Viser 3D Viewer": "Viser 3D Viewer",
    "TRELLIS / 3D 生成 WebUI": "TRELLIS 3D WebUI",
    "Jupyter 资产与纹理目录": "Jupyter Assets",
    "3D 资产导出": "3D Asset Export",
  };

  const MODALITY_I18N = {
    zh: { video: "视频", image: "图像", audio: "音频", "3d": "3D 模型", weights: "权重", docs: "文档" },
    en: { video: "Video", image: "Image", audio: "Audio", "3d": "3D", weights: "Weights", docs: "Docs" },
  };

  const BADGE_EN = {
    "旗舰 96G": "96G Flagship",
    "FP8 极速": "FP8 Fast",
    "训练均衡": "Balanced",
    "高性价比": "Best Value",
    "轻量调试": "Light Dev",
    "JAX 矩阵": "JAX Matrix",
    "JAX 入门": "JAX Starter",
    "新代性价比": "Next-Gen",
    "主流推荐": "Popular",
    "轻量优选": "Compact",
    "大显存微调": "80G Fine-tune",
  };

  const DAY_EN = {
    "周一": "Mon",
    "周二": "Tue",
    "周三": "Wed",
    "周四": "Thu",
    "周五": "Fri",
    "周六": "Sat",
    "周日": "Sun",
    "今日": "Today",
  };

  const PARAM_I18N = {
    zh: {
      "quant": { label: "量化格式", opts: { int8_convrot: "MiniMax-H3 INT8 (~44GB · 推荐)", fp8_scaled: "MiniMax-H3 FP8 (高精度)" } },
      "skip_weights": { label: "跳过模型下载 (仅启动框架)" },
      "cu130": { label: "升级 PyTorch 至 cu130" },
    },
    en: {
      "audio_engine": { label: "Audio Engine", opts: { whisperx: "WhisperX / Large-v3 (ASR + SRT)", f5_tts: "CosyVoice 2 / F5-TTS (Voice Clone)", ace_step: "ACE-Step / YuE (Music Gen)" } },
      "model_size": { label: "Model Size", opts: { "large-v3": "large-v3 (High accuracy)", medium: "medium (Fast · Low VRAM)" } },
      "language": { label: "Language", opts: { zh: "Chinese (zh)", en: "English (en)", auto: "Auto-detect" } },
      "quant": { label: "Quantization", opts: { int8_convrot: "MiniMax-H3 INT8 (~44GB · Rec)", fp8_scaled: "MiniMax-H3 FP8 (High precision)" } },
      "skip_weights": { label: "Skip model download (framework only)" },
      "cu130": { label: "Upgrade PyTorch to cu130" },
      "framework": { label: "Framework", opts: { llamafactory_unsloth: "LLaMA-Factory + Unsloth (2×)", unsloth: "Unsloth CLI", trl_grpo: "HuggingFace TRL (SFT / GRPO)" } },
      "base_model": { label: "Base Model" },
      "method": { label: "Method", opts: { qlora: "QLoRA 4-bit (r=32)", lora_bf16: "LoRA bf16", full_sft: "Full SFT (80G+)" } },
      "engine": { label: "Engine", opts: { vllm: "vLLM (PagedAttention)", sglang: "SGLang (RadixAttention)" } },
      "model": { label: "Model Repo", opts: { "meta-llama/Llama-3.3-70B-Instruct": "Llama-3.3-70B (HF_TOKEN req.)" } },
      "max_len": { label: "Max Context", opts: { "16384": "16K (High concurrency)", "32768": "32K (Recommended)", "65536": "64K (96G G4)" } },
      "enable_webui": { label: "Launch Open WebUI (:3000)" },
      "runtime_stack": { label: "Dev Stack", opts: { cuda_pytorch: "CUDA 13 + PyTorch + uv + tmux", jax_tpu: "JAX + Flax (TPU v6e1)", minimal: "Minimal Ubuntu Sandbox" } },
      "workspace_dir": { label: "Remote Workspace" },
      "sim_engine": { label: "Physics Engine", opts: { mujoco_mjx: "MuJoCo + MJX + Brax", genesis: "Genesis Physics", maniskill3: "ManiSkill3", lerobot: "LeRobot (ACT / Diffusion)" } },
      "sim_task": { label: "Task", opts: { franka_reach: "Franka Panda Reach (4096 envs)", go2_loco: "Unitree Go2 PPO", aloha_eval: "ALOHA Bimanual" } },
      "spatial_pipeline": { label: "3D Pipeline", opts: { gsplat: "gsplat + Nerfstudio (3DGS)", trellis: "TRELLIS (Image to Mesh/3DGS)", hunyuan3d: "Hunyuan3D 2.0 (Mesh + PBR)" } },
      "export_format": { label: "Export Format", opts: { glb_ply: ".glb (PBR) + .ply", ply_video: ".ply + 360° Turntable MP4" } },
    },
  };

  const DICT = {
    zh: {
      "brand.subtitle": "云端算力工作站",
      "search.placeholder": "搜索场景、作业或端口…",
      "topbar.guide": "引导",
      "topbar.guideTitle": "首次配置向导",
      "topbar.refresh": "刷新",
      "topbar.refreshTitle": "刷新算力与余额",
      "topbar.cuTitle": "查看算力与账本",
      "topbar.stopped": "已停机",
      "topbar.idleColab": "待机 · 0.00 CU/h",
      "topbar.idleAutodl": "待机 · ¥0.00/h",
      "topbar.idleSsh": "就绪 · $0/h",
      "topbar.deploying": "部署中",
      "topbar.stopSafe": "同步并停机",
      "topbar.stopSafeAutodl": "同步并关机",
      "topbar.stopSafeSsh": "同步并释放",
      "topbar.abortStop": "中止停机",
      "topbar.abortAutodl": "中止关机",
      "topbar.abortSsh": "中止释放",
      "fab.newRun": "新建运行",
      "nav.workbench": "工作台",
      "nav.profiles": "场景库",
      "nav.jobs": "批处理",
      "nav.artifacts": "产物库",
      "nav.compute": "算力与账本",
      "nav.logs": "日志与诊断",
      "sidebar.toolchain": "工具链状态",
      "sidebar.check": "检查",
      "provider.menuTitle": "算力后端",
      "provider.activeBadge": "默认",
      "provider.autodlMissing": "待配",
      "sse.reconnecting": "与本地服务连接已断开，正在自动重连…",
      "sse.retryNow": "立即重连",
      "sse.reconnectedToast": "已恢复与本地服务的连接",

      // Workbench
      "wb.offlineColab": "Colab 待机 · 0.00 CU/h",
      "wb.offlineAutodl": "AutoDL 待机 · ¥0.00/h",
      "wb.offlineSsh": "SSH 节点就绪",
      "wb.heroTitle": "按需启动云端 GPU / TPU / SSH 工作站",
      "wb.browseAll": "全部场景",
      "wb.quickStart": "快速启动：",
      "wb.portsTitle": "服务端口",
      "wb.portsBadge": "SSH 复用隧道",
      "wb.switchProfile": "切换场景",
      "wb.reconnectTunnel": "重连",
      "wb.disconnectTunnel": "断开",
      "wb.copy": "复制",
      "wb.open": "打开 ↗",
      "wb.vram": "显存",
      "wb.gpuUtil": "GPU 利用率",
      "wb.diskFree": "工作盘可用",
      "wb.idleGuard": "空闲停机",
      "wb.minutesThreshold": "分钟",
      "wb.idleGuardOff": "护栏已关闭",
      "wb.waitingMount": "未挂载",
      "wb.checking": "检测中",
      "wb.consoleTitle": "运行日志",
      "wb.consoleLink": "诊断与 MCP →",
      "wb.rsyncTitle": "文件同步",
      "wb.rsyncDesc": "经由复用隧道上传本地素材，并拉回远端产物至本地。",
      "wb.lastSync": "上次同步",
      "wb.notSynced": "尚未同步",
      "wb.stagedFiles": "待传文件",
      "wb.syncInterval": "同步周期",
      "wb.uploadBtn": "上传素材",
      "wb.syncNowBtn": "拉回产物",
      "wb.jobsVaultTitle": "作业与产物",
      "wb.allJobs": "全部作业",
      "wb.recentArtifacts": "最新产物",
      "wb.openVault": "全部 →",
      "wb.noJobs": "暂无批处理作业。",
      "wb.noArtifacts": "暂无本地产物，支持从远端拉回或运行任务生成。",
      "wb.deploying": "正在部署",
      "wb.abortDeploy": "中止部署",
      "wb.running": "运行中",
      "wb.uptime": "运行时长",
      "wb.rate": "费率",
      "wb.estCost": "预估",
      "wb.openMainUi": "打开主界面 ↗",
      "wb.idleBannerBtn": "延后 20 分钟",

      // Profiles
      "profiles.titleSuffix": "个预设工作负载",
      "prof.subtitle": "支持 Google Colab、AutoDL 与 SSH 节点，声明式配置端口、依赖与算力规格。",
      "prof.catAll": "全部",
      "prof.catVision": "视觉与 3D",
      "prof.catLlm": "大模型",
      "prof.catRobotics": "具身与科研",
      "prof.catAudio": "音频与开发",
      "prof.active": "运行中",
      "prof.locked": "依赖已锁",
      "prof.rec": "推荐",
      "prof.compat": "支持",
      "prof.launchBtn": "启动",
      "prof.extBadge": "自定义",
      "prof.extTitle": "自定义场景 (profiles/<name>/)",
      "prof.extDesc": "放入 profile.yaml 与 bootstrap.sh，热重载接入隧道、队列与 MCP。",
      "prof.reload": "热重载",
      "prof.viewSpec": "查看规范",

      // Jobs
      "jobs.title": "批处理队列",
      "jobs.subtitle": "自动完成开机、上传素材、运行脚本、同步产物与安全停机。",
      "jobs.submit": "+ 提交作业",
      "jobs.running": "运行中",
      "jobs.queued": "排队中",
      "jobs.done": "已完成",
      "jobs.saved": "估算节省",
      "jobs.runningHint": "独占串行执行",
      "jobs.queuedHint": "503 自动重抢",
      "jobs.doneHint": "已归档至本地",
      "jobs.savedHint": "避免空转计费",
      "jobs.thId": "作业 / 场景",
      "jobs.thBackend": "后端 / 规格",
      "jobs.thProgress": "进度",
      "jobs.thSync": "同步状态",
      "jobs.thPolicy": "停机策略",
      "jobs.thCost": "花费",
      "jobs.thActions": "操作",
      "jobs.empty": "暂无批处理作业。点击右上角「+ 提交作业」开始。",
      "jobs.policyRelease": "跑完释放",
      "jobs.policyPowerOff": "跑完关机",
      "jobs.policyStop": "跑完停机",
      "jobs.policyKeep": "保持运行",
      "jobs.abort": "中止",
      "jobs.remove": "移除",

      // Artifacts
      "artifacts.title": "产物库",
      "artifacts.subtitle": "管理同步产物、离线 3D 预览、视频接力与实验元数据。",
      "artifacts.searchPlaceholder": "搜索文件名、标签、Prompt 或备注…",
      "artifacts.upload": "上传素材",
      "artifacts.openFolder": "打开目录",
      "artifacts.syncNow": "拉回产物",
      "artifacts.metaTitle": "实验元数据",
      "artifacts.saveMeta": "保存",
      "artifacts.deleteBtn": "删除",
      "artifacts.all": "全部",
      "artifacts.video": "视频",
      "artifacts.image": "图像",
      "artifacts.audio": "音频",
      "artifacts.3d": "3D 模型",
      "artifacts.weights": "权重",
      "artifacts.docs": "文档",
      "artifacts.clear": "清空",
      "artifacts.tagFilter": "标签：",
      "artifacts.inspector": "详情",
      "artifacts.source": "来源场景",
      "artifacts.assetInfo": "规格",
      "artifacts.localPath": "本地路径",
      "artifacts.postActions": "后处理",
      "artifacts.revealFinder": "打开所在目录",
      "artifacts.download": "下载",
      "artifacts.emptyFiltered": "未找到匹配的产物",
      "artifacts.emptyTitle": "产物库为空",
      "artifacts.emptyDesc": "通过 rsync 同步后，视频、图像、音频、3D 模型与权重将自动归档于此。",
      "artifacts.browseProfiles": "浏览场景",
      "artifacts.3dHint": "拖拽旋转 · 滚轮缩放",
      "artifacts.binaryHint": "二进制权重 / 数据文件",
      "artifacts.audioPreview": "音频试听",
      "artifacts.tagsPlaceholder": "标签 (逗号分隔，如: lora, 3dgs)",
      "artifacts.promptPlaceholder": "Prompt / 参数摘要",
      "artifacts.seedPlaceholder": "Seed / Step",
      "artifacts.notesPlaceholder": "备注",
      "artifacts.relayLastFrame": "提取尾帧",
      "artifacts.relayAddConcat": "加入拼接",
      "artifacts.relayUpscale": "2× 超分",
      "artifacts.relayRunConcat": "执行拼接",
      "artifacts.deleteTitle": "删除本地产物？",
      "artifacts.deleteWarn": "将从本地磁盘永久移除该文件及实验元数据，无法恢复。",
      "artifacts.deleteConfirm": "确认删除",

      // Compute & Ledger
      "compute.title": "算力与账本",
      "compute.subtitle": "管理算力后端、系统钥匙串凭据、成本护栏与消费账本。",
      "compute.providers": "算力后端",
      "compute.keychainTitle": "凭据管理",
      "compute.keychainSub": "OAuth2 与 API Token 加密存入系统钥匙串并自动脱敏。",
      "compute.testAutodl": "测试 AutoDL",
      "compute.colabAuthTitle": "Google Colab (OAuth2)",
      "compute.catalogTitle": "算力规格",
      "compute.guardrailsTitle": "成本护栏与回退",
      "compute.trendTitle": "近 7 日消耗",
      "compute.autodlAdv": "AutoDL 实例默认选项（镜像 / 地区 / 扩容 / 加速）",
      "compute.setDefault": "设为默认",
      "compute.isDefault": "当前默认",
      "compute.probeHosts": "探测节点",
      "compute.testConn": "连通性自检",
      "compute.needsToken": "待填 Token",
      "compute.connectGoogle": "授权账号",
      "compute.installCli": "安装 CLI",
      "compute.autodlToken": "AutoDL Token",
      "compute.autodlPlaceholder": "粘贴 AutoDL 开发者 Token",
      "compute.hfToken": "HuggingFace Token",
      "compute.hfPlaceholder": "hf_...（用于受限模型权重）",
      "compute.saveBtn": "保存",
      "compute.clearBtn": "清除",
      "compute.unset": "未配置",
      "compute.sshKeyHint": "将 ~/.ssh/id_ed25519.pub 添加至 AutoDL 控制台即可免密同步。",
      "compute.launchCard": "启动",
      "compute.quotaTitle": "账户余额",
      "compute.refreshHint": "点击顶部刷新最新余额",
      "compute.idleOn": "空闲停机：开",
      "compute.idleOff": "空闲停机：关",
      "compute.idleThreshold": "空闲时长阈值",
      "compute.mcpColabCap": "MCP Colab 上限 (CU/h)",
      "compute.mcpAutodlCap": "MCP AutoDL 上限 (¥/h)",
      "compute.budgetAlert": "AutoDL 预算提醒 (¥)",
      "compute.fallbackLabel": "Colab 503 自动回退",
      "compute.fallbackNone": "不启用",
      "compute.syncLabel": "同步间隔 (分钟)",
      "compute.blockExec": "拦截高危命令",
      "compute.recentEmpty": "SSH 节点不计云费用；停机后的真实消费将记录至此。",
      "compute.recentLabel": "最近记录：",
      "compute.imgUuid": "默认镜像 UUID",
      "compute.imgPlaceholder": "image-xxx（留空用默认）",
      "compute.regionLabel": "优先地区",
      "compute.regionPlaceholder": "如 westDC3,beijingDC2",
      "compute.diskLabel": "系统盘扩容 (GB)",
      "compute.turboLabel": "学术加速",

      // Colab Auth Panel
      "colab.notInstalled": "未装 CLI",
      "colab.authorized": "已授权 ✓",
      "colab.signIn": "待登录",
      "colab.expired": "已过期",
      "colab.installDesc": "需安装官方 CLI（无需自建 GCP 应用），或直接使用 AutoDL / SSH。",
      "colab.copyCmd": "复制命令",
      "colab.installBtn": "安装 CLI",
      "colab.installing": "安装中…",
      "colab.keychainDesc": "加密存放在系统钥匙串（google-colab-cli），自动续期。",
      "colab.netBlocked": "实时校验受限",
      "colab.verifyBtn": "校验连通",
      "colab.verifying": "校验中…",
      "colab.switchBtn": "切换 / 退出",
      "colab.confirmSignOut": "确认退出",
      "colab.clearing": "清除中…",
      "colab.logoutWarn": "将清除本地 Keychain 凭证，随后可重新授权其他账号。",
      "colab.oauthDesc": "打开 Google 官方授权页并登录，将授权码粘贴至下方。",
      "colab.connectBtn": "连接账号",
      "colab.reopenBtn": "重新打开",
      "colab.starting": "生成中…",
      "colab.stepHint": "1/2 登录 Google 并复制授权码",
      "colab.openPage": "打开授权页 ↗",
      "colab.copyUrl": "复制链接",
      "colab.codePlaceholder": "粘贴授权码（如 4/0A...）",
      "colab.submitCode": "提交",
      "colab.exchanging": "验证中…",
      "colab.balance": "余额",

      // Logs & Doctor
      "logs.title": "日志与诊断",
      "logs.subtitle": "检查工具链、配置 MCP 客户端、管理开机自启与导出脱敏日志。",
      "logs.wizardBtn": "配置向导",
      "logs.diagBtn": "导出诊断包",
      "logs.menubarBtn": "启动菜单栏",
      "logs.dataDir": "数据目录",
      "logs.logsDir": "日志目录",
      "logs.artifactsDir": "产物目录",
      "logs.mcpTitle": "MCP 客户端接入",
      "logs.mcpDesc": "安全合并写入客户端配置，保留已有服务并自动生成 .bak 备份。",
      "logs.mcpTools": "个工具",
      "logs.registered": "已注册 ✓",
      "logs.unregistered": "未注册",
      "logs.update": "更新",
      "logs.register": "一键接入",
      "logs.copyJson": "复制 JSON 配置",
      "logs.autostartTitle": "登录自启",
      "logs.enabled": "已开启 ✓",
      "logs.clickEnable": "开启",
      "logs.endpointsTitle": "本地接入端点",
      "logs.allLogs": "全部",
      "logs.clearLogs": "清空",
      "logs.ready": "就绪",
      "logs.needLogin": "待授权",
      "logs.needSetup": "待配置",
      "logs.noLogs": "暂无日志。",

      // Drawer, Modals & Wizard
      "drawer.titleDefault": "新建运行",
      "drawer.eyebrowColab": "GOOGLE COLAB",
      "drawer.eyebrowAutodl": "AUTODL PRO",
      "drawer.eyebrowSsh": "SSH GPU NODE",
      "drawer.estRate": "费率：",
      "drawer.cancel": "取消",
      "drawer.submit": "启动服务",
      "drawer.submitSsh": "连接并启动",
      "drawer.submitAutodl": "开机并部署",
      "drawer.submitBatch": "提交作业",
      "drawer.submitReplace": "停旧并切换",
      "drawer.submitParallel": "并行新开",
      "drawer.submitReuse": "同机复用部署",
      "drawer.conflictTitle": "检测到已有运行中实例",
      "drawer.strategyReplace": "安全切换（同步停旧后启动）",
      "drawer.strategyReplaceDesc": "先拉回旧实例产物并关停，再启动新场景，避免重复计费。",
      "drawer.strategyParallel": "并行新开（独立容器与隧道）",
      "drawer.strategyParallelDesc": "保留当前实例继续运行，新开独立实例并将冲突端口自动顺延。",
      "drawer.strategyReuse": "同机复用（在当前实例叠加部署）",
      "drawer.strategyReuseDesc": "免重开 VM，在同一台在线机器启动并追加新服务端口。",
      "drawer.strategyReuseMismatch": "需同后端与同卡",
      "wb.activeInstances": "运行中实例",
      "wb.newRun": "新建运行",
      "wb.coHosted": "同机多服务",
      "wb.stopThis": "停止此实例",
      "stop.stopAll": "同时停止全部运行中实例",
      "stop.stopAllSub": "同步产物并关闭所有在线云端或 SSH 会话。",
      "drawer.providerLabel": "算力后端",
      "drawer.profileLabel": "工作负载",
      "drawer.modeLabel": "运行模式",
      "drawer.modeInteractive": "交互界面",
      "drawer.modeBatch": "批处理（跑完自动停止）",
      "drawer.paramsTitle": "场景参数",
      "drawer.portsTitle": "本地转发端口",
      "drawer.hfLabel": "HF_TOKEN（可选）",
      "drawer.hfSaved": "Keychain 已存",
      "drawer.hfPlaceholderSaved": "留空自动使用 Keychain",
      "drawer.hfPlaceholderEmpty": "hf_...（留空跳过）",
      "drawer.gpuLabelColab": "Colab GPU / TPU",
      "drawer.gpuLabelAutodl": "AutoDL GPU 规格",
      "drawer.gpuLabelSsh": "SSH 显卡节点",
      "drawer.inputsLabel": "输入素材（开机时自动推送）",
      "drawer.pickFiles": "上传 / 拖拽文件",
      "drawer.inputPathPlaceholder": "可选本地目录路径，如 ~/datasets/audio",
      "drawer.optAutoGrab": "503 自动重试重抢",
      "drawer.optDrive": "挂载 Google Drive (/content/drive)",
      "drawer.optBatchStop": "完成后拉回产物并自动停止",
      "drawer.optSmoke": "轻量冒烟（跳过大权重）",
      "drawer.noSshNodes": "~/.ssh/config 未发现可用节点",
      "drawer.missingAutodl": "尚未配置 AutoDL Token",
      "drawer.goConfig": "前往配置 →",

      "upload.title": "上传输入素材",
      "upload.profileLabel": "目标场景",
      "upload.dropTitle": "点击或拖拽文件到此处",
      "upload.dropSub": "实例在线时立即推送；待机时暂存本地并于开机时自动同步。",
      "upload.hint": "支持图片、音频、视频、JSONL 数据集等任意文件。",
      "upload.done": "完成",

      "stop.titleColab": "同步产物并停机？",
      "stop.titleAutodl": "同步产物并关机 AutoDL？",
      "stop.titleSsh": "同步产物并释放服务？",
      "stop.subColab": "停机后立即停止 CU 计费，临时盘文件将被回收。",
      "stop.subAutodl": "执行安全关机：停止计费并保留 /root/autodl-tmp 缓存。",
      "stop.subSsh": "仅清理 Sibox 启动的进程，不影响宿主机其他任务。",
      "stop.chkSync": "停机前自动拉回远端产物",
      "stop.chkSyncSub": "通过复用隧道同步最新产物到本地目录。",
      "stop.chkRelease": "永久销毁实例 (pro/release)",
      "stop.chkReleaseSub": "勾选将清除实例及全部临时盘数据，日常勿选。",
      "stop.confirmStop": "确认停机",
      "stop.confirmPowerOff": "确认关机",
      "stop.confirmRelease": "确认释放",

      "wiz.eyebrow": "SIBOX SETUP",
      "wiz.heading": "快速配置指南",
      "wiz.step1": "1. 环境检查",
      "wiz.step2": "2. 算力接入",
      "wiz.step3": "3. MCP 与自启",
      "wiz.ready": "已就绪 ✓",
      "wiz.review": "待配置",
      "wiz.prev": "上一步",
      "wiz.next": "下一步 →",
      "wiz.later": "稍后",
      "wiz.finish": "完成",

      // 3D Viewer
      "v3d.loading": "加载 3D 模型…",
      "v3d.solid": "实体",
      "v3d.wire": "线框",
      "v3d.points": "点云",
      "v3d.spin": "旋转",
      "v3d.reset": "重置",
      "v3d.unsupported": "暂不支持直接预览该格式",
      "v3d.errPrefix": "3D 预览异常：",
    },
    en: {
      "brand.subtitle": "Cloud Compute Workstation",
      "search.placeholder": "Search profiles, jobs or ports…",
      "topbar.guide": "Setup",
      "topbar.guideTitle": "Quick setup wizard",
      "topbar.refresh": "Refresh",
      "topbar.refreshTitle": "Refresh status & balance",
      "topbar.cuTitle": "View compute & ledger",
      "topbar.stopped": "Stopped",
      "topbar.idleColab": "Idle · 0.00 CU/h",
      "topbar.idleAutodl": "Idle · ¥0.00/h",
      "topbar.idleSsh": "Ready · $0/h",
      "topbar.deploying": "Provisioning",
      "topbar.stopSafe": "Sync & Stop",
      "topbar.stopSafeAutodl": "Sync & Power Off",
      "topbar.stopSafeSsh": "Sync & Release",
      "topbar.abortStop": "Abort & Stop",
      "topbar.abortAutodl": "Abort & Power Off",
      "topbar.abortSsh": "Abort & Release",
      "fab.newRun": "New Run",
      "nav.workbench": "Workbench",
      "nav.profiles": "Profiles",
      "nav.jobs": "Batch Jobs",
      "nav.artifacts": "Artifacts",
      "nav.compute": "Compute & Ledger",
      "nav.logs": "Logs & Doctor",
      "sidebar.toolchain": "Toolchain",
      "sidebar.check": "Check",
      "provider.menuTitle": "Compute Provider",
      "provider.activeBadge": "Default",
      "provider.autodlMissing": "Setup",
      "sse.reconnecting": "Connection to local service lost. Reconnecting…",
      "sse.retryNow": "Reconnect now",
      "sse.reconnectedToast": "Reconnected to local service",

      // Workbench
      "wb.offlineColab": "Colab Idle · 0.00 CU/h",
      "wb.offlineAutodl": "AutoDL Idle · ¥0.00/h",
      "wb.offlineSsh": "SSH Nodes Ready",
      "wb.heroTitle": "On-Demand Cloud GPU / TPU / SSH Workstation",
      "wb.browseAll": "All Profiles",
      "wb.quickStart": "Quick launch:",
      "wb.portsTitle": "Forwarded Ports",
      "wb.portsBadge": "SSH Multiplexed",
      "wb.switchProfile": "Switch Profile",
      "wb.reconnectTunnel": "Reconnect",
      "wb.disconnectTunnel": "Disconnect",
      "wb.copy": "Copy",
      "wb.open": "Open ↗",
      "wb.vram": "VRAM",
      "wb.gpuUtil": "GPU Util",
      "wb.diskFree": "Workspace Disk",
      "wb.idleGuard": "Idle Auto-Stop",
      "wb.minutesThreshold": "min",
      "wb.idleGuardOff": "Guard disabled",
      "wb.waitingMount": "Unmounted",
      "wb.checking": "Checking",
      "wb.consoleTitle": "Console",
      "wb.consoleLink": "Logs & MCP →",
      "wb.rsyncTitle": "File Sync",
      "wb.rsyncDesc": "Upload local inputs over SSH and pull remote outputs cleanly.",
      "wb.lastSync": "Last Pull",
      "wb.notSynced": "Never",
      "wb.stagedFiles": "Staged Inputs",
      "wb.syncInterval": "Interval",
      "wb.uploadBtn": "Upload",
      "wb.syncNowBtn": "Pull Outputs",
      "wb.jobsVaultTitle": "Jobs & Artifacts",
      "wb.allJobs": "All Jobs",
      "wb.recentArtifacts": "Recent",
      "wb.openVault": "All →",
      "wb.noJobs": "No batch jobs yet.",
      "wb.noArtifacts": "No local outputs yet. Pull from a GPU or run a batch job.",
      "wb.deploying": "Provisioning",
      "wb.abortDeploy": "Abort",
      "wb.running": "Running",
      "wb.uptime": "Uptime",
      "wb.rate": "Rate",
      "wb.estCost": "Est.",
      "wb.openMainUi": "Open WebUI ↗",
      "wb.idleBannerBtn": "Snooze 20m",

      // Profiles
      "profiles.titleSuffix": "Workload Profiles",
      "prof.subtitle": "Portable across Colab, AutoDL, and SSH nodes with pinned dependencies.",
      "prof.catAll": "All",
      "prof.catVision": "Vision & 3D",
      "prof.catLlm": "LLMs",
      "prof.catRobotics": "Robotics & Sci",
      "prof.catAudio": "Audio & Dev",
      "prof.active": "Running",
      "prof.locked": "Deps Locked",
      "prof.rec": "Rec",
      "prof.compat": "Targets",
      "prof.launchBtn": "Launch",
      "prof.extBadge": "Custom",
      "prof.extTitle": "Custom Profile (profiles/<name>/)",
      "prof.extDesc": "Add profile.yaml & bootstrap.sh and reload to expose ports, batch & MCP.",
      "prof.reload": "Reload",
      "prof.viewSpec": "View Spec",

      // Jobs
      "jobs.title": "Batch Jobs",
      "jobs.subtitle": "Automated provisioning, input upload, execution, sync, and shutdown.",
      "jobs.submit": "+ Submit Job",
      "jobs.running": "Running",
      "jobs.queued": "Queued",
      "jobs.done": "Completed",
      "jobs.saved": "Est. Saved",
      "jobs.runningHint": "Serial queue",
      "jobs.queuedHint": "Retries on 503",
      "jobs.doneHint": "Synced locally",
      "jobs.savedHint": "Prevents idle burn",
      "jobs.thId": "Job / Profile",
      "jobs.thBackend": "Target",
      "jobs.thProgress": "Progress",
      "jobs.thSync": "Sync",
      "jobs.thPolicy": "Stop Policy",
      "jobs.thCost": "Cost",
      "jobs.thActions": "Action",
      "jobs.empty": "No batch jobs yet. Click \"+ Submit Job\" to queue one.",
      "jobs.policyRelease": "Release",
      "jobs.policyPowerOff": "Power off",
      "jobs.policyStop": "Auto-stop",
      "jobs.policyKeep": "Keep alive",
      "jobs.abort": "Abort",
      "jobs.remove": "Remove",

      // Artifacts
      "artifacts.title": "Artifacts",
      "artifacts.subtitle": "Browse synced outputs, inspect 3D meshes offline, and manage metadata.",
      "artifacts.searchPlaceholder": "Filter by name, tag, prompt, or notes…",
      "artifacts.upload": "Upload",
      "artifacts.openFolder": "Open Folder",
      "artifacts.syncNow": "Pull Outputs",
      "artifacts.metaTitle": "Metadata",
      "artifacts.saveMeta": "Save",
      "artifacts.deleteBtn": "Delete",
      "artifacts.all": "All",
      "artifacts.video": "Video",
      "artifacts.image": "Image",
      "artifacts.audio": "Audio",
      "artifacts.3d": "3D",
      "artifacts.weights": "Weights",
      "artifacts.docs": "Docs",
      "artifacts.clear": "Clear",
      "artifacts.tagFilter": "Tag:",
      "artifacts.inspector": "Inspector",
      "artifacts.source": "Profile",
      "artifacts.assetInfo": "Details",
      "artifacts.localPath": "Path",
      "artifacts.postActions": "Actions",
      "artifacts.revealFinder": "Reveal in Finder",
      "artifacts.download": "Download",
      "artifacts.emptyFiltered": "No matching artifacts",
      "artifacts.emptyTitle": "No artifacts yet",
      "artifacts.emptyDesc": "Synced videos, images, audio, 3D meshes, and weights will appear here.",
      "artifacts.browseProfiles": "Browse Profiles",
      "artifacts.3dHint": "Drag to orbit · Scroll to zoom",
      "artifacts.binaryHint": "Binary checkpoint / data file",
      "artifacts.audioPreview": "Audio Preview",
      "artifacts.tagsPlaceholder": "Tags (comma-separated, e.g. lora, 3dgs)",
      "artifacts.promptPlaceholder": "Prompt / summary",
      "artifacts.seedPlaceholder": "Seed / Step",
      "artifacts.notesPlaceholder": "Notes",
      "artifacts.relayLastFrame": "Last Frame",
      "artifacts.relayAddConcat": "Queue Concat",
      "artifacts.relayUpscale": "2× Upscale",
      "artifacts.relayRunConcat": "Run Concat",
      "artifacts.deleteTitle": "Delete local artifact?",
      "artifacts.deleteWarn": "Permanently deletes this file and its metadata from local disk.",
      "artifacts.deleteConfirm": "Delete",

      // Compute & Ledger
      "compute.title": "Compute & Ledger",
      "compute.subtitle": "Manage backends, Keychain credentials, cost guardrails, and usage.",
      "compute.providers": "Compute Providers",
      "compute.keychainTitle": "Credentials",
      "compute.keychainSub": "OAuth2 and API tokens are encrypted in your OS Keychain.",
      "compute.testAutodl": "Test AutoDL",
      "compute.colabAuthTitle": "Google Colab (OAuth2)",
      "compute.catalogTitle": "Accelerators",
      "compute.guardrailsTitle": "Guardrails & Fallback",
      "compute.trendTitle": "7-Day Usage",
      "compute.autodlAdv": "AutoDL Defaults (Image / Region / Disk / Turbo)",
      "compute.setDefault": "Set Default",
      "compute.isDefault": "Default",
      "compute.probeHosts": "Probe Hosts",
      "compute.testConn": "Test Connection",
      "compute.needsToken": "Needs Token",
      "compute.connectGoogle": "Connect Account",
      "compute.installCli": "Install CLI",
      "compute.autodlToken": "AutoDL Token",
      "compute.autodlPlaceholder": "Paste AutoDL developer token",
      "compute.hfToken": "HuggingFace Token",
      "compute.hfPlaceholder": "hf_... (for gated models)",
      "compute.saveBtn": "Save",
      "compute.clearBtn": "Clear",
      "compute.unset": "Not set",
      "compute.sshKeyHint": "Add ~/.ssh/id_ed25519.pub in AutoDL console for passwordless SSH & rsync.",
      "compute.launchCard": "Launch",
      "compute.quotaTitle": "Account Balance",
      "compute.refreshHint": "Click Refresh above to update",
      "compute.idleOn": "Idle Stop: On",
      "compute.idleOff": "Idle Stop: Off",
      "compute.idleThreshold": "Idle timeout",
      "compute.mcpColabCap": "MCP Colab Cap (CU/h)",
      "compute.mcpAutodlCap": "MCP AutoDL Cap (¥/h)",
      "compute.budgetAlert": "AutoDL Alert (¥)",
      "compute.fallbackLabel": "Colab 503 Fallback",
      "compute.fallbackNone": "Disabled",
      "compute.syncLabel": "Sync Interval (min)",
      "compute.blockExec": "Block dangerous exec",
      "compute.recentEmpty": "SSH nodes are zero-cost; Colab & AutoDL charges log here on stop.",
      "compute.recentLabel": "Recent:",
      "compute.imgUuid": "Default Image UUID",
      "compute.imgPlaceholder": "image-xxx (optional)",
      "compute.regionLabel": "Preferred Region",
      "compute.regionPlaceholder": "e.g. westDC3,beijingDC2",
      "compute.diskLabel": "Expand Disk (GB)",
      "compute.turboLabel": "Academic Turbo",

      // Colab Auth Panel
      "colab.notInstalled": "CLI Missing",
      "colab.authorized": "Authorized ✓",
      "colab.signIn": "Sign In",
      "colab.expired": "Expired",
      "colab.installDesc": "Install the official CLI (no GCP app setup), or use AutoDL / SSH directly.",
      "colab.copyCmd": "Copy Cmd",
      "colab.installBtn": "Install CLI",
      "colab.installing": "Installing…",
      "colab.keychainDesc": "Encrypted in OS Keychain (google-colab-cli) with auto-refresh.",
      "colab.netBlocked": "Live check blocked",
      "colab.verifyBtn": "Verify",
      "colab.verifying": "Checking…",
      "colab.switchBtn": "Switch / Sign Out",
      "colab.confirmSignOut": "Confirm Sign Out",
      "colab.clearing": "Clearing…",
      "colab.logoutWarn": "Removes local Keychain credentials so you can link another account.",
      "colab.oauthDesc": "Open Google OAuth, sign in, and paste the returned authorization code.",
      "colab.connectBtn": "Connect Account",
      "colab.reopenBtn": "Re-open Page",
      "colab.starting": "Starting…",
      "colab.stepHint": "1/2 Sign in on Google and copy the authorization code",
      "colab.openPage": "Open Auth Page ↗",
      "colab.copyUrl": "Copy URL",
      "colab.codePlaceholder": "Paste authorization code (e.g. 4/0A...)",
      "colab.submitCode": "Submit",
      "colab.exchanging": "Verifying…",
      "colab.balance": "Balance",

      // Logs & Doctor
      "logs.title": "Logs & Doctor",
      "logs.subtitle": "Inspect toolchain, register MCP clients, manage autostart, and export logs.",
      "logs.wizardBtn": "Setup Wizard",
      "logs.diagBtn": "Export Diagnostics",
      "logs.menubarBtn": "Launch Menubar",
      "logs.dataDir": "Data Directory",
      "logs.logsDir": "Logs Directory",
      "logs.artifactsDir": "Artifacts Directory",
      "logs.mcpTitle": "MCP Client Setup",
      "logs.mcpDesc": "Safely merges into client configs with .bak backups.",
      "logs.mcpTools": "tools",
      "logs.registered": "Registered ✓",
      "logs.unregistered": "Not Set",
      "logs.update": "Update",
      "logs.register": "Register",
      "logs.copyJson": "Copy MCP JSON",
      "logs.autostartTitle": "Launch at Login",
      "logs.enabled": "Enabled ✓",
      "logs.clickEnable": "Enable",
      "logs.endpointsTitle": "Local Endpoints",
      "logs.allLogs": "All",
      "logs.clearLogs": "Clear",
      "logs.ready": "Ready",
      "logs.needLogin": "Sign in",
      "logs.needSetup": "Setup",
      "logs.noLogs": "No logs yet.",

      // Drawer, Modals & Wizard
      "drawer.titleDefault": "New Run",
      "drawer.eyebrowColab": "GOOGLE COLAB",
      "drawer.eyebrowAutodl": "AUTODL PRO",
      "drawer.eyebrowSsh": "SSH GPU NODE",
      "drawer.estRate": "Rate:",
      "drawer.cancel": "Cancel",
      "drawer.submit": "Launch",
      "drawer.submitSsh": "Connect & Start",
      "drawer.submitAutodl": "Boot & Deploy",
      "drawer.submitBatch": "Submit Job",
      "drawer.submitReplace": "Sync Stop & Switch",
      "drawer.submitParallel": "Launch in Parallel",
      "drawer.submitReuse": "Reuse Current VM",
      "drawer.conflictTitle": "Active runtime detected",
      "drawer.strategyReplace": "Safe Switch (sync & stop current)",
      "drawer.strategyReplaceDesc": "Syncs outputs and stops the active runtime before launching to prevent double billing.",
      "drawer.strategyParallel": "Run in Parallel (new instance + auto-ports)",
      "drawer.strategyParallelDesc": "Keeps existing session alive on its own tunnel and remaps overlapping ports.",
      "drawer.strategyReuse": "Reuse Same Machine (overlay profile)",
      "drawer.strategyReuseDesc": "Deploys on the live machine without re-allocating a new VM.",
      "drawer.strategyReuseMismatch": "Same host required",
      "wb.activeInstances": "Active Instances",
      "wb.newRun": "New Run",
      "wb.coHosted": "Co-hosted",
      "wb.stopThis": "Stop instance",
      "stop.stopAll": "Stop all running instances",
      "stop.stopAllSub": "Syncs outputs and terminates every active cloud/SSH session.",
      "drawer.providerLabel": "Provider",
      "drawer.profileLabel": "Profile",
      "drawer.modeLabel": "Mode",
      "drawer.modeInteractive": "Interactive",
      "drawer.modeBatch": "Batch (Auto-Stop)",
      "drawer.paramsTitle": "Parameters",
      "drawer.portsTitle": "Forwarded Ports",
      "drawer.hfLabel": "HF_TOKEN (Optional)",
      "drawer.hfSaved": "Keychain saved",
      "drawer.hfPlaceholderSaved": "Leave blank to use Keychain",
      "drawer.hfPlaceholderEmpty": "hf_... (optional)",
      "drawer.gpuLabelColab": "Colab GPU / TPU",
      "drawer.gpuLabelAutodl": "AutoDL GPU",
      "drawer.gpuLabelSsh": "SSH Node",
      "drawer.inputsLabel": "Input Files (pushed on launch)",
      "drawer.pickFiles": "Upload / Drop Files",
      "drawer.inputPathPlaceholder": "Optional local path, e.g. ~/datasets/audio",
      "drawer.optAutoGrab": "Retry on 503 capacity errors",
      "drawer.optDrive": "Mount Google Drive (/content/drive)",
      "drawer.optBatchStop": "Pull outputs and stop automatically",
      "drawer.optSmoke": "Smoke test (skip large weights)",
      "drawer.noSshNodes": "No hosts found in ~/.ssh/config",
      "drawer.missingAutodl": "AutoDL token not configured",
      "drawer.goConfig": "Configure →",

      "upload.title": "Upload Inputs",
      "upload.profileLabel": "Target Profile",
      "upload.dropTitle": "Click or drop files here",
      "upload.dropSub": "Pushes immediately if running, or stages for next launch.",
      "upload.hint": "Images, audio, video, JSONL datasets, etc.",
      "upload.done": "Done",

      "stop.titleColab": "Sync outputs & stop VM?",
      "stop.titleAutodl": "Sync outputs & power off AutoDL?",
      "stop.titleSsh": "Sync outputs & release processes?",
      "stop.subColab": "Billing stops immediately; temporary disk weights will be cleared.",
      "stop.subAutodl": "Powers off instance: stops billing and preserves /root/autodl-tmp.",
      "stop.subSsh": "Stops only Sibox-managed PIDs; host processes stay untouched.",
      "stop.chkSync": "Pull outputs before stopping",
      "stop.chkSyncSub": "Syncs latest outputs via SSH before shutdown.",
      "stop.chkRelease": "Permanently destroy instance (pro/release)",
      "stop.chkReleaseSub": "Wipes instance and all temporary disk data.",
      "stop.confirmStop": "Stop VM",
      "stop.confirmPowerOff": "Power Off",
      "stop.confirmRelease": "Release",

      "wiz.eyebrow": "SIBOX SETUP",
      "wiz.heading": "Quick Setup",
      "wiz.step1": "1. Environment",
      "wiz.step2": "2. Providers",
      "wiz.step3": "3. MCP & Autostart",
      "wiz.ready": "Ready ✓",
      "wiz.review": "Pending",
      "wiz.prev": "Back",
      "wiz.next": "Next →",
      "wiz.later": "Later",
      "wiz.finish": "Finish",

      // 3D Viewer
      "v3d.loading": "Loading 3D asset…",
      "v3d.solid": "Solid",
      "v3d.wire": "Wire",
      "v3d.points": "Points",
      "v3d.spin": "Spin",
      "v3d.reset": "Reset",
      "v3d.unsupported": "Format not supported for offline preview",
      "v3d.errPrefix": "3D Preview: ",
    },
  };

  let currentLang = "zh";

  function setLang(lang) {
    currentLang = lang === "en" ? "en" : "zh";
    document.documentElement.lang = currentLang === "en" ? "en" : "zh-CN";
    document.title = `Sibox — ${DICT[currentLang]["brand.subtitle"]}`;
    applyStaticChrome();
  }

  function getLang() {
    return currentLang;
  }

  function isEn() {
    return currentLang === "en";
  }

  function t(key, fallback) {
    return (DICT[currentLang] && DICT[currentLang][key]) || fallback || key;
  }

  function localizeProvider(p) {
    if (!p) return { name: "", subtitle: "", description: "" };
    const en = isEn();
    if (p.id === "colab") {
      return en
        ? {
            name: "Google Colab",
            subtitle: "Active",
            description: "OAuth2 Keychain auth · Supports GPU (G4–T4) & TPU (v6e1/v5e1).",
          }
        : {
            name: "Google Colab",
            subtitle: p.subtitle || "已激活",
            description: p.description || "OAuth2 钥匙串授权 · 支持 GPU (G4–T4) 与 TPU (v6e1/v5e1)。",
          };
    }
    if (p.id === "autodl") {
      const configured = Boolean(p.meta?.token_configured);
      return en
        ? {
            name: "AutoDL",
            subtitle: configured ? "Configured" : "Needs Token",
            description: "Pay-as-you-go (CNY) · Persistent /root/autodl-tmp cache · Safe power off.",
          }
        : {
            name: "AutoDL",
            subtitle: p.subtitle || (configured ? "已配置" : "待配 Token"),
            description: p.description || "按量计费 · /root/autodl-tmp 持久化缓存 · 关机保盘。",
          };
    }
    if (p.id === "ssh_host") {
      const hosts = Array.isArray(p.meta?.detected_hosts) ? p.meta.detected_hosts : [];
      const hostPreview = hosts.length ? hosts.join(", ") : (en ? "none" : "未检测到 Host");
      return en
        ? {
            name: "SSH Nodes",
            subtitle: hosts.length ? `${hosts.length} Nodes` : "Not Set",
            description: `Reads ~/.ssh/config (${hostPreview}) · Isolated venvs & safe PID release.`,
          }
        : {
            name: "SSH 节点",
            subtitle: p.subtitle || (hosts.length ? `${hosts.length} 台节点` : "未配置"),
            description: p.description || `读取 ~/.ssh/config (${hostPreview}) · 独立 venv 与安全进程释放。`,
          };
    }
    return { name: p.name || "", subtitle: p.subtitle || "", description: p.description || "" };
  }

  function localizeProfile(p) {
    if (!p) return { name: "", summary: "", category_badge: "", modes: [] };
    const entry = PROFILE_I18N[p.id];
    const loc = entry && entry[currentLang];
    if (!loc) {
      return {
        name: p.name || "",
        summary: p.summary || "",
        category_badge: p.category_badge || "",
        modes: p.modes || [],
      };
    }
    return {
      name: loc.name || p.name || "",
      summary: loc.summary || p.summary || "",
      category_badge: loc.category_badge || p.category_badge || "",
      modes: loc.modes || p.modes || [],
    };
  }

  function localizeModality(typeKey, fallback) {
    return (MODALITY_I18N[currentLang] && MODALITY_I18N[currentLang][typeKey]) || fallback || typeKey || "";
  }

  function localizePortLabel(label) {
    if (!isEn()) return label || "";
    return PORT_LABEL_EN[label] || label || "";
  }

  function localizeBadge(badge) {
    if (!isEn()) return badge || "";
    return BADGE_EN[badge] || badge || "";
  }

  function localizeDayLabel(dayLabel) {
    if (!isEn()) return dayLabel || "";
    return DAY_EN[dayLabel] || dayLabel || "";
  }

  function localizeToolchainLabel(key, rawLabel) {
    if (!isEn()) return rawLabel || "";
    if (key === "colab") {
      if (String(rawLabel || "").includes("已授权")) return String(rawLabel).replace("已授权", "Authorized");
      if (String(rawLabel || "").includes("待登录 Google")) return String(rawLabel).replace("待登录 Google", "Sign in");
      return "colab CLI missing";
    }
    const map = {
      autodl: rawLabel?.includes("✓") ? "AutoDL ✓" : "AutoDL Token",
      keychain: rawLabel?.includes("Keychain") ? "macOS Keychain" : "Local Vault",
      sqlite: "SQLite WAL",
      ssh_key: rawLabel?.includes("ed25519") ? "SSH ed25519" : "SSH Key missing",
      rsync: rawLabel?.includes("rsync") ? "rsync" : "rsync missing",
      ffmpeg: rawLabel?.includes("ffmpeg") ? "ffmpeg / ffprobe" : "ffmpeg missing",
      sibox_mcp: rawLabel?.includes("未注册") ? "sibox-mcp unset" : "sibox-mcp",
      menubar: rawLabel?.includes("未编译") ? "SiboxBar unbuilt" : "SiboxBar",
    };
    return map[key] || rawLabel || "";
  }

  function localizeParam(f) {
    const entry = (PARAM_I18N[currentLang] && PARAM_I18N[currentLang][f.key]) || null;
    const label = (entry && entry.label) || f.label || f.key;
    const opts = (f.options || []).map((o) => ({
      ...o,
      label: (entry && entry.opts && entry.opts[String(o.value)]) || o.label,
    }));
    return { label, options: opts };
  }

  function localizeProfileTitle(rawName) {
    if (!isEn() || !rawName) return rawName || "";
    if (rawName.includes("ComfyUI")) return "ComfyUI";
    if (rawName.includes("大模型推理")) return "LLM Serving";
    if (rawName.includes("模型微调")) return "Fine-tuning";
    if (rawName.includes("机器人仿真")) return "Robotics Sim";
    if (rawName.includes("远程开发")) return "Remote Dev";
    if (rawName.includes("音频工坊")) return "Audio Studio";
    if (rawName.includes("3D 重建")) return "3D Spatial";
    return rawName;
  }

  function applyStaticChrome() {
    const search = document.getElementById("omni-search");
    if (search) search.placeholder = t("search.placeholder", search.placeholder);

    const setText = (selector, text) => {
      const el = document.querySelector(selector);
      if (el) el.textContent = text;
    };
    const setAttr = (selector, attr, val) => {
      const el = document.querySelector(selector);
      if (el) el.setAttribute(attr, val);
    };

    setText("#btn-lang-toggle", currentLang === "en" ? "中文" : "EN");
    setText("#btn-onboarding span", t("topbar.guide"));
    setAttr("#btn-onboarding", "title", t("topbar.guideTitle"));
    setText("#btn-refresh-status span", t("topbar.refresh"));
    setAttr("#btn-refresh-status", "title", t("topbar.refreshTitle"));
    setAttr("#btn-cu-pill", "title", t("topbar.cuTitle"));
    setText('[data-nav="workbench"] .nav-pill-left span', t("nav.workbench"));
    setText('[data-nav="profiles"] .nav-pill-left span', t("nav.profiles"));
    setText('[data-nav="jobs"] .nav-pill-left span', t("nav.jobs"));
    setText('[data-nav="artifacts"] .nav-pill-left span', t("nav.artifacts"));
    setText('[data-nav="compute"] .nav-pill-left span', t("nav.compute"));
    setText('[data-nav="logs"] .nav-pill-left span', t("nav.logs"));
    setAttr('nav[aria-label="主导航"], nav[aria-label="Main navigation"]', "aria-label", isEn() ? "Main navigation" : "主导航");
    setAttr('nav[aria-label="系统诊断"], nav[aria-label="Diagnostics"]', "aria-label", isEn() ? "Diagnostics" : "系统诊断");
    setAttr("#drawer-close-btn", "aria-label", isEn() ? "Close" : "关闭");
    setText("#btn-check-toolchain", t("sidebar.check"));
    const tcTitle = document.querySelector("#sidebar-toolchain .toolchain-title");
    if (tcTitle) {
      const dot = tcTitle.querySelector(".dot");
      tcTitle.innerHTML = "";
      if (dot) tcTitle.appendChild(dot);
      tcTitle.append(" " + t("sidebar.toolchain"));
    }
    setText("#drawer-cancel-btn", t("drawer.cancel"));
    setText("#drawer-rate-label", t("drawer.estRate"));
    setText("#sse-offline-text", t("sse.reconnecting"));
    setText("#btn-sse-retry", t("sse.retryNow"));
  }

  window.SiboxI18n = {
    getLang,
    isEn,
    setLang,
    t,
    localizeProvider,
    localizeProfile,
    localizeProfileTitle,
    localizeModality,
    localizePortLabel,
    localizeBadge,
    localizeDayLabel,
    localizeToolchainLabel,
    localizeParam,
    applyStaticChrome,
  };
})();
