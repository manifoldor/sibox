# Sibox — 面向开发者与 AI Agent 的个人云端 GPU/TPU 与 SSH 工作站

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](pyproject.toml)
[![Platform: macOS](https://img.shields.io/badge/macOS-Apple%20Silicon%20%26%20Intel-1F1F1F.svg)](packaging/macos/build_dmg.sh)
[![Packages](https://img.shields.io/badge/Packages-ghcr.io%2Fmanifoldor%2Fsibox-2496ED.svg)](https://github.com/manifoldor/sibox/pkgs/container/sibox)

[English](README.md) | 简体中文

**Sibox** 是一套开源（MIT）的个人算力编排与原生 macOS 桌面工作站（`NSWindow` + `WKWebView` + 菜单栏助手），帮助创作者、算法工程师与本地 AI 编程助手（Antigravity / Claude Desktop / Cursor）用统一界面按需调度 **Google Colab**、**AutoDL 算力云** 与 **自有 SSH 显卡主机**。

## 界面预览

| 工作台 (Workbench) | 居中双栏运行配置弹窗 (Launch Modal) |
| :---: | :---: |
| ![Sibox 工作台](docs/screenshots/workbench.png) | ![新建运行弹窗](docs/screenshots/launch-modal.png) |

| 算力与 Keychain 凭据中心 | 多模态产物库 & 离线 3D 检视器 |
| :---: | :---: |
| ![算力与凭据中心](docs/screenshots/compute-ledger.png) | ![产物库与离线3D](docs/screenshots/artifacts-3d.png) |

## 核心架构

```mermaid
flowchart LR
  App["Sibox.app (WKWebView 桌面窗 + 菜单栏 + 退出护栏)"] --> API["FastAPI + 本地鉴权 + SQLite WAL"]
  MCP["AI Agent 经 sibox-mcp (10 个工具)"] --> API
  API --> Mgr["SiboxManager · SessionRegistry · TunnelPool · IdleGuardPool"]
  Mgr --> Colab["ColabProvider (GPU G4..T4 / TPU v6e1)"]
  Mgr --> AutoDL["AutoDLProvider (Pro OpenAPI · ¥ CNY · 持久 tmp)"]
  Mgr --> SSH["SSHHostProvider (~/.ssh/config 显卡节点)"]
  Colab & AutoDL & SSH --> Tunnel["单连接 SSH ControlMaster 多端口复用 + openrsync/tar"]
  Tunnel --> Vault["多模态产物库 (视频接力 + 离线 3D 预览 + 实验元数据)"]
```

模块划分、多实例调度与自动恢复细节请参阅 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 核心特性

- **原生 macOS 桌面窗与菜单栏监管（`Sibox.app`）**：内置独立 `WKWebView` 桌面窗口与菜单栏图标状态栏（待命 / 部署中 / GPU 运行时长 / 空闲倒计时）。当云端或 SSH 实例仍在运行时执行退出（`Cmd+Q` / 菜单退出），会弹出三选一计费保护提示，避免误杀后台 `IdleGuard` 导致云机持续计费。
- **多实例并行调度与端口避让**：支持跨平台与多规格实例并行运行或同机叠加部署（`replace` 安全切换 / `parallel` 并行新开 / `reuse` 同机复用 / `ask`），端口冲突自动顺延重映射（如 `:6006 -> :6007`），并按实际会话动态路由服务地址与实时日志。
- **计费安全与自动恢复机制**：分会话精确计算单卡小时费率（避免多 Colab 实例并跑时重复计入汇总速率）、跨平台状态自动对账清理、部署中途取消自动回收刚新开的孤儿云机、ControlMaster SSH 隧道掉线自动重连，以及前端 SSE 断连自动提示与恢复同步。
- **居中宽屏弹窗与完整中英双语**：全部弹窗采用居中宽屏布局（无侧面长条抽屉），支持全站 `中文` / `EN` 实时切换，零外部 CDN 离线运行，内置纯本地 `.glb` / `.ply` / `.obj` 3D 检视器。

## 支持的三大算力源

| 提供方 | 适配器 | 计费与护栏 | 远端工作根目录 | 核心特性 |
| :--- | :--- | :--- | :--- | :--- |
| **Google Colab** | `ColabProvider` | 单会话 CU/hr + 空闲自动停机 + MCP 限额 | `/content` | 原生区分 `--gpu` / `--tpu`、503 静默重抢、Drive 挂载、容错自动回退 |
| **AutoDL 算力云** | `AutoDLProvider` | CNY ¥/hr + macOS Keychain Token | `/root/autodl-tmp/sibox` | 容器实例 Pro API、默认安全关机保权重、自动开启学术加速 |
| **自有 SSH 节点** | `SSHHostProvider` | 零云费用 | `$HOME/sibox` | 自动识别 `~/.ssh/config` 节点、独立 venv、仅按 PID 文件清理进程 |

## 7 大插件化工作负载（全量 `constraints.txt` 版本锁定）

| 场景 ID | 核心技术栈 | 默认本地端口 | 批处理队列 | 版本锁定 |
| :--- | :--- | :--- | :---: | :---: |
| `comfyui` | ComfyUI · MiniMax-H3 · RealESRGAN | `:8188`, `:6006`, `:8888` | 支持 | `constraints.txt` |
| `llm-serve` | vLLM · SGLang · OpenAI API · Open WebUI | `:8000/v1`, `:3000`, `:8888` | 支持 | `constraints.txt` |
| `llm-finetune` | LLaMA-Factory · Unsloth · LoRA/QLoRA | `:7865`, `:6006`, `:8888` | 支持 | `constraints.txt` |
| `robotics-sim` | MuJoCo/MJX · Genesis · ManiSkill3 · Viser | `:8080`, `:6006`, `:8888` | 支持 | `constraints.txt` |
| `remote-dev` | Cursor/VS Code Remote-SSH · JupyterLab | `ssh sibox-colab`, `:8888` | 交互 | `constraints.txt` |
| `audio-studio` | WhisperX · faster-whisper · F5-TTS | `:7861`, `:8888` | 支持 | `constraints.txt` |
| `spatial-3d` | gsplat · Nerfstudio · TRELLIS · Hunyuan3D | `:7007`, `:7862`, `:8888` | 支持 | `constraints.txt` |

## 快速开始（macOS）

### 方式 A：下载 `Sibox.app` / `.dmg`

1. 若本机未安装 [`uv`](https://docs.astral.sh/uv/)，先执行 `brew install uv`。
2. 从 [GitHub Releases](https://github.com/manifoldor/sibox/releases) 下载 `Sibox-1.0.0-macos.dmg`，将 `Sibox.app` 拖入 `/Applications`。
3. **首次打开安全提示（Gatekeeper）**：开源构建采用本地 ad-hoc 签名（无 Apple Developer 签名）。首次运行请 **右键 → 打开** `Sibox.app`，或在终端执行：
   ```bash
   xattr -dr com.apple.quarantine /Applications/Sibox.app
   ```
   首次启动会自动在 `~/Library/Application Support/Sibox/venv` 创建隔离环境并打开内置桌面窗口（后端监听 `http://127.0.0.1:7870`）。

### 方式 B：从源码运行

```bash
git clone https://github.com/manifoldor/sibox.git
cd sibox
uv sync
uv run sibox doctor        # 一站式体检本机工具、Colab 登录态、SSH 公钥、Keychain 与 MCP 状态
uv run sibox up            # 启动控制台：http://127.0.0.1:7870
```

### 方式 C：通过 Docker（GitHub Packages）运行

```bash
docker run --rm -p 127.0.0.1:7870:7870 \
  -v sibox-data:/data \
  ghcr.io/manifoldor/sibox:latest
```

### 连接算力源（无需配置开发者凭证）

- **Google Colab（内嵌 OAuth2 授权与换号）**：先执行 `uv tool install google-colab-cli`（或在网页引导向导中点击「一键安装」），随后在 **引导向导** 或 **算力与账本** 页面点击 **「连接 Google 账号」**，在打开的 Google 官方授权页登录并粘贴授权码即可。**无需**申请 GCP OAuth 应用；凭证加密保存在本机 macOS Keychain（`google-colab-cli`），支持一键校验与切换账号。*（国内网络需保证终端/本机代理可访问 Google。）*
- **跳过 Colab，纯用 AutoDL / 自有 SSH 显卡机**：没有 Google 账号或代理的用户，可在引导第 2 步直接跳过 Colab，填写 **AutoDL 开发者 Token**（人民币按小时计费）或使用 `~/.ssh/config` 中现有的 GPU 主机。

### 打包可独立分发的 `Sibox.app` 与 `.dmg`

```bash
./packaging/macos/build_dmg.sh --bundle-runtime
# 产物位置：dist/Sibox.app 与 dist/Sibox-1.0.0-macos.dmg
```

## AI Agent 接入（`sibox-mcp`）

支持在保留原有配置的前提下为 Antigravity / Claude Desktop / Cursor 一键注入 `sibox-mcp`（覆盖前自动生成 `.bak` 备份）：

```bash
uv run sibox mcp install --client antigravity
```

内置 10 个 MCP 工具：`sibox_status`、`sibox_list_providers`、`sibox_list_profiles`、`sibox_launch_profile`、`sibox_submit_batch_job`、`sibox_job_status`、`sibox_sync_artifacts`、`sibox_list_artifacts`、`sibox_stop_runtime`、`sibox_remote_exec`。

## 相关文档

- [系统架构说明 (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md)
- [更新日志 (`CHANGELOG.md`)](CHANGELOG.md)
- [贡献指南 (`CONTRIBUTING.md`)](CONTRIBUTING.md)
- [安全策略 (`SECURITY.md`)](SECURITY.md)
- [English README (`README.md`)](README.md)

## 安全与隐私设计

- `autodl_token` 与 `hf_token` 均加密存放在 **macOS Keychain**（`dev.sibox.secrets`），运行日志与导出的 `sibox-diagnostics.zip` 诊断包会自动抹去密钥与用户路径。
- 本地控制台默认监听 `127.0.0.1:7870`，中间件强制校验 `Host`、`Origin` 以及 `0600` 本地随机 Token / `HttpOnly; SameSite=Strict` 会话 Cookie。
- 对远端命令行执行提供高危命令拦截护栏，SSH 节点无条件禁止任何关机/重启宿主机指令；详见 [SECURITY.md](SECURITY.md)。

## 开源协议

[MIT License](LICENSE)
