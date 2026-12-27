**Language**: English | [简体中文](README.md)

# screenmemo-skill

An Agent skill for reading the screen history recorded by [ScreenMemo](https://github.com/changzheng7001/ScreenMemo) (screenshot memo + OCR) on Android devices.

Ask "what did I do in the last hour?" or "where was that page I saw earlier?" and it turns your screen history into a searchable timeline.

## How it works

ScreenMemo runs a **read-only MCP service** locally on the device, exposing 8 tools for screenshot segments, OCR text and evidence images. This skill:

- picks a channel (device loopback first, public tunnel as fallback)
- handles tunnel domain drift, token auth and SSE responses
- stitches the 5-minute OCR chunks into a readable timeline
- covers known pitfalls (AI summary not configured, empty app package, etc.)

## Quick start

```bash
export SCREENMEMO_MCP_URL="http://127.0.0.1:37621/mcp"
export SCREENMEMO_MCP_TOKEN="<your-token>"

python3 scripts/sm_client.py status
python3 scripts/sm_client.py context --start 1796870000000 --end 1796874000000 --ocr
```

Zero dependencies — Python 3 standard library only. See [SKILL.md](SKILL.md) for details.

## Two channels

| Channel | Endpoint | When to use |
|---|---|---|
| Device loopback | `http://127.0.0.1:<port>/mcp` | Preferred. Run inside the device's Linux environment, no public network needed |
| Public tunnel | `https://<tunnel-host>/mcp` | Fallback. Read the current host from `tunnel-url.txt` on the device |

Free tunnel domains change on every reconnect (and fall back from Cloudflare to tunnelmole on 429), so **any hard-coded domain will expire**. That's why the loopback channel comes first: it keeps working even when the tunnel is down.

## What it can do

A few real use cases:

- **"What did I do today?"** — a full timeline: which app at what time, and what you were doing.
- **"How many times did I open App X today, and for how long?"** — per-app counts and durations, counted from 5-second screenshots instead of sampled frames.
- **"Find that article I saw earlier"** — keyword search across screen history, with the original screenshot for every hit.
- **Recover lost text** — this recovered 11 lines of text lost from an input box out of 81 segments / 288 screenshots in about 3 minutes.

All data stays on the phone, read-only, never uploaded.

## Files

```
.
├── SKILL.md              # skill instructions (English, read by the Agent)
├── SKILL.zh.md           # Chinese version of the skill instructions
├── README.md
├── README.en.md
└── scripts/
    ├── sm_client.py      # zero-dependency MCP client
    └── sm_collect_app.py # batch-collect OCR samples for one app over a time window
```

## License

MIT
