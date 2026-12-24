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

## 脱敏说明

本仓库不包含任何真实凭证：

- Token、端口、隧道域名一律通过环境变量或设备本地文件注入
- 示例中的 IP、域名、Token 均为占位符
- 代码不写入日志、不缓存地址

## 文件

```
.
├── SKILL.md              # 技能正文（给 Agent 读）
├── README.md
└── scripts/
    ├── sm_client.py      # 零依赖 MCP 客户端
    └── sm_collect_app.py # 按 App 批量采集某时段 OCR
```

## License

MIT
