---
name: screenmemo
description: 读取本机 ScreenMemo（截屏备忘 + OCR）的数据：查看某个时间段内用户在手机上做了什么、按关键词检索历史屏幕内容、调取某条记录的 OCR 文本与取证截图。当用户问「我刚才/这一小时/今天在干什么」「帮我找一下之前看过的某个页面」「ScreenMemo 里关于 XX 的记录」时使用。
---

# ScreenMemo 读取技能

ScreenMemo 是一个在 Android 设备本地运行的截屏备忘工具：定时截屏 → OCR → 分段落库（SQLite）。本技能通过它自带的**只读 MCP 服务**把「屏幕历史」变成可检索的上下文。

## 一、先决定走哪条通道

服务端是本机的 `screenmemo-lan-mcp`，只监听设备回环地址，**云端不可直连**。两条通道按顺序尝试：

| 优先级 | 通道 | 做法 | 特点 |
|---|---|---|---|
| 1（首选） | 设备端直连 | 通过 `stepclaw.exec` 在设备 Linux 环境里执行 `curl http://127.0.0.1:<port>/mcp` | 不依赖任何公网域名，隧道断了也能用 |
| 2（兜底） | 公网隧道 | 云端直接用 `https://<tunnel-host>/mcp` | 需要隧道在线，域名会漂移 |

**永远先试通道 1。** 通道 2 只在无法下发设备命令时使用。

### 设备端下发命令的写法（避坑）

- `nodes(action=invoke, invokeCommand="stepclaw.exec", ...)` 的文档只列了 `ls/stat/find/mkdir/rm/mv/cp/read/write/edit`；真正跑 curl 要用**未写进文档的 `bash` 工具**，且 `command` 必须是 **argv 数组**：
  `{"tool":"bash","command":["sh","-c","curl ..."]}`（字符串会报 `command must be non-empty array`；直接写 curl 会被 `PLUGIN_REJECTED`）。
- `nodes` invoke **默认超时 5 秒**：批量拉 80+ 分段别在前台等，用 `nohup` 后台跑 + 轮询日志，或显式传 `invokeTimeoutMs`。
- Token 云端通常没注入：从 skill 目录下的 `.env`、App 内「设置 → MCP 服务 → 局域网 MCP 服务」页面、或 `openclaw mcp show ScreenMemo` 获取。
- 隧道状态不能只看 `tunnel-url.txt`（只是最后一次成功值），要**真的发一次请求**判断；隧道 429/失效时通道 1 仍然可用。

### 参数从哪来

| 参数 | 位置 | 说明 |
|---|---|---|
| `port` | 环境变量 `SCREENMEMO_PORT`，默认 `37621` | 设备端服务端口 |
| `token` | 环境变量 `SCREENMEMO_MCP_TOKEN` | 服务端 Bearer Token，勿写进仓库 |
| 隧道域名 | 设备上 `~/.local/bin/tunnel-url.txt` | 隧道每次重连都会变，**禁止使用历史值** |

> 仓库内不含任何真实 Token、域名、内网 IP。运行前由使用者通过环境变量注入。

## 二、判定服务是否在线

```
# 通道 1：在设备上执行
curl -s -m 5 -o /dev/null -w '%{http_code}' \
  -X POST "http://127.0.0.1:${SCREENMEMO_PORT:-37621}/mcp" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $SCREENMEMO_MCP_TOKEN" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}'
```

- `200` → 服务在线，可以继续。
- `401` → 服务在线但 Token 不对，别重试，直接告诉用户凭证失效。
- 连不上 / 超时 → ScreenMemo 服务没启动，或端口被改。让用户在 ScreenMemo 里重新开启「局域网 MCP 服务」。

隧道状态可读设备上的 `~/.local/bin/tunnel-status.txt` 判断（含每次重连的时间与结果）。

## 三、调用工具

`scripts/sm_client.py` 是零依赖客户端（仅标准库），兼容纯 JSON 与 `text/event-stream` 两种响应。

