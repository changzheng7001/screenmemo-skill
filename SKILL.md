---
name: screenmemo
description: Read data recorded by the local ScreenMemo app (screenshot memo + OCR) - see what the user did on the phone during a time range, search past screen content by keyword, and fetch the OCR text or evidence screenshots of a segment. Use it when the user asks "what was I just doing / doing this hour / today", "find that page I saw earlier", or "the ScreenMemo record about XX".
---

> 中文版见 [SKILL.zh.md](SKILL.zh.md)

# ScreenMemo Reader Skill

ScreenMemo is a screenshot-memo tool that runs locally on Android: periodic screenshots -> OCR -> stored in segments (SQLite). This skill turns "screen history" into searchable context through its built-in **read-only MCP service**.

## 1. Pick a channel first

The server is the local `screenmemo-lan-mcp`; it listens on the device loopback only, so **the cloud cannot connect directly**. Try the two channels in order:

| Priority | Channel | How | Notes |
|---|---|---|---|
| 1 (preferred) | Device loopback | Run `curl http://127.0.0.1:<port>/mcp` inside the device Linux env via `stepclaw.exec` | No public domain needed; works even when the tunnel is down |
| 2 (fallback) | Public tunnel | From the cloud use `https://<tunnel-host>/mcp` | Needs a live tunnel; the domain drifts |

**Always try channel 1 first.** Use channel 2 only when device commands cannot be dispatched.

### Dispatching commands on the device (pitfalls)

- The docs for `nodes(action=invoke, invokeCommand="stepclaw.exec", ...)` only list `ls/stat/find/mkdir/rm/mv/cp/read/write/edit`; to actually run curl you need the **undocumented `bash` tool**, and `command` must be an **argv array**:
  `{"tool":"bash","command":["sh","-c","curl ..."]}` (a string fails with `command must be non-empty array`; a bare curl gets `PLUGIN_REJECTED`).
- `nodes` invoke **times out after 5 s by default**: do not wait in the foreground for 80+ segments - run in the background with `nohup` and poll the log, or pass `invokeTimeoutMs` explicitly.
- The token is usually not injected in the cloud: get it from `.env` in the skill directory, the app's "Settings -> MCP service -> LAN MCP service" page, or `openclaw mcp show ScreenMemo`.
- Do not judge tunnel health from `tunnel-url.txt` alone (it is only the last successful value) - **actually send a request**; channel 1 still works when the tunnel is 429/down.

### Where the parameters come from

| Parameter | Location | Notes |
|---|---|---|
| `port` | env `SCREENMEMO_PORT`, default `37621` | device-side service port |
| `token` | env `SCREENMEMO_MCP_TOKEN` | server Bearer token, never commit it |
| tunnel host | device `~/.local/bin/tunnel-url.txt` | changes on every reconnect, **never use a stale value** |

> The caller injects the address and token via environment variables before running.

## 2. Check whether the service is alive

```
# channel 1: run on the device
curl -s -m 5 -o /dev/null -w '%{http_code}' \
  -X POST "http://127.0.0.1:${SCREENMEMO_PORT:-37621}/mcp" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $SCREENMEMO_MCP_TOKEN" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}'
```

- `200` -> service is up, continue.
- `401` -> service is up but the token is wrong; do not retry, tell the user the credential is invalid.
- No response / timeout -> ScreenMemo is not running or the port changed. Ask the user to re-enable "LAN MCP service" in ScreenMemo.

Tunnel health can also be read from `~/.local/bin/tunnel-status.txt` on the device (time and result of each reconnect).

## 3. Call the tools

`scripts/sm_client.py` is a zero-dependency client (stdlib only) that handles both plain JSON and `text/event-stream` responses.

```bash
export SCREENMEMO_MCP_URL="http://127.0.0.1:37621/mcp"   # channel 1 (run on the device)
# export SCREENMEMO_MCP_URL="https://<tunnel-host>/mcp"  # channel 2 (run from the cloud)
export SCREENMEMO_MCP_TOKEN="<token>"

python3 scripts/sm_client.py status                    # service + database status
python3 scripts/sm_client.py recent --limit 20 --ocr    # latest segments (with OCR)
python3 scripts/sm_client.py context --start 1796870000000 --end 1796874000000 --ocr
python3 scripts/sm_client.py search "thesis" --ocr
python3 scripts/sm_client.py shots "keyword" --ocr
python3 scripts/sm_client.py docs "keyword"
python3 scripts/sm_client.py segment 5746 --ocr
python3 scripts/sm_client.py images --segment 5746 --limit 3
python3 scripts/sm_client.py tools                      # list server tools
python3 scripts/sm_collect_app.py --app com.xingin.xhs --start <ms> --end <ms> --out out.json   # batch-collect OCR for one app
```

Time arguments are always **millisecond timestamps**. For "the last hour", take the current time and subtract the corresponding milliseconds.

