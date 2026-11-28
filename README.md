# live-replay-transcribe-summary

一个面向 AI Coding / Agent 客户端（Antigravity、Codex、Claude Code、WorkBuddy 等）的 **Agent Skill**：将企业微信直播回放、视频号直播回放或已有本地长直播录屏，按标准化 SOP 处理为 4 份可回溯交付物。

- `<标题>.mp4` — 验证完整的原视频
- `<标题>.srt` — 偏移合并、专名校正并校验通过的标准字幕
- `<标题>.文字稿.md` — 按 5 分钟分节、带起止时间戳与说话人标注的逐字稿
- `<标题>.总结.md` — 按主题划章的结构化总结（含核心观点、论据案例、可执行动作、时间戳金句与文末「待核验清单」）

## 核心特性

- **三路自动分流**
  - **路径 A（企业微信直播回放）**：从本机微信播放日志读取明文直链，无需抓包、装证书或改代理。
  - **路径 B（视频号直播回放）**：通过本地中间代理 + 临时根证书捕获直链与 `decodeKey` 解密下载，附明确的真人交接点与收尾强制还原清单。
  - **已有本地 mp4**：直接进入抽音轨、切段、转写与总结流水线。
- **双通道语音转写自动适配（不绑死单一客户端）**
  - 宿主环境内置 `AudioTranscribe`（如 WorkBuddy）时优先调用，原生支持说话人分离；
  - 无内置工具时自动降级到本地离线引擎（macOS Apple Silicon 推荐 `mlx-whisper` + `whisper-large-v3-turbo`；其他平台可用 `faster-whisper` / `whisper.cpp` 或任意云端 ASR）。
- **内置确定性合并与质检脚本**（`scripts/merge_transcript.py`）
  - 自动按 `段号 × 600` 秒累加时间戳偏移；
  - 自动拦截 Whisper 分段尾部越界填充与静音重复字符幻觉；
  - 支持 `glossary.txt` 专名映射同步替换 SRT 与分节文字稿，并校验 SRT 序号连续、`end > start`、时间单调无重叠。

## 目录结构

```text
skills/live-replay-transcribe-summary/
├── SKILL.md                             # Skill 主入口：分流路由、硬约束、公共流水线与验收清单
├── agents/
│   └── openai.yaml                      # UI 展示元数据与调用策略
├── references/
│   ├── path-a-wecom-live.md             # 路径 A：企业微信直播取直链、下载与排错
│   ├── path-b-channels-live.md          # 路径 B：视频号捕获、解密下载、还原与排错
│   └── summary-prompt-and-qa.md         # 公共环节 2：专名映射、总结提示词模板与人工复核规范
└── scripts/
    └── merge_transcript.py              # 分段偏移合并、专名替换、幻觉过滤与 SRT 严格校验脚本
```

## 安装方式

### 方式一：使用 `skills` CLI 一键安装（推荐）

```bash
npx skills add ken-zy/live-replay-transcribe-summary
```

### 方式二：手动复制到客户端 Skill 目录

将本仓库中的 `skills/live-replay-transcribe-summary/` 复制到对应目录即可：

- **项目级（Antigravity / Codex / 多客户端通用）**：`<your-repo>/.agents/skills/live-replay-transcribe-summary`
- **Codex 全局**：`~/.codex/skills/live-replay-transcribe-summary`
- **Claude Code**：`<your-repo>/.claude/skills/live-replay-transcribe-summary` 或 `~/.claude/skills/live-replay-transcribe-summary`

## 环境与依赖

- **基础工具**：`ffmpeg`、`ffprobe`、`curl`、`python3`（3.10+）
- **本地离线转写（可选，无宿主内置 ASR 时使用）**：
  - macOS Apple Silicon（已实测）：
    ```bash
    uv tool install --python 3.12 mlx-whisper
    ```
    首次运行 `mlx-community/whisper-large-v3-turbo` 会下载约 `1.6 GB` 模型；国内网络可配置 `HF_ENDPOINT=https://hf-mirror.com`。
  - Intel Mac / Windows / Linux：可替换为 `faster-whisper`、`whisper.cpp` 或任意支持输出时间戳的云端语音转写服务。
- **平台兼容说明**：路径 A / B 的日志与系统代理/证书流程已在 **macOS（Apple Silicon）** 实测验证；Windows / Linux 下公共转写与总结流程通用，路径 A / B 需按对应系统路径与代理机制调整。

## 使用示例

安装后在对话中直接触发，或显式调用 `$live-replay-transcribe-summary`：

```text
使用 $live-replay-transcribe-summary 处理这段企业微信直播回放口令，保存视频、生成 SRT 字幕、分节文字稿和结构化总结。
```

也可直接单独运行合并校验脚本：

```bash
python3 skills/live-replay-transcribe-summary/scripts/merge_transcript.py \
  --parts-dir ./transcripts \
  --pattern "part_*.txt" \
  --chunk-seconds 600 \
  --section-seconds 300 \
  --glossary ./glossary.txt \
  --title "直播主题" \
  --out-srt "直播主题.srt" \
  --out-md "直播主题.文字稿.md" \
  --clamp-overlaps
```

## 合规与免责声明

- **仅限合法个人用途**：本 Skill 仅适用于用户拥有合法观看权限的个人学习、资料整理与内容复盘；**严禁**用于抓取、分发未授权的付费课程、侵权音视频或绕过平台访问控制。
- **安全与还原提醒**：路径 B 涉及临时安装根证书与切换系统代理，操作完成后必须按文档完整恢复系统代理、删除系统与登录钥匙串中的临时证书并验证外网连通；相关风险由使用者自行承担。
- **听写定位**：生成的字幕与文字稿来自语音识别，并非官方原生字幕轨；正式引用数字、专名或原话前，请依据文末「待核验清单」对照原视频核实。

## License

[MIT](./LICENSE)
