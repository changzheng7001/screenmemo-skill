#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ScreenMemo MCP 只读客户端（streamable-http）。

不依赖任何 MCP SDK，只做三件事：
  1) initialize 拿到会话
  2) notifications/initialized 完成握手
  3) tools/call 调用指定工具

认证与地址全部走环境变量，不落盘、不硬编码：
  SCREENMEMO_MCP_URL    形如 https://<tunnel-host>/mcp
  SCREENMEMO_MCP_TOKEN  Bearer Token（可选，服务端未开启鉴权时留空）

用法示例：
  python3 sm_client.py status
  python3 sm_client.py recent --limit 20
  python3 sm_client.py recent --limit 10 --ocr
  python3 sm_client.py context --start 1765 --end 1766 --ocr
  python3 sm_client.py search "关键字" --ocr
  python3 sm_client.py shots "关键字"
  python3 sm_client.py docs "关键字"
  python3 sm_client.py segment 123 --ocr
  python3 sm_client.py images --segment 123 --limit 3
  python3 sm_client.py raw list_tools
  python3 sm_client.py raw screenmemo_status --args '{}'
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

DEFAULT_TIMEOUT = 30


def _url():
    url = os.environ.get("SCREENMEMO_MCP_URL", "").strip()
    if not url:
        sys.exit("缺少环境变量 SCREENMEMO_MCP_URL（形如 https://<host>/mcp）")
    return url


def _headers(session_id=None):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2024-11-05",
    }
    token = os.environ.get("SCREENMEMO_MCP_TOKEN", "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token
    if session_id:
        headers["mcp-session-id"] = session_id
    return headers


def _parse_body(raw, content_type):
    """兼容纯 JSON 与 text/event-stream 两种返回。"""
    text = raw.decode("utf-8", "replace").strip()
    if not text:
        return None
    if "event-stream" in (content_type or "") or text.startswith("event:") or "\ndata:" in text:
        payloads = []
        for block in text.replace("\r\n", "\n").split("\n\n"):
            data_lines = [ln[5:].strip() for ln in block.split("\n") if ln.startswith("data:")]
            if data_lines:
                payloads.append("\n".join(data_lines))
        for item in reversed(payloads):
            try:
                return json.loads(item)
            except json.JSONDecodeError:
                continue
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"_raw": text}


def _post(payload, session_id=None, timeout=DEFAULT_TIMEOUT):
    url = _url()
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=_headers(session_id), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sid = resp.headers.get("mcp-session-id") or session_id
            return _parse_body(resp.read(), resp.headers.get("Content-Type")), sid
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        hint = ""
        if exc.code in (401, 403):
            hint = "（鉴权失败：检查 SCREENMEMO_MCP_TOKEN 是否与服务端一致）"
        elif exc.code == 404:
            hint = "（路径不对：MCP 端点通常以 /mcp 结尾）"
        elif exc.code in (502, 530):
            hint = "（隧道不通：手机端 ScreenMemo 服务或隧道已断开，见 SKILL.md「隧道漂移」）"
        sys.exit("HTTP %s %s%s\n%s" % (exc.code, exc.reason, hint, body[:500]))
    except urllib.error.URLError as exc:
        sys.exit("连接失败：%s（检查隧道域名是否仍是当前地址）" % exc.reason)


def connect():
    """初始化会话，返回 (session_id)。"""
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "screenmemo-skill", "version": "1.0.0"},
        },
    }
    resp, sid = _post(payload)
    if not resp or "result" not in resp:
        sys.exit("initialize 失败：%s" % json.dumps(resp, ensure_ascii=False)[:500])
    try:
        _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
    except SystemExit:
        pass  # 部分服务端不校验该通知
    return sid


def call_tool(name, arguments=None, session_id=None):
    sid = session_id or connect()
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    }
    resp, _ = _post(payload, sid)
    if resp is None:
        sys.exit("空响应（隧道半通或服务重启中，稍后重试）")
    if "error" in resp:
        sys.exit("工具报错：%s" % json.dumps(resp["error"], ensure_ascii=False))
    return resp.get("result", resp)


def list_tools(session_id=None):
    sid = session_id or connect()
    payload = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "tools/list", "params": {}}
    resp, _ = _post(payload, sid)
    if resp is None:
        sys.exit("空响应")
    return resp.get("result", resp)