### Server tools

| Tool | Purpose | Key args |
|---|---|---|
| `screenmemo_status` | service and database status | none |
| `list_recent_dynamics` | latest dynamic segments | `limit` / `offset` / `include_ocr` |
| `search_dynamics` | full-text search over summaries, categories, structured JSON | `query` / time range / `include_ocr` |
| `get_dynamic_context` | context within a time range (first choice for timeline summaries) | `start_time` / `end_time` / `include_ocr` |
| `get_segment` | details of one segment | `segment_id` / `include_ocr` / `include_images` |
| `search_docs` | daily reports, morning insights, weekly reports, favorites, notes | `query` / `doc_type` |
| `search_screenshots` | screenshot OCR and metadata | `query` / time range / `include_ocr` |
| `get_evidence_images` | evidence screenshots (**the only tool that returns images**) | `segment_id` or `image_refs` / `limit` <= 5 |

## 4. Answering workflow

When the user asks "what was I just doing / what did I do this hour":

1. Call `get_dynamic_context` for the time range (with `include_ocr=true`). **`limit` defaults to 20**: if the window has more than 20 segments it silently truncates (returns the earliest 20). For a whole day, split the range into windows or pass `limit` explicitly (max 100).
2. If the returned `summary` is empty or an error (see "Known pitfalls"), fall back to `get_segment --ocr` per segment.
3. Order the timeline by `capture_time_text`, grouping app runs from `samples[].app_name`.
4. Report **time range + app + what was going on**; do not paste raw OCR text.
5. To count "how many times / how long did the user use app X today", **do not count samples** (they are subsampled, about one per 20 s). Use `search_screenshots` over the time range for raw screenshots (about one per 5 s), then filter by `app_package_name`.

When the user asks "find something I saw earlier": try `search_dynamics` first; if it misses, use `search_screenshots` (it searches raw OCR: better recall, more noise).

## 5. Known pitfalls

- **`summary` may be `AI error: AI base_url is empty`**: the device-side AI summary model is not configured. That does not mean there is no data - `samples`, OCR and `app_name` are still complete. **Never tell the user "no records"** because of this; use the OCR path.
- **`app_packages` (top level) is usually empty**: the real app info is in `samples[].app_package_name` / `app_name`.
- **Segments are 5-minute blocks** with about one sample per 20 s. Continuous activity across blocks needs adjacent `segment_id`s stitched together.
- **Tunnel domains drift**: the free Cloudflare tunnel is rate-limited (429) and the device falls back to tunnelmole. Any cached domain may be stale - always read `tunnel-url.txt` fresh.
- **`text/event-stream` responses**: some tools answer over SSE; the client handles it. In hand-written curl you must add `Accept: application/json, text/event-stream` or you get no body.
- **Missing `Authorization` returns plain-text `Unauthorized`** (not JSON), easily mistaken for a dead service.
- **`get_dynamic_context` has `limit` default 20**: windows with more than 20 segments only return the earliest 20, easily mistaken for "no data later". Split the range (every 1-2 hours) or pass `limit` (max 100).
- **samples are subsampled, not all screenshots**: about one frame per 20 s within a segment, at most 15. Raw screenshots are denser (about one per 5 s). Counting samples will underestimate usage count and duration.
- **`search_screenshots` requires `query`**: an empty string or a space returns `query is required`. It can only search candidates by on-screen text (FTS); filter by `app_package_name` yourself - it cannot list all screenshots of an app.

## 6. Privacy boundaries

- Read-only: the server offers no write, delete or modify API.
- OCR and screenshots are not returned by default; you must explicitly set `include_ocr=true` / call `get_evidence_images`.
- For full sweeps (a whole month, exporting the whole database), confirm the scope with the user first and work in batches.
- When answering, paraphrase "what was done"; do not quote private on-screen content verbatim (accounts, amounts, chat lines).

## 7. Recovering lost text from screenshots (case: 11 lines recovered)

1. Identify the package of the app where the text was lost (e.g. `com.easy.abroad`), then collect the whole time range in windows with `sm_collect_app.py --app <package> --start ... --end ...`; filtering by package cuts 80%+ of the noise.
2. Find **anchors** to narrow candidates: leading list numbers `^(\d{1,2})[.、)]`, title keywords - numbers are far more reliable than guessing content.
3. **Cross-compare adjacent frames**: when the screen scrolls, the same text repeats in consecutive frames; stitch the 6-8 most complete frames, and fix OCR homophone errors from context.
4. **Drop noise by layout position**: keyboard rows, candidate words, sidebar titles, model labels - fixed positions and repeated characters, easy to strip visually.
5. State coverage and uncertainties (which item was missed, which character was guessed).

> Measured: 11 lines of input recovered in 3 minutes from 81 segments / 288 related screenshots, purely from the retained screenshot OCR.
