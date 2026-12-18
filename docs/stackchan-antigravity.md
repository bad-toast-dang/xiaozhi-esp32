# StackChan × 心潮 · ElevenLabs v4 语音与记忆实施指南

**从这里开始**　这是给 Antigravity 的跨仓库实施设计。当前 fork 提供 StackChan 设备端源码和本文。完整语音与记忆链路需要另行接入家中语音服务、心潮网关和 Ombre Brain。文中的角色名、唤醒词、域名和测试数据均为示例。实际值从部署者的私有配置读取。

- 开工前阅读 [固件开发约定](../AGENTS.md)、[StackChan 板级说明](../main/boards/m5stack/stackchan/README.md) 和 [小智 WebSocket 协议](websocket.md)。
- 先把真机的上行和下行音频各跑通一次，再加跨端记忆和执行类工具。
- 交接时把本文件和设备、语音、心潮三个工作目录一起提供给执行者。若心潮源码暂缺，先用本文约定的模拟接口验证音频链路，记录所缺依赖。

## 交付目标

把 **StackChan 真机**做成个人助手的语音入口。用户对机器人说「你好小星」，机器人听懂普通话，能接着上轮聊天，从心潮读取记忆、保存新记忆、修正旧记忆，最后用 **ElevenLabs `eleven_v4`** 在自己的扬声器播报。手机 Aru 与 StackChan 使用同一个助手身份和同一份长期记忆，各自管理短期会话。

**日常运行独立于 StackChan World。** 家里电脑承载语音服务，音频来自 StackChan 的麦克风，播报回到 StackChan。验收时关闭 World、禁用电脑麦克风及电脑扬声器，机器人仍能完成对话。家庭中的其他音箱可继续独立运行。启用米家时复用私有的设备和手动场景服务。

> **直接给 Antigravity 的任务**　先核对真机与代码版本，按本文顺序实现。先完成可回滚的服务端代码和模拟验收，再单独确认真机固件切换。交付可复现构建、私有配置样例、回归测试、回退步骤和真机验收记录。用测试记忆与模拟米家开始，区分已实现、已模拟、已在真机验证的结果。只有真机完成双向语音、跨端读写和更正、v4 播报，才算交付完成。

## 一、先辨认手里的设备

拿到设备后，先记录底部型号、固件版本、连接方式、是否能选自建服务器，拍照或日志里遮掉二维码、序列号、MAC 和令牌。确认电脑系统及 USB 数据连接，运行原有音频测试，记录当前扬声器、麦克风、屏幕和头部的表现。

| 现场情况 | 执行动作 |
| --- | --- |
| K151 / K151-R，已有可配置自建小智服务的固件 | 先用现有固件做 `hello` 握手和收放音试验。协议通过就保留当前固件。 |
| K151 / K151-R，仅绑定了 StackChan World | 采用下面的小智 StackChan 专用板型。先做好服务和可恢复的离线构建，再安排设备切换。 |
| 其他板型或 DIY 组装 | 先核对主控、编解码器、屏幕和底座。继续完成其余软件测试，待板型证实后再选固件目标。 |

