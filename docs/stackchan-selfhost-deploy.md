# StackChan × 心潮 · 异机自建部署与 Tailscale 配置指南

本文面向「**固件编译机 + 常开自建语音主机（家庭电脑/小主机）+ 新加坡 Azure VPS**」三节点部署场景。文档中所有地址、密钥和人设均为示例，真实凭据统一保存在仓库外或 `.gitignore` 目录（如 `private/`），切勿提交到 Git。

---

## 一、三节点网络与 Tailscale 分工

```mermaid
flowchart LR
    S[StackChan 真机\nWi-Fi 局域网] -->|HTTP OTA :8003\nWS Opus :8000| H[常开自建语音主机\nxiaozhi-server + stackchan-bridge\n已加入 Tailscale]
    H -->|Tailscale 私网 HTTPS :9445\nX-StackChan-Token + Tailscale 身份| V1[新加坡 Azure VPS\naru-chat-gateway\n127.0.0.1:18115]
    H -->|Tailscale 私网 HTTPS :9446/mcp| V2[新加坡 Azure VPS\n米家 MCP]
    V1 <--> X[心潮 xinchao :18110\n+ Ombre Brain]
    V1 <--> M[上游对话模型\nGemini / DeepSeek]
```

### 为什么「自建语音主机」与 StackChan 背后服务必须连 Tailscale？
- **StackChan ESP32 真机硬件本身不能运行 Tailscale 客户端**：它只能通过家里 Wi-Fi 访问同一局域网下的自建语音主机（`http://<自建机局域网IP>:8003/xiaozhi/ota/` 与 `ws://<自建机局域网IP>:8000/xiaozhi/v1/`）。
- **「自建语音主机」以及它背后的 `stackchan-bridge.mjs`（和可选 MCP 客户端）必须连入同一个 Tailscale Tailnet**，原因有四点：
  1. **连私网心潮对话网关（`:9445`）**：`aru-chat-gateway` 只监听 VPS 本机回环 `127.0.0.1:18115`，由 Tailscale Serve 在 `:9445` 代理并自动注入 `Tailscale-User-Login` 请求头鉴权。不走 Tailscale 无法通过身份校验。
  2. **连私网米家 MCP（`:9446/mcp`）与其他自建 MCP**：`oh2p-mijia-client.mjs` 以及自建服务需要调用部署在 VPS/私网上的各种 MCP 工具（米家 MCP、心潮 MCP 或其他私人 Streamable HTTP MCP）时，都通过 Tailscale 私网加密通道互访，无需把任何 MCP 端口暴露到公网。
  3. **（可选）语音直接新增/更正心潮记忆**：若启用 `stackchan-bridge` 的直接写记忆能力（`POST /v1/trace` / `GET /v1/hook-bucket/dynamic`），同样走 Tailscale 私网访问，避免将心潮端口暴露到公网。
  4. **远程运维与联调**：接入 Tailscale 后，你也可以从开发机直接经 Tailscale SSH / 调试端口管理另一台自建主机和新加坡 VPS。
- *补充*：若未来 StackChan 真机与自建语音主机不在同一局域网，可在家里路由器/自建机开启 Tailscale Subnet Router，或通过已配证书的反向代理将 `8000`/`8003` 安全转发给设备。

---

## 二、准备「常开自建语音主机」（另一台电脑）

自建主机需要运行两个常驻进程：
1. `xiaozhi-esp32-server`（Python：接收设备 WebSocket 音频、VAD/ASR 识别、路由分发、调用 ElevenLabs v4 合成 Opus 下行）
2. `stackchan-bridge.mjs`（Node.js 22+：仅监听 `127.0.0.1:18120`，管理短会话、米家 MCP、记忆读写去重账本，并通过 Tailscale 请求新加坡 VPS 网关）

### 2.1 安装基础环境并接入 Tailscale
1. 安装 **Tailscale** 并登录与新加坡 VPS **同一个 Tailscale 账号**。
2. 验证私网连通性（应能连上 `:9445` 与 `:9446`，未带有效 token 返回 401/403/404 即表示网络通畅，而非超时）：
   ```bash
   tailscale status
   curl -I https://<你的VPS-Tailscale域名>:9445/
   ```
3. 安装 **Node.js 22 LTS**、**Python 3.10–3.12**、**FFmpeg** 与 **libopus**（Windows 需保证 `ffmpeg.exe` 与 `opus.dll` 在 `PATH` 中；Linux 安装 `ffmpeg libopus0`）。
4. 开放自建机本机防火墙对 **局域网来源** 的 **TCP 8000**（WebSocket）与 **TCP 8003**（OTA HTTP）入站放行。

### 2.2 拉取代码与安装依赖

在自建主机工作目录（例如 `~/stackchan-host` 或 `D:\p`）下准备两个仓库：

```bash
# 1) 心潮转接服务仓库（你的 fork，需包含 stackchan-bridge.mjs）
git clone https://github.com/bad-toast-dang/xinchao-nian.git

# 2) 自建小智服务端仓库（确保工作分支已合入 eleven_v4.py 与 xinchaoRoute.py 改动）
git clone <你的 xiaozhi-esp32-server 仓库地址>
```

