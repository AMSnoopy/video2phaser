#!/usr/bin/env python3
# coding: utf-8
"""本地试玩服务器（只绑 127.0.0.1）。ES 模块和 JSON 不能靠双击打开，要用它起一个本地地址。

用法：
  python serve.py --project <游戏目录> [--port 8768]

打开后：
  ?muted=1   静音调试（声音照常"播完"，时序不变）
  ?lang=en   临时切换语言

发出去的每个文件都带 Cache-Control: no-store：改了代码刷新就是新的，不会被浏览器缓存的旧模块骗。
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        SimpleHTTPRequestHandler.end_headers(self)


def make_server(root, port=8768):
    """root 是游戏目录；port 给 0 时由系统挑一个空闲端口（自测用）。"""
    handler = partial(Handler, directory=str(root))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    ap = argparse.ArgumentParser(description="在浏览器试玩生成的游戏（仅本机）")
    ap.add_argument("--project", default=".", help="游戏目录（含 index.html）")
    ap.add_argument("--port", type=int, default=8768)
    args = ap.parse_args()
    root = Path(args.project).resolve()
    if not (root / "index.html").is_file():
        ap.exit(1, "游戏目录里没有 index.html：%s\n" % root)
    try:
        with make_server(root, args.port) as server:
            print("打开 http://127.0.0.1:%d/ 试玩（?muted=1 静音，?lang=en 切语言）；按 Ctrl+C 结束。" % args.port,
                  flush=True)
            server.serve_forever()
    except OSError as e:
        ap.exit(1, "无法启动：%s。端口占用时换端口：--port %d\n" % (e, args.port + 1))


if __name__ == "__main__":
    raise SystemExit(main())