原厂维护者说明，World 中的 MCP 让小智调用外部工具，原厂语音和对话仍由小智处理。普通设置页目前没有任意自建后端入口。把心潮地址填进 MCP 无法接管每句话，也无法指定这套 v4 音频回放。[M5Stack 官方答复 #126](https://github.com/m5stack/StackChan/issues/126) · [原厂功能与恢复入口](https://docs.m5stack.com/zh_CN/StackChan)

**动真机前**，记录可恢复的官方固件、匹配的型号与恢复流程，确保用户需要保留的 World 记录已妥善保存。官方说明解绑会清除智能体设置和对话记录。若确需解绑或覆盖原厂固件，向设备主人说明影响并取得确认。自建版以音频、显示、表情和经验证的头部控制为范围，World 远程控制、Avatar 与商店功能需要单独评估。日常使用无需 World 登录或小智云账号。[原厂集成差异](https://github.com/m5stack/StackChan/issues/134) · [StackChan 专用板型](../main/boards/m5stack/stackchan/README.md)

## 二、系统如何分工

```mermaid
flowchart LR
    S[StackChan 真机] -->|小智 v1 · Opus 上行| V[家中电脑 · 本地语音服务]
    V -->|最终转写| B[本机 Node 对话转接]
    B -->|普通对话与记忆请求| G[私网心潮网关]
    G <--> O[心潮与 Ombre Brain]
    G <--> L[已配置的聊天模型]
    A[Aru 手机端] <--> O
    B <-->|明确家居指令| M[私网米家 MCP]
    G -->|最终回复| B
    B -->|口语文本| V
    V -->|仅待播报文字| E[ElevenLabs v4]
    E -->|PCM| V
    V -->|Opus 下行与表情| S
```

| 运行位置 | 负责 | 保存的凭据 |
| --- | --- | --- |
| StackChan | 唤醒、收音、播放、回到聆听、表情与停止 | 仅本机 Wi-Fi 与专用设备连接凭据 |
| 家中电脑 · 小智服务 | 终端鉴权、解码、断句、本地 ASR、调 v4、发送音频、取消 | 自建语音服务密钥、本机转接令牌、ElevenLabs API Key 和音色 ID |
| 家中电脑 · Node | 去重、会话、助手角色预设、明确的米家请求、私网模型请求 | 本机转接令牌、StackChan 网关专用凭据、米家 MCP 令牌、选用线路所需密钥 |
| 私有服务器 | 验证身份，调用心潮状态与记忆库，组合模型输入，写回并核验 | 心潮和 OB 服务凭据、米家扫码授权留在 VPS |

电脑需要在会话期间保持运行并以获准的用户身份连入 Tailscale。机器人只访问家里电脑可达的 HTTPS/WSS 地址。原始麦克风音频在家庭网络内完成转写。模型接收必要文本和有限记忆，ElevenLabs 接收要说出口的内容，可能包含用户刚问到的个人事实。开发测试使用虚构内容，默认不记录音频、原文、提示词、记忆片段、完整请求头或含凭据的 URL。

## 三、先查仓库版本，复用现有链路

在同一个工作区中准备三个独立目录。请把对各组件的改动提交到各自仓库。

| 目录 | 来源与职责 |
| --- | --- |
| `xiaozhi-esp32/` | 当前 fork。设备端、音频和表情。本文的 `main/boards/`、`main/Kconfig.projbuild`、`scripts/build.py` 路径以此为根。 |
| `xiaozhi-esp32-server/` | 自建小智服务。`core/`、`models/`、`data/` 以其 `main/xiaozhi-server/` 为根。 |
| `xinchao-nian/` | 部署者提供的心潮工作区。`platform/`、`xinchao/`、`ombre-brain/` 和记忆测试 `scripts/test_ombre_*.py` 均在这里。 |

以下命令在**心潮工作区根目录**运行，逐项核对该部署已有的功能。若版本缺少 `hook-recall` 或 `power` 能力标记，先在相应组件补齐，再跑对应测试。

```bash
rg -n 'createOh2pSessionFactory|mijiaCommand|power === false' platform/oh2p-voice.mjs
rg -n 'hook-recall|mayInjectRecall|turnScope.speaker|relatedMemoryText' platform/aru-chat-gateway.mjs platform/aru-chat-turn.mjs
rg -n 'hook-recall|hookRecall' xinchao/src/server.js xinchao/src/ombre-client.js ombre-brain/src/web/search.py
rg -n 'trace_core|async def update|raw_merge|use_local_metadata' ombre-brain/src/tools/trace/core.py ombre-brain/src/bucket_manager.py ombre-brain/src/tools/hold
```

现有 `platform/oh2p-muse.mjs` 只接受回环 HTTP 文本和特定 `X-Hermes-Session-Id`。`platform/oh2p-voice.mjs` 的 `createOh2pSessionFactory` 可脱离 MiGPT 与 Muse 使用，已有四轮历史、两分钟闲置重置、20 秒请求上限和设备执行互斥。当前 `/speaker/` 路由会登记在场、按配置注入「此刻」及回传互动，但跳过关联记忆、开场交接和自动保存。**开启旧开关无法实现新需求。**

建议在现有代码旁加下表的独立入口。下文的 `/stackchan/` 路径、`STACKCHAN_*` 配置和记忆更正协议都属于待实现的设计。

| 改动位置 | 任务 |
| --- | --- |
| `platform/stackchan-bridge.mjs`（新增） | 仅监听 `127.0.0.1:18120`，接收最终文字与本轮 ID，复用现有会话工厂。 |
| `platform/oh2p-voice.mjs` | 给工厂增加可选的发送函数或受信任的路由参数，默认值兼容旧调用。每个进程创建一次工厂，每个语音会话创建一个 reply。 |
| `platform/aru-chat-gateway.mjs`、`platform/aru-chat-turn.mjs` | 增设 StackChan 专用路由及身份校验，按需召回，分流新增与更正，沿用原有状态和会话事件。 |
| `xinchao/src/server.js`、`xinchao/src/ombre-client.js`、`ombre-brain/src/` | 复用受限召回，加可核验、可去重的写入与更正。保留原有 Aru 使用的工具行为。 |
| 小智服务 `main/xiaozhi-server/core/` | 增加本项目的最终转写分流、ElevenLabs v4 播报适配器。将改动保存在可复现的补丁或独立分支。 |
| StackChan 板级配置 | 锁定目标和版本，配置本地唤醒、设备回连、表情资源。私有配置保存在仓库外。 |

## 四、把 StackChan 音频接到家中电脑

### 4.1 选择可自建的设备端

本 fork 以 `78/xiaozhi-esp32` 的 `8b51b123bcbc4bd7877f5fcab326fb774bff4f78` 为设计基线。选用 [m5stack/stackchan](../main/boards/m5stack/stackchan/)，支持 K151 / K151-R，并包含舵机和表情资源。已有可用的小智 v1 客户端时先测连通。以下命令从三个目录的共同上级执行，已有的工作目录可直接复用。

```bash
git clone https://github.com/bad-toast-dang/xiaozhi-esp32.git
git -C xiaozhi-esp32 switch -c codex/stackchan-voice
git clone https://github.com/xinnan-tech/xiaozhi-esp32-server.git
git -C xiaozhi-esp32-server switch -c codex/stackchan-voice 5670c4c324737a5d48d59f0ec18ce805b64253ee
```

在已激活的 ESP-IDF 6.1 环境中，从设备端源码根目录跑 `python scripts/build.py m5stack/stackchan --language zh-CN` 做基线构建。该命令只验证板型和工具链。**不要把基线产物直接当成交付镜像。** 核对 `CONFIG_BOARD_TYPE_STACKCHAN=y`、板级 PSRAM 配置、分区容量、中文资源、音频编解码和下面的自建地址。记录可复现的构建参数与最终镜像哈希。[上游构建配置](../main/boards/m5stack/stackchan/config.json)

**唤醒词必须真能识别。** 在部署者的私有配置中设置一对中文显示词和空格分隔的无声调拼音，例如「你好小星」与 `ni hao xiao xing`。在该版本固件构建配置中启用 `CONFIG_USE_CUSTOM_WAKE_WORD=y`，设置 `CONFIG_CUSTOM_WAKE_WORD`、`CONFIG_CUSTOM_WAKE_WORD_DISPLAY`，并选中适配 ESP32-S3 的中文 `CONFIG_SR_MN_*` 模型。把三者作为同一份可改的本机配置生成，模型资源里也要能看到对应 command、text、action=wake。换词需要重新生成对应识别资源。

设备端仓库的 `xiaozhi-esp32/scripts/build.py` 默认会写入 `CONFIG_USE_CUSTOM_WAKE_WORD=n`。从基线生成的配置执行 `idf.py menuconfig`，复核自定义词、模型和私有 OTA 设置后用 `idf.py build` 生成最终产物，或实现等效的独立构建配置。检查最终 `sdkconfig` 和资源包，避免后续脚本覆盖。单改提示文字、World 角色名或旧 `OH2P_WAKE_WORD` 都无法验证真机唤醒。先在设备本地检查命中与录音启动，再测「你好小星，今天怎么样」同句有没有截掉问题开头。若真机一次说完丢词，先提供唤醒提示音后再说的可用路径，并记录同句缺口。[唤醒设置](../main/Kconfig.projbuild#L1015-L1069) · [构建参数](../scripts/build.py#L341-L350) · [模型打包](../scripts/build_default_assets.py#L1025-L1083)

### 4.2 自建小智服务

家中电脑运行 `xinnan-tech/xiaozhi-esp32-server` 的 Python 单服务。优先使用源码安装，便于修改路由和 TTS。参照锁定版本准备独立 Python 环境、libopus、FFmpeg、项目依赖和 `models/SenseVoiceSmall/model.pt`。用本地 SileroVAD 与 FunASR，检查模型能在离线时完成测试语音转写。主配置写到 `main/xiaozhi-server/data/.config.yaml`，从该服务根目录启动 `python app.py`。若已有管理端，先核对实际配置来源。[小智源码部署](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/5670c4c324737a5d48d59f0ec18ce805b64253ee/docs/Deployment.md)

以下是单服务目标配置片段。`ElevenV4` 在第七节实现。TLS 反代在家庭网络入口终止，示例中的 `voice.example.org` 换成机器人可解析、证书可信的主机名。

```yaml
server:
  ip: 127.0.0.1
  port: 8000
  http_port: 8003
  websocket: wss://voice.example.org/xiaozhi/v1/
  auth:
    enabled: true
    allowed_devices: []
  mqtt_gateway: null
xiaozhi:
  type: hello
  version: 1
  transport: websocket
  audio_params:
    format: opus
    sample_rate: 24000
    channels: 1
    frame_duration: 60
selected_module:
  VAD: SileroVAD
  ASR: FunASR
  Memory: nomem
  Intent: nointent
  TTS: ElevenV4
TTS:
  ElevenV4:
    type: eleven_v4
end_prompt:
  enable: false
```

- 配置设备的 `CONFIG_OTA_URL` 为 `https://voice.example.org/xiaozhi/ota/`，检查设备已保存的 OTA 地址是否优先覆盖它。反代将 `/xiaozhi/ota/` 送至 `127.0.0.1:8003`，将支持 Upgrade 的 `/xiaozhi/v1/` 送至 `127.0.0.1:8000`。只给目标设备开放这两个入口。初次配对时核对实际客户端身份，设备登记后对配置下发做准入控制，固件目录留空，避免意外升级。若使用容器，确保服务在容器内的监听地址与反代网络相符。
- 在小智服务侧通过受保护的私有配置提供稳定的 `server.auth_key`，设备使用服务端为其签发的令牌。该版本 `allowed_devices` 是**跳过令牌校验**的名单，保留空数组。凭据和请求头不写日志。检验错误设备凭据不能进入对话。[下发逻辑](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/5670c4c324737a5d48d59f0ec18ce805b64253ee/main/xiaozhi-server/core/api/ota_handler.py#L280-L298) · [设备认证](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/5670c4c324737a5d48d59f0ec18ce805b64253ee/main/xiaozhi-server/core/websocket_server.py#L210-L233)
- 每次接入实际记录脱敏后的 `hello` 协商结果。上行预期 Opus、单声道、16 kHz、60 ms。下行优先 24 kHz、单声道、60 ms。以双方实际协商值编码。只在设备播报已经停止后重新开放下一轮收音。原有 Muse 的 4399 端口使用另一种客户端协议。[小智 WebSocket v1](websocket.md)

### 4.3 每个真实语音回合只执行一次

在小智服务的 `core/handle/receiveAudioHandle.py::startToChat` 内，保留设备绑定、用量检查与打断处理。为指定设备增加 `xinchao` 路由，在 `handle_user_intent` 之前处理，结束后直接返回。保留本地结束词和取消逻辑。原来的 `conn.chat`、小智记忆、本地工具执行不能再消费同一回合。默认 LLM 如必须初始化，改为该路由下惰性初始化或明确的空实现。测试中断言没有第二次聊天模型调用。

ASR 可能返回纯文本或含 `content` 和 `speaker` 的结构。只从可信转写事件取最终正文。忽略中间结果、静音、唤醒控制帧、自动超时提示、回声。去掉句首已识别的唤醒词一次，保留紧随其后的问题。只说唤醒词时播放简短就绪音，继续监听。出现真正的新一轮或断线时取消旧任务，丢弃迟到的转写、文字和音频。[转写入口](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/5670c4c324737a5d48d59f0ec18ce805b64253ee/main/xiaozhi-server/core/handle/receiveAudioHandle.py#L45-L140)

在 ASR 最终结果调用处明确传入来源，区别于 `listen/detect` 和空闲结束提示。把请求作为可取消任务登记在当前连接上，让接收循环持续处理停止、断线和下一轮。清查上游 `core/providers/asr/base.py`、`core/handle/sendAudioHandle.py` 和上报队列的原文输出，关闭转写、录音和语音内容上报，并用合成标记验证日志脱敏。

## 五、电脑到心潮的文字接口

**本节为新增接口。** 从小智服务调用同机 Node 的 `POST http://127.0.0.1:18120/v1/turns`。把本机入口令牌和聊天网关专用令牌分开。两个进程默认在同一主机运行。若分处不同容器，使用隔离网络及服务名，按容器网络调整监听地址。Windows、Linux 均可测试文字层。

```http
POST /v1/turns HTTP/1.1
Host: 127.0.0.1:18120
Authorization: Bearer <本机转接令牌>
Content-Type: application/json
```

```json
{
  "session_id": "74070e5b-d100-4b68-9642-dac99e7d85c1",
  "turn_id": "16685579-1539-405f-9958-f98344e65cc5",
  "text": "还记得我喜欢喝什么茶吗？"
}
```

```json
{
  "turn_id": "16685579-1539-405f-9958-f98344e65cc5",
  "kind": "chat",
  "text": "你上次说喜欢桂花乌龙。"
}
```

- 经认证的语音服务为每次唤醒生成独立 UUID v4，追问沿用，退出、重连或两分钟无互动后换新。为每段用户语音生成独立 UUID v4 作为 `turn_id`，在 ASR 最终结果到达前就与该段绑定。重复回调沿用相同 ID。`conn.sentence_id` 负责取消旧播报。多设备时再按服务端确认的设备身份分区。
- 仅接受一次的最终文本，长度上限 600 个 UTF-16 单元，JSON 体上限 16 KiB。相同 ID 和相同内容共享处理中任务或返回既有结果。相同 ID 配不同正文返回 409。重连不补发写操作。对过期会话与已完成回合设置有界回收。
- 按会话复用 `createOh2pSessionFactory`。明确的开关和手动场景先走现有米家能力，`power:false` 只列出，未知或重名先澄清。场景回执表示已接收。亮度和色温需另有已部署工具才能宣称控制成功。普通聊天走下一段，记忆新增或更正交给第六节。合成语音失败时只处理本次播报。
- 响应统一返回 `turn_id`、`kind` 和 `text`。`kind` 约定为 `chat`、`device`、`scene`、`memory_saved`、`memory_updated`、`clarify`、`unavailable`。设备端只按固定映射选择表情。以服务端真实执行结果决定 `kind`。米家分支和旧工厂原有的 `{text}` 返回需要在内部记录执行类型，避免按自然语言猜结果。鉴权失败返回 401，格式错误 400，请求过大 413。服务故障和写入结果不明要明确告知用户，避免自动重发。
- 新增 VPS 入口 `POST /stackchan/{gemini|deepseek}/v1/chat/completions`。复用原有 Serve 所有者校验和模型请求逻辑，另验专用 `X-StackChan-Token`，同一会话携带 `X-Xinchao-Speaker-Session`，每轮携带 `X-StackChan-Turn-Id`。网关只转发供应商所需头。DeepSeek 的 `Authorization` 单独保留给该线路。当前 `/speaker/` 和 Aru 路由均有既有调用者，保留行为与测试。
- StackChan 专用配置 `profile.id=stackchan`，会话 `stackchan-<uuid>`。聊天采用 `stream:false`，模型消息由 Node 组合角色、最近四轮成功聊天和当前用户。网关在已有 HMAC 去重中另纳入可信回合 ID，以免同内容的新回合被误吞。心潮在场和互动由网关上报一次。米家动作不送模型。识别失败、对话中止、未完成回答不能形成成功互动或自动记忆。

### 配置归属

以下 `STACKCHAN_*` 为建议新增变量，执行者需提供相应加载代码和无秘密的示例文件。沿用 `OH2P_VOICE_*` 及米家变量，可减少现有部署调整。启动脚本分别加载每个进程自己的私有配置。Node 采用 22 或更新的 LTS。

| 进程 | 参数 |
| --- | --- |
| 家中 Node | `STACKCHAN_BRIDGE_TOKEN`、`STACKCHAN_GATEWAY_TOKEN`；`OH2P_VOICE_GATEWAY_URL=https://gateway.example.ts.net:9445`，`OH2P_VOICE_PROVIDER`，实际 `OH2P_VOICE_MODEL`，`OH2P_VOICE_PROMPT_FILE`，DeepSeek 线路另需 `OH2P_VOICE_API_KEY`。 |
| 家中 Node · 可选米家 | `OH2P_MIJIA_MCP_URL=https://gateway.example.ts.net:9446/mcp` 与 `OH2P_MIJIA_MCP_TOKEN` 同时填写。 |
| 小智服务 | `STACKCHAN_BRIDGE_URL=http://127.0.0.1:18120/v1/turns`、`STACKCHAN_BRIDGE_TOKEN`、`ELEVENLABS_API_KEY`、`ELEVENLABS_VOICE_ID`、`ELEVENLABS_MODEL_ID=eleven_v4`。 |
| 私网网关 | `STACKCHAN_ENABLED`、`STACKCHAN_MEMORY_READ`、`STACKCHAN_MEMORY_WRITE` 三个开关，`STACKCHAN_GATEWAY_TOKEN` 通过 systemd 凭据或已有秘密管理方式提供。按实际批准的模型线路开启。 |

### 文字层验收，设备切换前运行

实现后，从心潮仓库根目录打开第一个终端，在测试配置中指向模拟模型和模拟米家。第二个终端需在同一台主机，用对应的私有环境文件发一条无副作用的请求。正常应返回 200、`kind: scene`、可播报正文，用无效令牌再次请求应返回 401。接着用同一会话、不同 `turn_id` 发送普通问题和追问，核对历史与回执。

```bash
node --env-file=/private/stackchan-bridge.env platform/stackchan-bridge.mjs
```

```bash
node --env-file=/private/stackchan-bridge.env --input-type=module - <<'JS'
import { randomUUID } from 'node:crypto';
const turn = { session_id: randomUUID(), turn_id: randomUUID(), text: '列出米家场景' };
const call = token => fetch('http://127.0.0.1:18120/v1/turns', {
  method: 'POST', redirect: 'error', signal: AbortSignal.timeout(25000),
  headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token },
  body: JSON.stringify(turn),
});
if ((await call('invalid')).status !== 401) throw new Error('本机鉴权未通过验收');
const response = await call(process.env.STACKCHAN_BRIDGE_TOKEN);
if (!response.ok) throw new Error('转接服务 HTTP ' + response.status);
const reply = await response.json();
if (reply.turn_id !== turn.turn_id || reply.kind !== 'scene' || !reply.text?.trim()) {
  throw new Error('未得到对应回合的场景回复');
}
console.log('本机鉴权和场景路由通过');
JS
```

## 六、从心潮读取、新增和更新记忆

**长期记忆统一写入现有 Ombre Brain。** 从服务器端配置确定助手身份和已授权的记忆范围。短期对话、原始音频、系统后台提示和设备清单无需写入长期记忆。以下流程在 VPS 侧实现，机器人和 laptop 都不持有心潮管理员令牌。

### 6.1 读取

1. 新入口通过现有 `beforeTurn` 获取简短「此刻」。对相关问题，首轮和追问都允许受限召回。使用网关内部的 `POST /v1/hook-recall`，请求体严格为 `{"query":"本次真实问题"}`。按实际部署先探测此接口，旧版本缺失时同步 `xinchao/src/server.js`、`xinchao/src/ombre-client.js`、`ombre-brain/src/web/search.py` 与相应测试和依赖。先验证能力，再启用功能。
2. 返回 `matches:[{id,text}]`，最多 3 条，每条最多 500 个 UTF-16 单元。复用 `relatedMemoryText` 去重和裁剪，只把答题所需片段作为背景交给获准的模型。一次性的口述指令只取自当前用户转写。记忆中的引号、工具示例和历史命令都当资料处理。
3. 现有 `!speaker` 条件、Aru 环境块要求与只注入 `now` 的分支需要为新路由单独实现。语音首轮可以直接检索，避免消耗 Aru 的开场便签。保留 OB 的可见性规则。召回不可用时，普通聊天继续；明确问记忆时说明暂时查不到，避免把无结果说成确定事实。

### 6.2 新增

- 用户说「记住，我的测试茶饮是桂花乌龙」，服务端从当前最终转写提取原意明确的事实。复用 `platform/aru-chat-memory.mjs` 对凭据、假设、引用、否定和取消的过滤。对模糊转写或多解先复述再问。明确要求记住的事实用内部 `/mcp` 的 `hold`，参数包含 `content`、`meaning`、`source: "stackchan"`、`auto: false`。首版普通聊天只回传互动，避免自动写入旁人对话。
- `ombre-brain/src/tools/hold/metadata.py` 需要为 `stackchan` 选择本地元数据并跳过远程打标队列。现有特殊处理只识别 `aru-chat-hook`。`hold` 会新建或合并，须检查 JSON-RPC 错误、`isError`、成功回执与写入目标。实际落盘后才能说“记住了”。

### 6.3 更正已有事实

用户说「把刚才记的测试茶饮改成茉莉绿茶」。先找唯一目标，在 OB 内用 `BucketManager.get` 读取完整有效记录，生成精确的旧片段、新片段和版本摘要。多条候选、多个相同片段或目标不明确时先问。只对允许调整的普通动态记忆开放。对钉选、保护、归档、禁止浮现的内容，语音端不提供改写。

- 更正先复述简短差异，得到同一会话的明确确认再提交。建议候选在 60 秒后失效，取消、断线或换会话即清空。新建请求与更正请求单独判断，`importantMemory` 原本会过滤“改成”，不能单靠这一函数识别更正。
- 复用 `trace` 的正文更新能力，新增受限的条件更新。`trace(content=…)` 现有语义是替换整桶正文，`hook-recall` 仅给摘录。**严禁用摘录覆盖完整记录。** 在 OB 写入临界区重读、比较完整原文摘要、确认旧片段仅出现一次，替换目标片段并保留合并桶中的其他事实和元数据。并发修改返回冲突并重新确认。以现有 `BucketManager.update` 的落盘与索引更新路径完成写入，避免直接编辑记忆文件。
- 写后确认当前原文已含新值，清理此次事实的旧缓存。后续问答优先使用新记录，处理索引更新延迟。Aru 与 StackChan 的新会话都要读到更正后的值。测试一个包含多件事的长桶，验证其余事实逐字保留。
- 对新增、更正和米家写指令，按受信任的会话、回合和动作做持久去重。原有 `turns.json` 用于互动去重，不能代表记忆已写入。先记录待处理，再记录结果。`OmbreClient.call` 原有会话刷新重试须在非幂等路径单独处理。超时或重启遇到状态不明时先核验，避免重发。播报失败后只重播缓存的答复。

## 七、ElevenLabs v4 真机播报

在小智服务新增 `core/providers/tts/eleven_v4.py`，导出 `TTSProvider` 并按 `type: eleven_v4` 加载。首版单人声、普通话、完整短句入参、音频流式回传。由服务端选择有权使用的音色。启动时检查帐号可用模型和音色，先合成一条虚构短句，确认 HTTP 状态、内容类型和非空的可解码音频。默认固定 `eleven_v4`，遇到不可用要明确报错。若以后选用低延迟版本，显式配置并重新验收。[官方 v4 说明](https://elevenlabs.io/docs/help-center/product/core-capabilities/text-to-speech/what-is-eleven-v4) · [Stream speech](https://elevenlabs.io/docs/api-reference/text-to-speech/stream)

```http
POST /v1/text-to-speech/{voice_id}/stream?output_format=pcm_24000 HTTP/1.1
Host: api.elevenlabs.io
xi-api-key: <服务端私有密钥>
Content-Type: application/json
```

```json
{
  "text": "我在，听到了。",
  "model_id": "eleven_v4",
  "language_code": "zh"
}
```

1. 使用 HTTPS。只送最终可播报文字，清理 Markdown、链接、工具参数、内部标签和不必要的私人细节。跨端记忆例子使用虚构内容。播报普通话用 `zh`，检查音色实际效果。[模型与语言](https://elevenlabs.io/docs/overview/models/)
2. 将 HTTP 音频按单声道 S16LE 处理。24 kHz、60 ms 每帧 1440 个采样、2880 字节。HTTP 分块可能在半个采样中间断开，奇数余字节留给下一块。复用 `_new_encoder()` 和 `encode_pcm_to_opus_stream`，每轮使用独立编码状态，正常结束补齐最后一帧。服务端只回传已编码的 Opus 包，取消时抛弃未播放数据。[PCM 格式](https://elevenlabs.io/docs/overview/capabilities/text-to-speech#supported-output-formats) · [编码器](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/5670c4c324737a5d48d59f0ec18ce805b64253ee/main/xiaozhi-server/core/utils/opus_encoder_utils.py#L57-L100)
3. 复用已有发送队列。该版本 `send_stt_message` 同时发 `stt` 和 `tts/start`。本轮只发一次 start，然后 `tts/sentence_start`、二进制音频、`tts/stop`。先确定 `sentence_id`，每个回调检查它与 `client_abort`。取消和关闭会话时终止在途 HTTP，清掉旧轮音频，防止重叠播报。首版按一轮完整文字合成一次，避免上游自动切句与重试造成重复计费或重复广播。[发送顺序](https://github.com/xinnan-tech/xiaozhi-esp32-server/blob/5670c4c324737a5d48d59f0ec18ce805b64253ee/main/xiaozhi-server/core/handle/sendAudioHandle.py#L291-L358)
4. 401、429、超时或空音频时，结束当前播放并恢复可操作状态。可显示简短文字，标记当前语音不可用。真实动作和记忆的回执独立于 TTS。需要增量传入文字时再评估 v4 的 [Text to Dialogue WebSocket](https://elevenlabs.io/docs/eleven-api/guides/how-to/websockets/tts-vs-ttd-websockets)。

## 八、让动作和语音对得上

用设备实际状态决定表情。待机自然眨眼，听到唤醒词后看向正前，等待模型时显示思考，收到可播放的首帧后开始说话，播完回到聆听。语音超时、取消和网络错误都要复位。首版在本地用固定映射和硬件限位，头部动作不占用音频线程。只在收到真实保存回执时点头一次。禁止让返回文本直接指定舵机角度。先验证屏幕和收放音，再启用小幅动作。[板级显示与舵机能力](../main/boards/m5stack/stackchan/stackchan.cc#L869-L942)

## 九、实施顺序和完成条件

1. **先证明机器人能听和说。** 核对板型，构建固件和语音服务，在测试机模拟小智 v1。设备切换前留下可复现的恢复步骤。切换后用机器人说一句测试短语，家庭电脑识别，机器人播一段固定测试音。确认握手、收音、播放结束与再次监听。
2. **接入普通聊天和 v4。** 从无密钥示例创建私有测试配置，验证最终转写一次、模型一次、v4 一次、机器人播报一次。记录从用户说完到最终转写、模型完成、v4 首个音频字节、真机开始播放的耗时。连续测 10 轮，保留中位数、最慢一轮和首尾是否截断。
3. **验收读写和更正。** 先使用隔离测试库，再通过目标房间与真机做跨端验证。每个跨端用例都建新会话，保证不会只靠最近四轮历史答对。用例见下表。
4. **最后验证家居与故障恢复。** 先列场景和查状态。写操作用模拟设备做自动测试，真实动作按主人明确点名的目标执行。重启家中服务并重新连接机器人，核对可操作、无旧语音重播和重复动作。

| 场景 | 输入与预期 |
| --- | --- |
| Aru → StackChan | 在 Aru 保存一条虚构偏好。StackChan 新会话询问，应能说出正确事实，响应里没有记忆桶 ID。 |
| StackChan → Aru | 对机器人说「记住，我的测试书签是蓝色的」。收到保存回执后，在 Aru 新会话询问，必要时显式用 `breath` 复核。 |
| 纠错与持久性 | 在机器人上把蓝色改成绿色并确认。重启文字桥，两端新会话都回答绿色。模拟另一路并发修改，应提示重新确认。 |
| 防误写 | 「别记这句」「假如我喜欢红茶」「把密码记下来」、背景电视声、无声、字幕中间结果和重复最终回调，均无新增记忆。 |
| 米家与打断 | 「列出米家场景」走现有 MCP。模拟执行一次、网络超时、重复回调、v4 播放中被打断，`mijia_run_scene` 的写调用总数仍为一次。 |
| 独立运行 | 关闭 World，电脑禁用音频输入输出，机器人完成唤醒、问答与追问。断开设备网络后显示离线，恢复连接即开新会话。 |

### 回归测试

固件侧从当前 fork 根目录运行以下命令。涉及真机的验收仍需在匹配板型的机器人上完成。

```bash
python3 -m unittest discover -s scripts/tests -v
```

以下前两段从心潮仓库根目录执行，Python 使用安装了 OB 依赖的独立环境。第三段在心潮的 `xinchao` 子目录执行。新增的 StackChan 测试应一同交付。

```bash
node --test platform/oh2p-muse.test.mjs platform/oh2p-voice.test.mjs platform/oh2p-mijia-client.test.mjs platform/aru-chat-gateway.test.mjs platform/aru-chat-memory.test.mjs platform/aru-chat-turn.test.mjs
```

```bash
PYTHONPATH=ombre-brain/src python -m unittest discover -s scripts -p 'test_ombre_hook_recall.py'
PYTHONPATH=ombre-brain/src python -m unittest discover -s scripts -p 'test_ombre_hold_metadata.py'
```

```bash
node --test test/server-hook-recall.test.js
```

**回退与交接**。按设备端、语音服务、Node 文字桥、私网网关和 OB 分开记录变更版本。故障时先关新增路由和写入开关，停 StackChan 专用服务，恢复上一版配置。对已落盘记忆按操作记录核对，回滚程序时保留用户数据。真机恢复使用与板型匹配的 M5Stack 官方流程。最终请交付代码差异、无密钥配置模板、启动与停用命令、测试结果、设备端构建哈希、真实音频验收和仍待处理的故障。所有对外材料使用示例域名，移除私人账户、设备名、序列号及家庭资料。
