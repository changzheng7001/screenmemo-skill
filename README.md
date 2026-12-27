**语言**: 简体中文 | [English](README.en.md)

# screenmemo-skill

读取 Android 设备上 [ScreenMemo](https://github.com/changzheng7001/ScreenMemo)（截屏备忘 + OCR）历史数据的 Agent 技能包。

回答「我这一小时在做什么」「之前看过的那个页面在哪」这类问题时，把屏幕历史变成可检索的时间线。

## 核心思路

ScreenMemo 在设备本地跑一个**只读 MCP 服务**，把截屏分段、OCR 文本、取证图片以 8 个工具暴露出来。本技能负责：

- 选通道（设备回环直连优先，公网隧道兜底）
- 处理隧道域名漂移、Token 鉴权、SSE 响应
- 把「5 分钟一块的 OCR」拼成人能读的时间线
- 兜住已知坑（AI 摘要未配置、应用包名为空等）

## 快速开始

```bash
export SCREENMEMO_MCP_URL="http://127.0.0.1:37621/mcp"
export SCREENMEMO_MCP_TOKEN="<your-token>"

python3 scripts/sm_client.py status
python3 scripts/sm_client.py context --start 1796870000000 --end 1796874000000 --ocr
```

零依赖，只需要 Python 3 标准库。详细用法见 [SKILL.md](SKILL.md)。

## 两条通道

| 通道 | 地址 | 何时用 |
|---|---|---|
| 设备端直连 | `http://127.0.0.1:<port>/mcp` | 首选。在设备 Linux 环境里执行，不走公网 |
| 公网隧道 | `https://<tunnel-host>/mcp` | 兜底。域名现读设备上的 `tunnel-url.txt` |

免费隧道的域名每次重连都会变（Cloudflare 429 限流时还会自动回退到 tunnelmole），所以**任何写死的域名都会过期**。这也是设备端直连被排在首选的原因：隧道挂了照样能读。

## 它能做什么

几个真实用法：

- **「我今天都做了什么？」** — 按时间排出一条完整时间线：几点到几点在哪个 App、在干什么。
- **「小红书今天打开过几次、用了多久？」** — 按 App 统计次数和时长，截图 5 秒一张，不靠抽样估。
- **「帮我找之前看过的那篇文章」** — 按关键词检索历史屏幕，命中就能调出当时的截图。
- **找回写丢的文字** — 实测从 81 个分段 / 288 张截图里，3 分钟还原了输入框里丢掉的 11 条内容。

数据都在手机本地，只读，不上云。

## 文件

```
.
├── SKILL.md              # 技能正文（英文，给 Agent 读）
├── SKILL.zh.md           # 技能正文中文版
├── README.md
├── README.en.md          # English
└── scripts/
    ├── sm_client.py      # 零依赖 MCP 客户端
    └── sm_collect_app.py # 按 App 批量采集某时段 OCR
```

## License

MIT