安装 Python 服务端依赖：
```bash
cd xiaozhi-esp32-server/main/xiaozhi-server
python -m venv .venv
# Linux: source .venv/bin/activate | Windows: .\.venv\Scripts\activate
pip install -r requirements.txt
```
> 首次启动时如需使用 `SileroVAD` + `FunASR` 本地识别，请按 `xiaozhi-esp32-server` README 下载或首次自动缓存对应模型权重。

### 2.3 填写私有配置文件（绝对不要提交进 Git）

建议在仓库外单独建一个目录（如 `~/stackchan-private/` 或 `D:\stackchan-private\`）：

#### A. 角色人设文件 `gulan-prompt.txt`
写入实际**顾岚**角色人设文本（纯文本即可，建议明确简洁口语化输出、不输出 Markdown 和链接）。

#### B. Node 转接环境变量 `stackchan-bridge.env`
参考 [stackchan-bridge.env.example](../../xinchao-nian/platform/stackchan-bridge.env.example) 复制后按下面说明填写：

```dotenv
# 仅本机回环监听，供同一台机器上的 xiaozhi-server 调用
STACKCHAN_BRIDGE_HOST=127.0.0.1
STACKCHAN_BRIDGE_PORT=18120

# [必填] 本机转接鉴权令牌（自行生成 >=32 位随机串，必须与下面 xiaozhi-server 配置一致）
STACKCHAN_BRIDGE_TOKEN=<随机32位以上密钥A>

# [必填] 访问新加坡 VPS /stackchan/ 路由的专用令牌（必须与 VPS 上 aru-chat-gateway 的 STACKCHAN_GATEWAY_TOKEN 一致）
STACKCHAN_GATEWAY_TOKEN=<随机32位以上密钥B>

# [必填] 新加坡 VPS 上 aru-chat-gateway 的 Tailscale Serve HTTPS 地址（端口通常为 9445）
OH2P_VOICE_GATEWAY_URL=https://<你的VPS-Tailscale域名>:9445

# 对话模型线路：gemini 或 deepseek
OH2P_VOICE_PROVIDER=gemini
OH2P_VOICE_MODEL=gemini-2.5-flash
OH2P_VOICE_PROMPT_FILE=/abs/path/to/gulan-prompt.txt
# 若使用 deepseek 线路，取消下一行注释并填 DeepSeek Key：
# OH2P_VOICE_API_KEY=<deepseek-api-key>

# [可选] 启用米家设备/手动场景控制（两项必须同时填）
OH2P_MIJIA_MCP_URL=https://<你的VPS-Tailscale域名>:9446/mcp
OH2P_MIJIA_MCP_TOKEN=<你的米家MCP令牌>

# [可选] 启用自建机直接触发心潮写/改记忆（仅当心潮本体 HTTP 对自建机可达且你愿意在该机持有 token 时填写）
# XINCHAO_INTERNAL_URL=https://<你的VPS-Tailscale域名>:<xinchao端口>
# XINCHAO_SERVICE_TOKEN=<心潮SERVICE_TOKEN>
STACKCHAN_MEMORY_WRITE=true

# 账本持久化路径（防止重试/崩溃后重复执行米家或记忆写入）
STACKCHAN_LEDGER_PATH=/abs/path/to/stackchan-state/stackchan-actions.json
```

> **为什么变量名是 `OH2P_*`？**  
> `OH2P` 原为心潮仓库内小爱音箱语音网关模块的名字。为了兼容既有代码并减少配置重构，`stackchan-bridge.mjs` 复用了 `oh2p-voice.mjs` 会话工厂与 `oh2p-mijia-client.mjs`，并通过 `routePrefix: '/stackchan/'` 走 StackChan 专属路由，不会影响原有音箱路由。

#### C. 小智服务端配置 `xiaozhi-esp32-server/main/xiaozhi-server/data/.config.yaml`
参考 [data/.config.yaml.example](../../xiaozhi-esp32-server/main/xiaozhi-server/data/.config.yaml.example) 复制并填写（`data/.config.yaml` 默认不入库）：

```yaml
server:
  ip: 0.0.0.0
  port: 8000
  http_port: 8003
  # 填入「这台自建语音主机」让 StackChan 能访问到的局域网 IP（或反代 wss:// 域名）
  websocket: ws://<自建机局域网IP>:8000/xiaozhi/v1/
  auth:
    enabled: false

log:
  log_level: INFO
  log_dir: tmp
  log_file: server.log

delete_audio: true
close_connection_no_voice_time: 120
tts_timeout: 15
enable_wakeup_words_response_cache: false
enable_greeting: true

wakeup_words:
  - "你好顾岚"

selected_module:
  VAD: SileroVAD
  ASR: FunASR
  LLM: ChatGLMLLM        # xinchao.enabled=true 时不会初始化或调用此 LLM
  TTS: ElevenV4TTS
  Memory: nomem
  Intent: nointent