def _unwrap(result):
    """把 MCP 的 content/structuredContent 统一成可打印的对象。"""
    if isinstance(result, dict):
        if "structuredContent" in result:
            return result["structuredContent"]
        content = result.get("content")
        if isinstance(content, list):
            texts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
            if len(texts) == 1:
                try:
                    return json.loads(texts[0])
                except json.JSONDecodeError:
                    return texts[0]
            if texts:
                return "\n".join(texts)
    return result


def main():
    ap = argparse.ArgumentParser(description="ScreenMemo MCP 只读客户端")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="服务与数据库状态")
    sub.add_parser("tools", help="列出服务端工具")

    p = sub.add_parser("recent", help="最近动态")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--ocr", action="store_true")

    p = sub.add_parser("search", help="检索动态摘要/分类/结构化 JSON")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--start", type=int)
    p.add_argument("--end", type=int)
    p.add_argument("--ocr", action="store_true")

    p = sub.add_parser("context", help="按时间窗口取上下文（毫秒时间戳）")
    p.add_argument("--start", type=int, required=True)
    p.add_argument("--end", type=int, required=True)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--ocr", action="store_true")

    p = sub.add_parser("segment", help="按 segment_id 取单条")
    p.add_argument("segment_id", type=int)
    p.add_argument("--ocr", action="store_true")
    p.add_argument("--images", action="store_true")

    p = sub.add_parser("docs", help="检索日报/晨间洞察/周报/收藏/笔记")
    p.add_argument("query")
    p.add_argument("--type", dest="doc_type")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--offset", type=int, default=0)

    p = sub.add_parser("shots", help="检索截图 OCR 与元数据")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--start", type=int)
    p.add_argument("--end", type=int)
    p.add_argument("--ocr", action="store_true")

    p = sub.add_parser("images", help="取取证图片（唯一返回图片的工具）")
    p.add_argument("--segment", type=int)
    p.add_argument("--refs", nargs="*")
    p.add_argument("--limit", type=int, default=3)

    p = sub.add_parser("raw", help="直接调用任意工具")
    p.add_argument("tool")
    p.add_argument("--args", default="{}")

    args = ap.parse_args()
    sid = connect()

    if args.cmd == "tools":
        out = list_tools(sid)
    elif args.cmd == "status":
        out = _unwrap(call_tool("screenmemo_status", {}, sid))
    elif args.cmd == "recent":
        out = _unwrap(call_tool("list_recent_dynamics", {
            "limit": args.limit, "offset": args.offset, "include_ocr": args.ocr}, sid))
    elif args.cmd == "search":
        a = {"query": args.query, "limit": args.limit, "offset": args.offset, "include_ocr": args.ocr}
        if args.start is not None:
            a["start_time"] = args.start
        if args.end is not None:
            a["end_time"] = args.end
        out = _unwrap(call_tool("search_dynamics", a, sid))
    elif args.cmd == "context":
        out = _unwrap(call_tool("get_dynamic_context", {
            "start_time": args.start, "end_time": args.end,
            "limit": args.limit, "include_ocr": args.ocr}, sid))
    elif args.cmd == "segment":
        a = {"segment_id": args.segment_id, "include_ocr": args.ocr, "include_images": args.images}
        out = _unwrap(call_tool("get_segment", a, sid))
    elif args.cmd == "docs":
        a = {"query": args.query, "limit": args.limit, "offset": args.offset}
        if args.doc_type:
            a["doc_type"] = args.doc_type
        out = _unwrap(call_tool("search_docs", a, sid))
    elif args.cmd == "shots":
        a = {"query": args.query, "limit": args.limit, "offset": args.offset, "include_ocr": args.ocr}
        if args.start is not None:
            a["start_time"] = args.start
        if args.end is not None:
            a["end_time"] = args.end
        out = _unwrap(call_tool("search_screenshots", a, sid))
    elif args.cmd == "images":
        a = {"limit": args.limit}
        if args.segment:
            a["segment_id"] = args.segment
        if args.refs:
            a["image_refs"] = args.refs
        out = _unwrap(call_tool("get_evidence_images", a, sid))
    elif args.cmd == "raw":
        out = _unwrap(call_tool(args.tool, json.loads(args.args), sid))
    else:
        sys.exit("未知子命令")

    if isinstance(out, (dict, list)):
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(out)


if __name__ == "__main__":
    main()