```bash
export SCREENMEMO_MCP_URL="http://127.0.0.1:37621/mcp"   # 通道 1（在设备上执行）
# export SCREENMEMO_MCP_URL="https://<tunnel-host>/mcp"  # 通道 2（在云端执行）
export SCREENMEMO_MCP_TOKEN="<token>"

python3 scripts/sm_client.py status                    # 服务 + 数据库状态
python3 scripts/sm_client.py recent --limit 20 --ocr    # 最近动态（带 OCR）
python3 scripts/sm_client.py context --start 1796870000000 --end 1796874000000 --ocr
python3 scripts/sm_client.py search "论文" --ocr
python3 scripts/sm_client.py shots "关键词" --ocr
python3 scripts/sm_client.py docs "关键词"
python3 scripts/sm_client.py segment 5746 --ocr
python3 scripts/sm_client.py images --segment 5746 --limit 3
python3 scripts/sm_client.py tools                      # 列出服务端工具
python3 scripts/sm_collect_app.py --app 小红书 --start <ms> --end <ms> --out out.json   # 按 App 批量捞某时段 OCR
```

时间参数一律是**毫秒时间戳**。回答「最近一小时」这类问题时，先取当前时间，往前推对应毫秒数。

### 服务端工具一览

| 工具 | 用途 | 关键参数 |
|---|---|---|
| `screenmemo_status` | 服务与数据库状态 | 无 |
| `list_recent_dynamics` | 最近的动态分段 | `limit` / `offset` / `include_ocr` |
| `search_dynamics` | 全文检索摘要、分类、结构化 JSON | `query` / 时间窗 / `include_ocr` |
| `get_dynamic_context` | 时间窗内的上下文（时间轴总结首选） | `start_time` / `end_time` / `include_ocr` |
| `get_segment` | 单条分段详情 | `segment_id` / `include_ocr` / `include_images` |
| `search_docs` | 日报、晨间洞察、周报、收藏、笔记 | `query` / `doc_type` |
| `search_screenshots` | 截图 OCR 与元数据 | `query` / 时间窗 / `include_ocr` |
| `get_evidence_images` | 取证截图（**唯一返回图片的工具**） | `segment_id` 或 `image_refs` / `limit` ≤ 5 |

## 四、回答问题的工作流

用户问「我刚才在干什么 / 这一小时做了什么」时：

1. `get_dynamic_context` 拉时间窗（带 `include_ocr=true`）。**默认 `limit=20`**：窗口内超过 20 段时会静默截断（只返回最早的 20 段），拉一整天要按时间分窗或显式传 `limit`（最大 100）。
2. 若返回的分段 `summary` 为空或报错（见下方「已知坑」），改用 `get_segment --ocr` 逐段取 OCR。
3. 按 `samples[].app_name` 归纳应用序列，按 `capture_time_text` 排出时间线。
4. 输出时给**时间区间 + 应用 + 具体在做什么**，不要贴原始 OCR 全文。
5. 要统计「某 App 今天用了几次 / 用了多久」，**不要只数 samples**（那是抽稀帧，约 20 秒一帧），改用 `search_screenshots` 按时间窗拉原始截图（约 5 秒一张），再按 `app_package_name` 过滤统计。

用户问「找一下之前某条内容」时：先 `search_dynamics`，命中不准再 `search_screenshots`（后者搜的是原始 OCR，召回更高但噪声更大）。

## 五、已知坑

- **`summary` 可能是 `AI error: AI base_url is empty`**：设备端 AI 摘要模型未配置。这不代表没数据——`samples`、OCR、`app_name` 仍然完整。**遇到该错误不要向用户报「没有记录」**，改用 OCR 路径。
- **`app_packages` 顶层字段常为空**：真实应用信息在 `samples[].app_package_name` / `app_name`。
- **分段是 5 分钟一块**，块内采样间隔约 20 秒。跨块连续活动需要相邻 `segment_id` 拼接。
- **隧道域名会漂移**：Cloudflare 免费隧道有 429 限流，设备端会自动回退到 tunnelmole。任何缓存过的域名都可能失效，必须现读 `tunnel-url.txt`。
- **`text/event-stream` 响应**：部分工具走 SSE 返回，客户端已处理；自己写 curl 时必须加 `Accept: application/json, text/event-stream`，否则拿不到 body。
- **`Authorization` 缺失会返回纯文本 `Unauthorized`**（不是 JSON），容易被误判为服务不可用。
- **`get_dynamic_context` 的 `limit` 默认 20**：窗口内分段多于 20 时只返回最早 20 条，容易被误判成「后面的时间没数据」。要么分窗（每 1–2 小时一次）、要么传 `limit`（最大 100）。
- **samples 是抽稀样本，不是全部截图**：分段内约 20 秒一帧、最多 15 帧；底层原始截图更密（约 5 秒一张）。用 samples 数帧会低估使用次数与时长。
- **`search_screenshots` 的 `query` 必填**：空字符串或空格会报 `query is required`；它只能按屏幕文字（FTS）搜候选，再自己按 `app_package_name` 过滤，不能直接按 App 列全量截图。

