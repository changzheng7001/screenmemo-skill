#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 App 批量采集 ScreenMemo 某时间段的 OCR 线段样本。

用途：解决「把某段时间里某个 App 的截图全捞出来」这种高频需求——
例如「找回我在 XX App 里写丢的 11 条文字」。
按 1~2 小时分窗遍历 get_dynamic_context，自动翻页，按 app_package_name /
app_name 过滤，把命中的 sample（含 OCR）落成 JSON。

用法：
  python3 sm_collect_app.py --app com.xingin.xhs --start 1798041600000 --end 1798127999000
  python3 sm_collect_app.py --app 小红书 --start ... --end ... --out xhs.json
  python3 sm_collect_app.py --app com.easy.abroad --start ... --end ... --chunk 3600000

认证与地址走环境变量（同 sm_client.py）：
  SCREENMEMO_MCP_URL / SCREENMEMO_MCP_TOKEN
"""
import argparse
import json
import sys

from sm_client import _unwrap, call_tool, connect


def collect(app, start, end, chunk_ms, limit):
    sid = connect()
    segs = {}
    cur = start
    while cur < end:
        stop = min(cur + chunk_ms, end)
        out = _unwrap(call_tool("get_dynamic_context", {
            "start_time": cur, "end_time": stop,
            "limit": limit, "include_ocr": True,
        }, sid))
        items = (out or {}).get("items", []) if isinstance(out, dict) else []
        for seg in items:
            segs[seg.get("segment_id")] = seg
        if len(items) >= limit:
            # 窗口内被 limit 截断：从最后一条之后接着拉，避免漏段
            last_end = max(int(s.get("end_time") or 0) for s in items)
            cur = max(last_end + 1, cur + 1)
        else:
            cur = stop
    hits = []
    for seg in sorted(segs.values(), key=lambda s: s.get("start_time") or 0):
        for smp in seg.get("samples") or []:
            pkg = smp.get("app_package_name") or ""
            name = smp.get("app_name") or ""
            if app == pkg or app in pkg or app in name:
                hits.append({
                    "segment_id": seg.get("segment_id"),
                    "capture_time_text": smp.get("capture_time_text"),
                    "app_name": name,
                    "app_package_name": pkg,
                    "file_path": smp.get("file_path"),
                    "image_ref": smp.get("image_ref"),
                    "ocr_text": smp.get("ocr_text"),
                })
    hits.sort(key=lambda x: x.get("capture_time_text") or "")
    return segs, hits


def main():
    ap = argparse.ArgumentParser(description="按 App 批量采集 ScreenMemo OCR 样本")
    ap.add_argument("--app", required=True, help="应用包名（com.xingin.xhs）或应用名（小红书）")
    ap.add_argument("--start", type=int, required=True, help="开始毫秒时间戳")
    ap.add_argument("--end", type=int, required=True, help="结束毫秒时间戳")
    ap.add_argument("--chunk", type=int, default=7200000, help="分窗大小（毫秒，默认 2 小时）")
    ap.add_argument("--limit", type=int, default=100, help="每窗 get_dynamic_context 的 limit（最大 100）")
    ap.add_argument("--out", help="结果写入的 JSON 文件（默认打印到 stdout）")
    args = ap.parse_args()

    segs, hits = collect(args.app, args.start, args.end, args.chunk, args.limit)
    meta = {"app": args.app, "start": args.start, "end": args.end,
            "segments_scanned": len(segs), "hits": len(hits)}
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "items": hits}, f, ensure_ascii=False, indent=2)
        print("scanned %d segments, %d hits -> %s" % (len(segs), len(hits), args.out), file=sys.stderr)
    else:
        print(json.dumps({"meta": meta, "items": hits}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