TTS:
  ElevenV4TTS:
    type: eleven_v4
    api_key: "<你的 ElevenLabs API Key>"
    voice_id: "<你的顾岚 ElevenLabs Voice ID>"
    model_id: eleven_v4
    language_code: zh
    output_format: pcm_24000
    base_url: https://api.elevenlabs.io
    voice_settings:
      stability: 0.5
      similarity_boost: 0.75

xinchao:
  enabled: true
  bridge_url: http://127.0.0.1:18120/v1/turns
  bridge_token: "<与 stackchan-bridge.env 完全一致的 STACKCHAN_BRIDGE_TOKEN>"
  timeout_seconds: 25.0
  idle_reset_seconds: 120
  wake_words:
    - "你好顾岚"
  ready_reply_text: "我在呢，你说。"
  unavailable_text: "我现在连不上记忆服务，等会儿再试好吗。"
```

### 2.4 启动自建主机上的两个服务

终端 1（Node 转接服务）：
```bash
cd xinchao-nian
node --env-file=/abs/path/to/stackchan-bridge.env platform/stackchan-bridge.mjs
# 成功会输出 {"event":"stackchan_bridge_listening","host":"127.0.0.1","port":18120}
```

终端 2（小智语音服务）：
```bash
cd xiaozhi-esp32-server/main/xiaozhi-server
python app.py
# 启动后日志会打印 OTA 地址 http://<局域网IP>:8003/xiaozhi/ota/
```

---

## 三、新加坡 Azure VPS 侧同步与配置

VPS 上运行着 `xinchao`、`ombre-brain`、`aru-chat-gateway` 和米家 MCP。在接入 StackChan 前需确认以下事项：

1. **同步 `xinchao-nian` 代码更新**：在 VPS 上 `git pull` 获取包含 `hook-recall`、Ombre `tools/hold/metadata.py`（识别 `stackchan`）、`BucketManager.update_snippet`、`aru-chat-gateway.mjs` `/stackchan/` 路由的最新版代码，并安装新增 Python 依赖（如 `ombre-brain` 的 `python-frontmatter`、`rapidfuzz`）。
2. **重启 `ombre-brain` 与 `xinchao`**，确认 `OMBRE_READ_ENABLED=true` 且 `POST /v1/hook-recall` 返回正常。
3. **在 `aru-chat-gateway` 服务配置中开启 StackChan 路由**：
   - `STACKCHAN_ENABLED=true`
   - `STACKCHAN_MEMORY_READ=true`
   - `STACKCHAN_GATEWAY_TOKEN=<与自建主机 stackchan-bridge.env 一致的密钥B>`（建议通过 systemd `CREDENTIALS_DIRECTORY` 或环境变量文件注入）
   - `XINCHAO_TAILSCALE_OWNER=<你的 Tailscale 登录邮箱>`
   - 按实际使用的线路开启 `ARU_CHAT_NOW_PROVIDERS` / `ARU_CHAT_CONTEXT_PROVIDERS`（如 `gemini` 或 `deepseek`；若用 `gemini` 需保证 VPS 本机 `:4180` Gemini 代理在运行）。
4. **确认 Tailscale Serve 端口映射**：
   - `:9445` -> `http://127.0.0.1:18115`（`aru-chat-gateway`）
   - `:9446` -> 米家 MCP 服务（含 `/mcp` 路径）

---

## 四、StackChan 固件配置与烧录（开发/编译机）

1. 在本地开发机填入私有构建文件 `private/stackchan-device.env`（不提交 Git）：
   ```dotenv
   STACKCHAN_WAKE_WORD="ni hao gu lan"
   STACKCHAN_WAKE_WORD_DISPLAY="你好顾岚"
   STACKCHAN_WAKE_WORD_THRESHOLD=20
   # 填「另一台自建主机」的 OTA 地址
   STACKCHAN_OTA_URL="http://<自建机局域网IP>:8003/xiaozhi/ota/"
   ```
2. 激活 ESP-IDF `release/v6.1` 环境后执行：
   ```bash
   python scripts/build_stackchan_custom.py
   ```
3. 通过 USB-C 连接 StackChan 执行 `idf.py -p <COMx> flash monitor`，在串口确认设备连上家庭 Wi-Fi、完成 OTA 握手并建立 `ws://<自建机局域网IP>:8000/xiaozhi/v1/` 连接。

---

## 五、上线验收清单

1. **鉴权验收**：在本机或自建机用错误 Token 请求 `http://127.0.0.1:18120/v1/turns` 必须返回 `401`。
2. **仅唤醒词**：对 StackChan 说「你好顾岚」，应响起短提示音并回到可聆听状态，且转接与模型无多余调用。
3. **对话与 ElevenLabs v4**：说「你好顾岚，今天怎么样」，确认仅在首批音频就绪后进入播报状态、语音流畅不卡顿、且可在播报时唤醒打断。
4. **跨端记忆**：说「记住，我喜欢喝不加糖的冰美式」，随后在手机 Aru 查询是否同步召回；再在 StackChan 说「把上次记的改成热美式」，确认 `memory_updated` 回执及温和轻点头动作。
5. **米家控制（可选）**：说「列出米家场景」或控制明确开关设备，确认权限与执行状态一致。