## 六、隐私边界

- 只读：服务端不提供写入、删除、修改接口。
- OCR 与截图默认不返回，必须显式 `include_ocr=true` / `get_evidence_images` 才取。
- 涉及全量遍历（整月、全库导出）时先与用户确认范围，分批进行。
- 输出给用户时复述「做了什么」，不要搬运屏幕上的私密原文（账号、金额、聊天原句）。

## 七、使用案例

以下命令都假设已 export 好 `SCREENMEMO_MCP_URL` / `SCREENMEMO_MCP_TOKEN`（通道 1 时在设备上跑）。

### 案例 1：「我今天都做了什么」— 一整天时间线
- 一天可能有 100+ 个分段，而 `get_dynamic_context` 默认 `limit=20`，一次拉全天只会拿到最早 20 条。按 1–2 小时分窗、每窗 `limit=100`：
```bash
python3 scripts/sm_client.py context --start <窗起点ms> --end <窗终点ms> --ocr --limit 100
```
- 逐段看 `samples[].app_name` 排时间线，相邻同 App 的段并成「时间段 + App + 在做什么（OCR 摘要）」。
- 窗口里没分段＝当时锁屏/息屏，不是「没有记录」；回复末尾交代覆盖范围（如「记录到 09:26，之后没采到」）。
- 示例输出：「07:15–07:43 微信；07:53 一本日记 + 豆包；07:58 得到大脑……」。

### 案例 2：「小红书今天打开过几次、用了多久」— 按 App 统计时长
- samples 是约 20 秒一帧的抽稀，**不能**拿来数次数/时长；要用原始截图（约 5 秒一张）：
```bash
python3 scripts/sm_client.py shots "关键词" --start <ms> --end <ms> --limit 100
```
- 在结果里按 `app_package_name`（如 `com.xingin.xhs`）过滤，`capture_time_text` 排序：连续的一段算 1 次，首末时差算停留时长。
- `query` 必填（空串报 `query is required`），且它是按 OCR 文字搜，不保证捞到该 App 每张图 → 多换几个相关关键词（笔记标题词 / 推送词）合并去重。
- 例：10:12:00–10:12:46 共 10 张 → 打开 1 次，约 46 秒。

### 案例 3：「帮我找一下之前看过的某篇文章 / 关于 XX 的记录」
```bash
python3 scripts/sm_client.py search "关键词" --ocr                              # 先查动态摘要
python3 scripts/sm_client.py shots "关键词" --ocr --start <ms> --end <ms>        # 不准再查原始 OCR（召回高、噪声大）
python3 scripts/sm_client.py images --segment 5746 --limit 3                    # 要看原图，≤5 张
```

### 案例 4：「那段时间到底在干什么」— 摘要不可用时的兜底
- `context` 的 `summary` 是 `AI error: AI base_url is empty` 时，直接看 OCR：
```bash
python3 scripts/sm_client.py segment 7581 --ocr
```

### 案例 5：日报 / 晨间洞察 / 周报 / 笔记
```bash
python3 scripts/sm_client.py docs "关键词"
python3 scripts/sm_client.py docs --type weekly "关键词"
```

### 案例 6：连不上先体检
- `python3 scripts/sm_client.py status` 看服务是否 running、端口是否 37621；
- HTTP 401 = Token 不对（别重试）；200 = 在线；
- 隧道域名会漂移，现读设备上的 `~/.local/bin/tunnel-url.txt`。

## 八、从截屏恢复丢失文本（实例：11 条输入）

1. 先确定线索所在 App 的包名（如 `com.easy.abroad` 出境易），用 `sm_collect_app.py --app <包名> --start ... --end ...` 分窗捞全时段，按包名过滤能砍掉 80%+ 干扰。
2. 找**锚点**缩候选：输入框/列表的行首序号 `^(\d{1,2})[.、)]`、标题关键词——序号比猜内容靠谱得多。
3. **相邻帧交叉比对**补全：屏幕滚动时同一段会在连续几帧重复出现，取覆盖最全的 6–8 帧拼起来，OCR 同音错字按上下文回填。
4. **按版式位置去噪**：键盘键位、候选词、侧栏标题、模型标签等固定位置/重复字符，肉眼一轮剔掉。
5. 交代覆盖率与不确定项（哪条没抓到、哪字是猜的）。

> 实测：81 个分段 / 288 张相关截图里 3 分钟还原 11 条输入，靠的就是截屏 OCR 的历史留存。
