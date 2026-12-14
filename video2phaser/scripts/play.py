#!/usr/bin/env python3
# coding: utf-8
"""无头试玩：起一个无头浏览器，照"步骤表"用真实的鼠标或触摸事件玩这个游戏，顺手把证据留下。

用法：
  python play.py --project <游戏目录> [--steps 步骤表.json] [--out <目录>] [--size 1280x720] [--dpr 1]
                 [--touch] [--muted] [--lang zh-Hans] [--chrome <浏览器的路径>] [--timeout 30] [--max-run 900]
  python play.py --url http://127.0.0.1:8768/ [--steps 步骤表.json] [--out <目录>] ...

不给 --steps 时只"看一眼"：等游戏起来，截一张图，列出当前画面上每样看得见的东西（能不能点、多大、在哪），报有没有报错。
第一次接手一个游戏先这样看一眼：步骤表里的 find 就照着它给的写。

边看边点（会话模式）——像人一样玩：截一张图，看了，再决定点哪。每次调用接着上一回的画面往下走，不刷新：
  python play.py --project <游戏目录> --session <会话目录> --steps 第1份.json --muted    # 第一次调用把浏览器起在后台
  python play.py --session <会话目录> --steps 第2份.json                              # 之后不用再给 --project
  python play.py --session <会话目录> --end                                          # 玩完了：关浏览器，写 play-result.json
截图在 <会话目录>/shots/，每份步骤表的经过在同名的 .log 里（前台也照样打出来）。后台这么多秒没有新的步骤会自己收摊（--max-idle）。
不知情的试玩员做冷启动要用它：人不会提前写好"等几秒再点哪"，看到提示才点。

要装了 Chrome 或 Edge（Windows 上一般都有 Edge）；其余只用 Python 标准库。给 --project 时自己起本地服务，用完就关，
不用先开 serve.py。--dpr 2 --size <设计分辨率的 2 倍> 就是在高像素密度的屏幕上看。--touch 是用手指点，不是鼠标。

每次都写 <out>/play-result.json（检查、报错、没反应的点击、用了不存在的贴图的东西、每一步的经过）。退出码：0 全部通过；1 有检查没过、页面报错、
加载失败、访问了外部地址、画面上有黑块，或者没等到该等的东西；2 是工具或环境的问题（找不到浏览器、游戏没起来）。
每截一张图都顺手查一遍：画面上有没有东西用了不存在的贴图（框架不报错，只显示成黑块，彩纸、星星这类最容易中）。
有就当场打一行 ⚠，记进结果的 missingTextures，这一次算没通过。
list 和 tapObj 还会量每样能点的东西：看得见的那一块里有多少点得中。正中间点不中的当场打一行 ⚠，记进结果的 hitMismatches
（tapObj 自己会换一个点得中的角落去点，步骤表照样通过——不报出来的话，这种"人点了没反应"的问题看不出来）。
证据不覆盖：同名的截图、连拍再跑一次会自动加 -2、-3（改前改后的对照就是这么留下的）；上一次的结果挪成 play-result-N.json
（N 越大越新），play-result.json 永远是最近这一次。
跑满 --max-run 秒（默认 900）会自己停下，不会一直挂着。

步骤表是一个 JSON 数组，一项一步。坐标都是设计分辨率里的（config.js 的 GAME，不是画布尺寸）。
游戏要把 Phaser 的实例挂在 window.game 上（模板已经这样）；没挂的只能用 tapCss。
--steps 可以给几个，按顺序接起来：进游戏、跳示范这种每张步骤表都要的开头，单独写一个文件，各剧本前面接一份。

  {"log": "第 2 关开始"}                          打一行字，给输出做记号
  {"wait": 800}                                   等 800 毫秒
  {"until": "js 条件", "timeout": 20000}          等到条件成立（每 100 毫秒看一次）；等不到就停。加 "optional": true 则等不到也往下走
                                                  （也可以写成 {"until": {"js": "…", "timeout": 20000, "optional": true}}，一样）
  {"shot": "开始画面", "quarter": true}         截图 → <out>/开始画面.png；quarter 为真时另存一张缩到四分之一的（也可以写成
                                                  {"shot": {"name": "开始画面", "quarter": true}}）。每一步里写错的选项会直接报错，不会被悄悄忽略
  {"tap": [640, 520]}                             按设计坐标点一下（"hold": 毫秒，按久一点）
  {"tapCss": [320, 240]}                          按页面坐标点一下
  {"tapObj": {"scene": "Start", "find": "s.hudInner.list[0]"}}
                                                  点游戏里的一样东西。find 是一段 js，s 是这个场景，要返回那样东西（list 步骤会给每样东西一个
                                                  编号，写 "find": "__play.reg[3]" 也行）。它在哪、有没有被盖住，用 Phaser 自己的判定算。
                                                  选项："at": [dx, dy] 往旁边偏一点；"corner": "br" 点角落（tl tr bl br）；"settle": true 先暂停补间再点（会动的东西）；
                                                  "hold": 毫秒 按住久一点（长按），也可以写在这一步的上层：{"tapObj": {…}, "hold": 1100}
  {"drag": {"from": [200, 300], "to": [500, 300], "ms": 400}}
                                                  按住拖过去再松手（设计坐标）。拖一样东西：{"dragObj": {"scene": "Play", "find": "…", "to": [x, y], "ms": 400}}
  {"list": "Play"}                               列出这个场景里看得见的东西：能不能点、多大、在哪、写了什么字；
                                                  文字和能点的东西伸出了画面、文字离边不到 24 像素，会标 ⚠；
                                                  能点的东西正中间点不中、或者一大块点不中（点击区和画面对不上），也会标 ⚠
  {"react": "Start"}                             把这个场景里能点的东西挨个点一遍，报每一下：游戏收没收下、多久它那块画面变了、多久响了。
                                                  跳过几样、每样之间等多久：{"react": {"scene": "Start", "skip": ["返回"], "ms": 700}}
  {"sounds": true}                               现在正在响的声音（键、是不是循环、已经播了多久）
  {"record": {"name": "跳", "ms": 1500, "do": {"tapObj": {"scene": "Play", "find": "s.hero"}}}}
                                                  连拍：先开录，做 do 那一步（也可以是一串步骤），再录满 ms 毫秒。存下最多 24 帧（按下之后的前 600 毫秒密一些），
                                                  每一帧是按下之后的第几毫秒都打出来；装了 ffmpeg 再拼一张总览图。用来看动作的过程：分几段、各多久
  {"eval": "js"}                                 算一段 js，把结果打出来
  {"check": "进了结束界面", "is": "js 条件"}       记一条检查：过了 PASS，没过 FAIL
  {"resize": [800, 450]}                         改窗口大小
  {"reload": true}                               刷新页面，重新等游戏起来
  {"loop": {"until": "js 条件", "do": [ … ], "max": 30}}     until 也可以写成 {"js": "…"}
                                                  每轮先看 until，成立就停；不成立做一遍 do。循环到第几轮在 __play.iter 里
  {"if": "js 条件", "then": [ … ], "else": [ …]}  按条件走哪一支

每点一下都会报四样：游戏收没收下（Phaser 的 gameobjectdown）、它自己那块画面多久变了、画面别处多久变了、多久响了。
四样都没有的记成"没反应的点击"。这是找问题的线索，不算检查没过：全屏的透明热区点了本来就不会变。
js 条件里可以用 window.game 和 __play：__play.scene('Play') 取场景，__play.active('Play') 看它在不在前台，
__play.iter 是循环到第几轮。
"""
import argparse
import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, urlsplit

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

LOCAL = {"127.0.0.1", "localhost", "::1", "[::1]"}
STEP_KEYS = ["log", "wait", "until", "shot", "tap", "tapCss", "tapObj", "drag", "dragObj", "list", "react", "sounds",
             "record", "eval", "check", "resize", "reload", "loop", "if"]
# 每一种步骤，除了它自己那一项，还认哪几项写在同一层。别的写法一律报错：写错的选项不能被悄悄忽略
# （实测：{"shot": "x", "quarter": true} 里的 quarter 被忽略，缩到四分之一的截图一张都没出，写的人不知道）。
SIBLING = {"until": ("timeout", "optional"), "shot": ("quarter", "name"), "tap": ("hold", "note"), "tapCss": ("hold", "note"),
           "tapObj": ("note", "hold"), "drag": ("note",), "dragObj": ("note",), "record": ("note",), "if": ("then", "else"), "check": ("is",)}


def find_browser(explicit):
    cands = []
    if explicit:
        cands.append(explicit)
    for k in ("CHROME_PATH", "CHROME_BIN", "PUPPETEER_EXECUTABLE_PATH"):
        if os.environ.get(k):
            cands.append(os.environ[k])
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    if os.name == "nt":
        cands += [os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
                  os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
                  os.path.join(local, r"Google\Chrome\Application\chrome.exe") if local else None,
                  os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
                  os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe")]
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    else:
        for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
            cands.append(shutil.which(n))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def http_json(url, timeout=0.5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def safe_name(text):
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(text)).strip(" .")
    return text[:80] or "shot"


def fresh_name(folder, stem, ext):
    """证据不覆盖：同名已经在了，就在后面加 -2、-3……"""
    n, name = 1, stem + ext
    while (folder / name).exists():
        n += 1
        name = "%s-%d%s" % (stem, n, ext)
    return name


def short(v, n=200):
    return json.dumps(v, ensure_ascii=False, default=str)[:n]


class CDPError(Exception):
    pass


class CDP(object):
    """和页面说话的最小客户端：WebSocket 协议用标准库自己写（握手、分帧、掩码），只够调试协议用。"""

    def __init__(self, ws_url, on_event):
        u = urlsplit(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        path = u.path + ("?" + u.query if u.query else "")
        self.sock.sendall(("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (path, u.hostname, u.port, key)).encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError("浏览器没有回应握手")
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise CDPError("浏览器拒绝了连接：" + head.decode("utf-8", "replace")[:200])
        self.buf = rest
        self.next_id = 0
        self.on_event = on_event

    def _exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(min(1 << 20, max(65536, n - len(self.buf))))
            if not chunk:
                raise CDPError("和浏览器的连接断了")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _read(self):
        parts = []
        while True:
            b1, b2 = self._exact(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._exact(8))[0]
            mask = self._exact(4) if b2 & 0x80 else None
            data = self._exact(ln)
            if op == 9:                                    # ping → 回 pong
                self._send(10, data)
                continue
            if op == 10:
                continue
            if op == 8:
                raise CDPError("浏览器关掉了连接")
            parts.append(data)
            if fin:
                return b"".join(parts)

    def _send(self, op, data):
        ln = len(data)
        head = bytes([0x80 | op])
        if ln < 126:
            head += bytes([0x80 | ln])
        elif ln < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", ln)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", ln)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(data)))

    def call(self, method, params=None, timeout=60):
        self.next_id += 1
        mid = self.next_id
        self._send(1, json.dumps({"id": mid, "method": method, "params": params or {}}).encode("utf-8"))
        deadline = time.time() + timeout
        while True:
            self.sock.settimeout(max(0.01, deadline - time.time()))
            msg = json.loads(self._read())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise CDPError("%s：%s" % (method, (msg["error"] or {}).get("message")))
                return msg.get("result") or {}
            if "method" in msg:
                self.on_event(msg["method"], msg.get("params") or {})

    def notify(self, method, params=None):
        self.next_id += 1
        self._send(1, json.dumps({"id": self.next_id, "method": method, "params": params or {}}).encode("utf-8"))

    def pump(self, seconds):
        """等一会儿，这期间来的事件照常处理。"""
        deadline = time.time() + seconds
        while True:
            left = deadline - time.time()
            if left <= 0:
                return
            self.sock.settimeout(left)
            try:
                msg = json.loads(self._read())
            except socket.timeout:
                return
            if "method" in msg:
                self.on_event(msg["method"], msg.get("params") or {})


# 放进页面的帮手：坐标换算、找东西、每帧看画面、记下声音和点击
PAGE_JS = r"""
(function () {
  if (window.__play) return 'already';
  var P = window.__play = { watches: [], down: [], objDown: [], sounds: [], hooked: {}, reg: [], iter: 0, last: null };
  function G() { return (window.game && window.game.canvas && window.game.scene && window.game.events) ? window.game : null; }
  // 把一段脚本最后的值带回去时用：只带普通的值，游戏里的对象只报是什么
  P.safe = function (v, depth) {
    depth = depth === undefined ? 8 : depth;
    if (v === null || typeof v !== 'object') return typeof v === 'function' ? '[函数]' : v;
    if (v instanceof Promise) return v.then(function (x) { return P.safe(x, depth); });
    if (depth <= 0) return '…';
    if (Array.isArray(v)) return v.slice(0, 3000).map(function (x) { return P.safe(x, depth - 1); });
    if (Object.getPrototypeOf(v) === Object.prototype) {
      var o = {};
      Object.keys(v).slice(0, 300).forEach(function (k) { o[k] = P.safe(v[k], depth - 1); });
      return o;
    }
    return '[' + (v.type || (v.constructor && v.constructor.name) || Object.prototype.toString.call(v)) + ']';
  };
  P.canvas = function () { var g = G(); return g ? g.canvas : document.querySelector('canvas'); };
  P.scene = function (key) { var g = G(); return g ? g.scene.getScene(key) : null; };
  P.active = function (key) { var g = G(); return !!g && g.scene.getScenes(true).some(function (s) { return s.scene.key === key; }); };
  P.activeKeys = function () { var g = G(); return g ? g.scene.getScenes(true).map(function (s) { return s.scene.key; }) : []; };   // Phaser 4 里不带参数调用只回前台的，所以写明 true

  P.init = function () {
    var design = null;
    var tryImport = function (p) { return import(p).then(function (m) { if (m && m.GAME && m.GAME.width && m.GAME.height) design = { width: m.GAME.width, height: m.GAME.height }; }, function () {}); };
    return tryImport('./src/config.js').then(function () { return design ? null : tryImport('/src/config.js'); }).then(function () {
      if (!design && window.GAME && window.GAME.width) design = { width: window.GAME.width, height: window.GAME.height };
      var c = P.canvas();
      P.design = design || { width: c.width, height: c.height };
      P.designKnown = !!design;
      P.rs = c.width / P.design.width;
      P.timeOrigin = performance.timeOrigin;
      ['pointerdown', 'touchstart', 'mousedown'].forEach(function (t) {
        c.addEventListener(t, function () {
          P.down.push(performance.now());
          P.lastDownT = P.down[P.down.length - 1];
          P.watches.forEach(function (w) { w.base = w.last || null; });
        }, { capture: true, passive: true });
      });
      P.hookSound();
      return { design: P.design, rs: P.rs, designKnown: P.designKnown, canvas: { width: c.width, height: c.height } };
    });
  };

  // 声音：记下每一次播放的时刻和键（包住 sound.add 出来的每一个声音）
  P.hookSound = function () {
    var g = G(); var sm = g && g.sound;
    if (!sm || sm.__playHooked) return;
    sm.__playHooked = true;
    var wrap = function (snd) {
      if (!snd || snd.__playWrapped || typeof snd.play !== 'function') return snd;
      snd.__playWrapped = true;
      var orig = snd.play;
      snd.play = function () { P.sounds.push({ t: performance.now(), key: snd.key }); return orig.apply(this, arguments); };
      return snd;
    };
    (sm.sounds || []).forEach(wrap);
    if (typeof sm.add === 'function') { var add = sm.add; sm.add = function () { return wrap(add.apply(this, arguments)); }; }
  };
  P.playing = function () {
    var g = G(); var sm = g && g.sound; if (!sm) return [];
    return (sm.sounds || []).filter(function (s) { return s.isPlaying; }).map(function (s) {
      return { key: s.key, loop: !!s.isLooping, seek: Math.round((s.seek || 0) * 100) / 100 };
    });
  };
  // 记下游戏把一下点击交给了哪样东西：给每个场景里可点的东西挂一个监听。
  // 不用场景级的 gameobjectdown：Phaser 4 里对象自己的处理函数先跑，它要是顺手关了自己的输入，这个事件就不发了。
  P.hookScenes = function () {
    var g = G(); if (!g) return;
    (g.scene.scenes || []).forEach(function (sc) {
      var list = (sc.input && sc.input._list) || [];
      for (var i = 0; i < list.length; i++) {
        var o = list[i];
        if (o.__playProbe || typeof o.on !== 'function') continue;
        o.__playProbe = true;
        o.on('pointerdown', function () { P.objDown.push({ t: performance.now(), scene: sc.scene.key, o: this }); }, o);
      }
    });
  };

  // 坐标：画布像素 ↔ 页面坐标 ↔ 设计分辨率
  P.toCss = function (cx, cy) { var c = P.canvas(); var r = c.getBoundingClientRect(); return { x: r.left + cx * r.width / c.width, y: r.top + cy * r.height / c.height }; };
  P.designCss = function (dx, dy) { var c = P.canvas(); return P.toCss(dx * c.width / P.design.width, dy * c.height / P.design.height); };
  P.canvasDesign = function (cx, cy) { var c = P.canvas(); return [cx * P.design.width / c.width, cy * P.design.height / c.height]; };

  // 一样东西摆到了画布上的哪儿。k = 0 按镜头的中心算（世界里的东西）；k = 1 按它自己的滚动系数把镜头平移抵消掉（界面层里的东西）。
  // 返回画布像素上的包围盒，和换成设计分辨率的包围盒。
  P.where = function (o, s, k) {
    var cam = s.cameras.main; var c = P.canvas(); var W = cam.width, H = cam.height, z = cam.zoom;
    var b = null;
    try { b = o.getBounds ? o.getBounds() : null; } catch (e) { b = null; }
    if (!b || !isFinite(b.x) || !isFinite(b.width)) { var m = o.getWorldTransformMatrix(); b = { x: m.tx, y: m.ty, width: o.displayWidth || 0, height: o.displayHeight || 0 }; }
    var sfx = o.scrollFactorX === undefined ? 1 : o.scrollFactorX, sfy = o.scrollFactorY === undefined ? 1 : o.scrollFactorY;
    var f = (k === 0)
      ? function (wx, wy) { return [(wx - cam.midPoint.x) * z + W / 2, (wy - cam.midPoint.y) * z + H / 2]; }
      : function (wx, wy) { return [(wx - cam.scrollX * sfx - W / 2) * z + W / 2, (wy - cam.scrollY * sfy - H / 2) * z + H / 2]; };
    var p0 = f(b.x, b.y), p1 = f(b.x + b.width, b.y + b.height);
    var x0 = Math.min(p0[0], p1[0]), x1 = Math.max(p0[0], p1[0]), y0 = Math.min(p0[1], p1[1]), y1 = Math.max(p0[1], p1[1]);
    var rs = c.width / P.design.width;
    return { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, box: { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }, design: { x: x0 / rs, y: y0 / rs, w: (x1 - x0) / rs, h: (y1 - y0) / rs } };
  };

  // 能点中它的一处画布坐标。两种算法各算一个，拿 Phaser 自己的命中测试验；都不中，就在它的包围盒里搜一遍。
  // opt.settle：算之前把这个场景的补间暂停（会动的东西），点完由工具恢复。
  P.locate = function (o, s, opt) {
    opt = opt || {};
    if (!o) return { ok: false, why: '没有这样东西（find 没返回游戏里的东西）' };
    var g = G(); if (!g) return { ok: false, why: '页面没有 window.game' };
    if (!s || !s.cameras) return { ok: false, why: '没有这个场景' };
    if (!(o.input && o.input.enabled && o.input.hitArea)) return { ok: false, why: '它现在不是可点的（还没登记成可点，或者正被禁用）：等一等再点' };
    if (o.visible === false || o.active === false || (o.alpha !== undefined && o.alpha <= 0.01)) return { ok: false, why: '它现在看不见（还没出来，或者正在退场）' };
    var done = false;
    if (opt.settle && s.tweens) s.tweens.pauseAll();
    try {
      var cam = s.cameras.main; var c = P.canvas();
      var ws = [P.where(o, s, 0), P.where(o, s, 1)];
      var hit = function (x, y) { try { return g.input.hitTest({ x: x, y: y }, [o], cam).length > 0; } catch (e) { return false; } };
      var w = ws[1], found = hit(w.cx, w.cy);
      if (!found && hit(ws[0].cx, ws[0].cy)) { w = ws[0]; found = true; }
      if (!found) {                                    // 中心点不中（命中区不居中，或者算法没对上）：在包围盒里搜
        var bx = ws[0].box, by = ws[1].box;
        for (var k = 0; k < 2 && !found; k++) {
          var bb = k === 0 ? bx : by;
          for (var j = 1; j < 12 && !found; j++) for (var i = 1; i < 12; i++) {
            var x = bb.x + bb.w * i / 12, y = bb.y + bb.h * j / 12;
            if (hit(x, y)) { w = Object.assign({}, k === 0 ? ws[0] : ws[1], { cx: x, cy: y }); found = true; break; }
          }
        }
      }
      if (!found) return { ok: false, why: '找不到能点中它的位置（它可能没设成可点，或者在画面外）', design: ws[0].design };
      var cx = w.cx, cy = w.cy;
      if (opt.corner) {
        var ix = Math.min(6, w.box.w / 4), iy = Math.min(6, w.box.h / 4);
        cx = w.box.x + (opt.corner.charAt(0) === 't' ? ix : w.box.w - ix);
        cy = w.box.y + (opt.corner.charAt(1) === 'l' ? ix : w.box.h - iy);
      }
      if (opt.at) { cx += opt.at[0] * c.width / P.design.width; cy += opt.at[1] * c.height / P.design.height; }
      var covered = false;
      try { var top = g.input.hitTest({ x: cx, y: cy }, s.input._list, cam); covered = top.length > 0 && top[top.length - 1] !== o; } catch (e2) {}
      P.last = { box: w.box };
      done = true;
      return { ok: true, cx: cx, cy: cy, design: P.canvasDesign(cx, cy), designBox: w.design, covered: covered, paused: !!opt.settle };
    } finally {
      if (opt.settle && !done && s.tweens) s.tweens.resumeAll();
    }
  };

  // 点击区和画面对不对得上：在它看得见的那块（包围盒）里 5×5 取 25 个点，拿 Phaser 自己的命中测试数几个点得中；正中间那点单独记。
  // 旋转着的东西包围盒不准，不看。实测过的失手：一张 512 的贴图缩到 0.4，点击区写成贴图像素的 (0,0,220,240)，换贴图后原点又被重置，
  // 整只角色只剩左上角 16% 点得中、正中间点了没反应；点它的步骤表却一直"通过"——locate 会自己找一个点得中的角落去点。
  // 所以 list 和 tapObj 都查这一条，对不上就报出来。
  P.hitCover = function (o, s) {
    var g = G();
    if (!g || !o || !o.input || !o.input.enabled || !o.input.hitArea || o.angle || o.rotation) return null;
    if (o.visible === false || o.active === false || (o.alpha !== undefined && o.alpha <= 0.01)) return null;
    var w = null;
    try { w = P.where(o, s, 1); } catch (e) { return null; }
    if (!w || !(w.box.w >= 2 && w.box.h >= 2)) return null;
    var cam = s.cameras.main;
    var hit = function (x, y) { try { return g.input.hitTest({ x: x, y: y }, [o], cam).length > 0; } catch (e) { return false; } };
    var n = 0;
    for (var j = 1; j <= 5; j++) for (var i = 1; i <= 5; i++) if (hit(w.box.x + w.box.w * i / 6, w.box.y + w.box.h * j / 6)) n++;
    return { center: hit(w.cx, w.cy), cover: n * 4, what: o.type + (o.texture && o.texture.key ? '「' + o.texture.key + '」' : (o.name ? '「' + o.name + '」' : '')) };
  };

  // 看画面变没变：把画布上的一块画到一个很小的离屏画布上再读像素。直接读显卡的渲染结果会把帧率拖慢，
  // 量出来的延迟就不准了；这样做每帧只多一两毫秒。
  var scratch = document.createElement('canvas');
  var sctx = scratch.getContext('2d', { willReadFrequently: true });
  function grab(sx, sy, sw, sh, dw, dh) {
    var c = P.canvas();
    if (scratch.width !== dw || scratch.height !== dh) { scratch.width = dw; scratch.height = dh; }
    sctx.drawImage(c, sx, sy, sw, sh, 0, 0, dw, dh);
    return sctx.getImageData(0, 0, dw, dh).data;
  }
  // 画布上的一块（画布像素），最长边缩到 128 以内
  function readRegion(x, y, w, h) {
    var c = P.canvas();
    x = Math.max(0, Math.floor(x)); y = Math.max(0, Math.floor(y));
    w = Math.max(1, Math.min(Math.ceil(w), c.width - x)); h = Math.max(1, Math.min(Math.ceil(h), c.height - y));
    var k = Math.min(1, 128 / Math.max(w, h));
    return grab(x, y, w, h, Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k)));
  }
  // 整张画面缩成 64×36：用来看"画面别处变没变"
  function readCoarse() { var c = P.canvas(); return grab(0, 0, c.width, c.height, 64, 36); }
  function changed(a, b) {                             // 变了的像素占多少
    var n = 0, t = 0;
    for (var i = 0; i < a.length; i += 4) { t++; if (Math.abs(a[i] - b[i]) > 8 || Math.abs(a[i + 1] - b[i + 1]) > 8 || Math.abs(a[i + 2] - b[i + 2]) > 8) n++; }
    return t ? n / t : 0;
  }
  // 每一帧记一笔：时刻、和上一帧比变了多少（d）、和"按下去那一刻"比变了多少（b）。box 是画布像素；不给 box 就看整张画面
  P.watch = function (box) {
    var g = G();
    var w = { on: true, frames: [], last: null, base: null };
    w.read = box ? function () { return readRegion(box.x, box.y, box.w, box.h); } : readCoarse;
    w.tick = function () {
      if (!w.on) return;
      try {
        var r = w.read();
        w.frames.push({ t: performance.now(), f: g.loop.frame, d: w.last ? changed(r, w.last) : 0, b: w.base ? changed(r, w.base) : -1 });
        w.last = r;
      } catch (e) { w.err = String(e); w.on = false; }
    };
    g.events.on('postrender', w.tick);
    P.watches.push(w);
    return P.watches.length - 1;
  };
  P.unwatch = function (i) {
    var w = P.watches[i]; if (!w) return [];
    w.on = false; G().events.off('postrender', w.tick);
    return w.frames.slice(1);
  };

  function texts(o) {
    var t = [];
    if (o.text !== undefined && o.text !== null) t.push(String(o.text));
    (o.list || []).forEach(function (ch) { if (ch && ch.text !== undefined && ch.text !== null && !ch.input) t.push(String(ch.text)); });
    return t.join(' ').slice(0, 40);
  }
  P.describe = function (o) {
    var d = { type: o.type, name: o.name || '' };
    var t = texts(o); if (t) d.text = t;
    try { if (o.data && o.data.values && Object.keys(o.data.values).length) d.data = JSON.stringify(o.data.values).slice(0, 80); } catch (e) {}
    return d;
  };
  // 这个场景里看得见的东西。interactive：可点；full：一个可点的东西占了半个屏幕以上（全屏热区）。
  // 每样东西记一个编号（ref），之后可以写 __play.reg[编号] 取它。
  P.list = function (key) {
    var s = P.scene(key); if (!s) return { why: '没有这个场景：' + key };
    P.hookScenes();
    var out = [], seen = [];
    function walk(o, depth) {
      if (!o || seen.indexOf(o) >= 0) return;
      seen.push(o);
      if (o.visible === false || o.active === false || (o.alpha !== undefined && o.alpha <= 0.01)) return;
      var isC = o.type === 'Container' || o.type === 'Layer';
      var inter = !!(o.input && o.input.enabled && o.input.hitArea);
      var w = null;
      if (!isC || inter) { try { w = P.where(o, s, inter ? 1 : 0); } catch (e) { w = null; } }
      if (!isC || inter) {
        var d = P.describe(o);
        d.interactive = inter;
        d.full = !!w && w.design.w * w.design.h > 0.5 * P.design.width * P.design.height;
        d.design = w ? [Math.round(w.design.x), Math.round(w.design.y), Math.round(w.design.w), Math.round(w.design.h)] : null;
        if (o.__playRef === undefined) { o.__playRef = P.reg.length; P.reg.push(o); }
        d.ref = o.__playRef;
        out.push(d);
      }
      if (isC && !inter && depth < 4) (o.list || []).forEach(function (ch) { walk(ch, depth + 1); });
    }
    (s.children.list || []).forEach(function (o) { walk(o, 0); });
    return out;
  };
  // 用了不存在的贴图的东西。框架找不到贴图时不报错，悄悄换上一张"缺图"贴图，画面上是黑块
  // （实测：庆祝的彩纸一次给了三个贴图名，框架只认一个名字，每次庆祝飘出来的都是黑块，页面报错是 0 条）。
  // 每截一张图查一次：截图那一刻画面上有没有黑块，不用靠人从图里找。
  P.missing = function () {
    var g = G(); if (!g) return [];
    var out = [], seen = [];
    function walk(o, where) {
      if (!o || typeof o !== 'object' || seen.indexOf(o) >= 0) return;
      seen.push(o);
      var t = o.texture;
      if (t && t.key === '__MISSING') {
        var what = where + ' 里的 ' + o.type + (o.name ? '「' + o.name + '」' : '');
        if (out.indexOf(what) < 0) out.push(what);
      }
      if (o.list) o.list.forEach(function (ch) { walk(ch, where); });
      if (o.emitters) Object.keys(o.emitters).forEach(function (k) { walk(o.emitters[k], where); });
    }
    g.scene.getScenes(false).forEach(function (s) {
      var key = s.sys && s.sys.settings ? s.sys.settings.key : s.scene.key;
      (s.children && s.children.list || []).forEach(function (o) { walk(o, key + ' 场景'); });
    });
    return out;
  };
  return 'ok';
})();
"""


class Session(object):
    def __init__(self, out, w, h, dpr, touch):
        self.cdp = None
        self.out = out
        self.w, self.h, self.dpr, self.touch = w, h, dpr, touch
        self.checks, self.log, self.shots, self.unreactive = [], [], [], []
        self.errors, self.failed, self.hosts, self.dialogs = {}, {}, {}, []
        self.missing = {}                                        # 用了不存在的贴图的东西 → 第一次看到它的是第几步
        self.mismatch = {}                                       # 点击区和画面对不上的东西 → {"step": 第几步, "problem": 怎么对不上}
        self.n = 0
        self.stopped = False
        self.rec_frames, self.rec_data = None, None
        self.timeout = 30000
        self.design, self.rs = {"width": w, "height": h}, 1

    # ---- 调试协议来的事件
    def on_event(self, method, params):
        if method == "Runtime.exceptionThrown":
            d = params.get("exceptionDetails") or {}
            self.errors.setdefault("%s %s" % (d.get("text") or "没接住的异常", ((d.get("exception") or {}).get("description") or "").split("\n")[0][:300]), 0)
        elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            self.errors.setdefault("console.error：" + " ".join(str(a.get("value") if a.get("value") is not None else a.get("description")) for a in params.get("args", []))[:300], 0)
        elif method == "Log.entryAdded":
            e = params.get("entry") or {}
            # 浏览器自己去要网站图标（favicon.ico），要不到也不关游戏的事
            if e.get("level") == "error" and "favicon.ico" not in str(e.get("url") or "") + str(e.get("text") or ""):
                (self.failed if e.get("source") == "network" else self.errors).setdefault(str(e.get("text") or "")[:200] + (" ← " + str(e.get("url"))[:160] if e.get("url") else ""), 0)
        elif method == "Network.requestWillBeSent":
            host = urlsplit((params.get("request") or {}).get("url") or "").hostname
            if host:
                self.hosts[host] = self.hosts.get(host, 0) + 1
        elif method == "Network.responseReceived":
            r = params.get("response") or {}
            if r.get("status", 200) >= 400 and not str(r.get("url") or "").endswith("/favicon.ico"):
                self.failed.setdefault("%s %s" % (r.get("status"), str(r.get("url"))[:200]), 0)
        elif method == "Network.loadingFailed" and not params.get("canceled"):
            self.failed.setdefault("加载失败：%s %s" % (params.get("errorText"), str(params.get("type"))), 0)
        elif method == "Page.javascriptDialogOpening":
            self.dialogs.append(str(params.get("message"))[:200])
            if self.cdp:
                self.cdp.notify("Page.handleJavaScriptDialog", {"accept": True})
        elif method == "Page.screencastFrame":
            if self.rec_frames is not None:
                self.rec_frames.append(((params.get("metadata") or {}).get("timestamp") or 0) * 1000.0)
                self.rec_data.append(base64.b64decode(params.get("data") or ""))
            if self.cdp:
                self.cdp.notify("Page.screencastFrameAck", {"sessionId": params.get("sessionId")})

    # ---- 基本动作
    def say(self, text=""):
        print(text)
        self.log.append(text)

    def run(self, js):
        # 在页面里当一段脚本跑，取它最后的值。只把普通的值（数、文字、数组、普通对象）带回来：
        # 带回游戏里的对象会连着一长串引用，带不动
        expr = "(function () { var __v = eval(%s); return window.__play ? __play.safe(__v) : __v; })()" % json.dumps(js)
        try:
            r = self.cdp.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        except CDPError as e:
            raise CDPError("%s ← 算的是：%s" % (e, js[:200]))
        if r.get("exceptionDetails"):
            d = r["exceptionDetails"]
            raise CDPError("页面里出错：%s ← %s" % (((d.get("exception") or {}).get("description") or d.get("text") or "")[:300], js[:160]))
        return (r.get("result") or {}).get("value")

    def wait_until(self, js, timeout):
        end = time.time() + timeout / 1000.0
        while True:
            try:
                if self.run(js):
                    return True
            except CDPError:
                pass
            if time.time() >= end:
                return False
            self.cdp.pump(0.1)

    def metrics(self):
        self.cdp.call("Emulation.setDeviceMetricsOverride", {"width": self.w, "height": self.h, "deviceScaleFactor": self.dpr, "mobile": self.touch})

    def ready(self):
        if not self.wait_until("!!(window.game && window.game.canvas && window.game.scene && window.game.events && window.game.scene.getScenes(true).length > 0)", self.timeout):
            return None
        self.run(PAGE_JS)
        return self.run("__play.init()")

    def shot(self, name, quarter=False):
        path = self.out / fresh_name(self.out, safe_name(name), ".png")      # 证据不覆盖：重名就加 -2、-3
        path.write_bytes(base64.b64decode(self.cdp.call("Page.captureScreenshot", {"format": "png"})["data"]))
        self.shots.append(str(path))
        made = str(path)
        if quarter:
            q = self.out / (path.stem + "@四分之一.png")
            q.write_bytes(base64.b64decode(self.cdp.call("Page.captureScreenshot", {"format": "png", "clip": {"x": 0, "y": 0, "width": self.w, "height": self.h, "scale": 0.25}})["data"]))
            self.shots.append(str(q))
            made += "（另存了缩到四分之一的 " + q.name + "）"
        return made

    def press(self, x, y):
        if self.touch:
            self.cdp.call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y, "id": 1, "radiusX": 6, "radiusY": 6, "force": 1}]})
        else:
            self.cdp.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": "none", "buttons": 0})
            self.cdp.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1})

    def move(self, x, y):
        if self.touch:
            self.cdp.call("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y, "id": 1, "radiusX": 6, "radiusY": 6, "force": 1}]})
        else:
            self.cdp.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": "left", "buttons": 1})

    def release(self, x, y):
        if self.touch:
            self.cdp.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        else:
            self.cdp.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "left", "buttons": 0, "clickCount": 1})

    # ---- 点一下，并看它的反应
    def tap_css(self, x, y, hold=60, label="", obj_js=None, paused_scene=None):
        if not (isinstance(x, (int, float)) and isinstance(y, (int, float)) and abs(x) < 1e5 and abs(y) < 1e5):
            raise CDPError("点的位置不对：%r, %r" % (x, y))
        self.run("__play.hookScenes()")
        self.run("(function () { __play.wa = %s ? __play.watch(__play.last && __play.last.box) : -1; __play.wb = __play.watch(null); return true; })()" % ("true" if obj_js else "false"))
        try:
            self.cdp.pump(0.25)
            marks = self.run("__play.down.length + ',' + __play.objDown.length + ',' + __play.sounds.length").split(",")
            d0, o0, s0 = [int(v) for v in marks]
            self.press(x, y)
            if paused_scene:
                self.run("__play.scene(%s).tweens.resumeAll()" % json.dumps(paused_scene))
            self.cdp.pump(hold / 1000.0)
            self.release(x, y)
        finally:
            if paused_scene:
                self.run("__play.scene(%s).tweens.resumeAll()" % json.dumps(paused_scene))
        self.cdp.pump(0.45)
        fa = self.run("__play.wa >= 0 ? __play.unwatch(__play.wa) : []")
        fb = self.run("__play.unwatch(__play.wb)")
        downs = self.run("__play.down.splice(%d)" % d0)
        t0 = downs[-1] if downs else None
        objs = self.run("__play.objDown.splice(%d).map(function (e) { return { t: e.t, scene: e.scene, self: e.o === window.__lastObj, d: __play.describe(e.o) }; })" % o0)
        snds = self.run("__play.sounds.splice(%d)" % s0)
        if os.environ.get("PLAY_DEBUG"):
            print("    调试：点之前记下的下标 %s；这次收到按下 %d 条、交给东西 %d 条、响 %d 条" % (marks, len(downs), len(objs), len(snds)))
            rel = lambda f: "%+d:%s/%s" % (round(f["t"] - t0) if t0 is not None else 0, ("%.3f" % f["d"]).lstrip("0"), ("%.3f" % f["b"]).lstrip("0") if f["b"] >= 0 else "-")
            print("    调试：按下的时刻 %s；它那块每帧（相对毫秒:比上一帧/比按下时）%s" % (round(t0) if t0 is not None else None, " ".join(rel(f) for f in fa)))
            print("    调试：画面各处每帧 %s" % " ".join(rel(f) for f in fb))
        return self.interpret(downs, objs, snds, fa, fb, label, obj_js is not None)

    def interpret(self, downs, objs, snds, fa, fb, label, has_obj):
        t0 = downs[-1] if downs else None
        near = lambda t: t0 is not None and -5 <= t - t0 <= 700
        got = [e for e in objs if near(e["t"])]
        parts = []
        delivered = False
        if got:
            who = lambda e: e["d"].get("text") or e["d"].get("name") or e["d"]["type"]
            if any(e["self"] for e in got):
                parts.append("游戏收下了")
                delivered = True
            else:
                parts.append("收下这一下的是别的东西（%s）" % "、".join(who(e) for e in got[:3]))
                delivered = True
        else:
            parts.append("游戏没收下这一下" if has_obj else "没有东西认领这一下")
        # 多少算"变了"：和没点之前那 400 毫秒里它自己最大的变化比，得明显超过才算（画面里常有东西在轻轻动）
        calm = lambda frames, least: max([least] + [2.5 * f["d"] for f in frames if t0 is not None and t0 - 400 <= f["t"] <= t0])
        first = lambda frames, bar: next((f["t"] - t0 for f in frames if t0 is not None and f["t"] > t0 and f["b"] > bar), None)
        moved = first(fa, calm(fa, 0.002))
        if has_obj:
            if moved is not None:
                busy = calm(fa, 0.002) > 0.02
                parts.append("它那块画面约 %d 毫秒后变了%s" % (round(moved), "（没点之前它自己也在动，这个数不太准）" if busy else ""))
            elif any(f["b"] >= 0 for f in fa):
                parts.append("它那块画面 0.7 秒内没变")
        other = first(fb, calm(fb, 0.02))
        if other is not None and (moved is None or other < moved - 1):
            parts.append("画面别处约 %d 毫秒后变了" % round(other))
        snd = next(((s["t"] - t0, s["key"]) for s in snds if near(s["t"])), None)
        if snd:
            parts.append("约 %d 毫秒后响了 %s" % (round(snd[0]), snd[1]))
        if has_obj and not delivered and moved is None and other is None and not snd:
            parts.append("⚠ 没看到反应")
            self.unreactive.append(label)
        return "；".join(parts)

    def tap_obj(self, spec, label=""):
        scene = spec.get("scene")
        if not scene or not spec.get("find"):
            raise CDPError("tapObj 要写 scene 和 find")
        opt = {k: spec[k] for k in ("at", "corner") if k in spec}
        opt["settle"] = bool(spec.get("settle"))
        loc = self.run("(function () { var o = (function (s) { return (%s); })(__play.scene(%s)); var r = __play.locate(o, __play.scene(%s), %s); window.__lastObj = o; return r; })()" % (
            spec["find"], json.dumps(scene), json.dumps(scene), json.dumps(opt)))
        if not loc.get("ok"):
            raise CDPError("点不了 %s：%s" % (label or "这样东西", loc.get("why")))
        p = self.run("__play.toCss(%r, %r)" % (loc["cx"], loc["cy"]))
        detail = self.tap_css(p["x"], p["y"], hold=spec.get("hold", 60), label=label, obj_js="obj", paused_scene=scene if loc.get("paused") else None)
        cover = self.run("__play.hitCover(window.__lastObj, __play.scene(%s))" % json.dumps(scene))
        if cover:
            self.note_mismatch(cover)
        return "设计坐标 (%d, %d)%s；%s" % (round(loc["design"][0]), round(loc["design"][1]), "，上面盖着别的东西" if loc.get("covered") else "", detail)

    def note_mismatch(self, cover, announce=True):
        """能点的东西，点击区和画面对不上（正中间点不中，或者一大块点不中）：记进结果，报一次。
        cover 是 __play.hitCover 的结果。对得上、或者没法量（旋转着的东西）就不说话。"""
        problem = hit_problem(cover)
        if not problem or cover["what"] in self.mismatch:
            return
        self.mismatch[cover["what"]] = {"step": self.n, "problem": problem}
        if announce:
            self.say_mismatch(cover, problem)

    def say_mismatch(self, cover, problem=None):
        self.say("    ⚠ %s，%s：点击区和画面对不上。多半是点击区按贴图像素写了、没乘缩放，或者换过贴图"
                 "（setTexture 会把原点重置成新贴图的一半，点击区整个挪到左上角）。正中间点不中的东西，人也会点不中"
                 % (cover["what"], problem or hit_problem(cover)))

    def fail_and_stop(self, text):
        self.stopped = True
        self.checks.append({"name": text, "ok": False})
        self.say("FAIL  " + text)


def run_steps(S, steps):
    if isinstance(steps, dict):
        steps = [steps]
    for st in steps:
        if S.stopped:
            return
        if isinstance(st, str):
            st = {"log": st}
        kind = next((k for k in st if k in STEP_KEYS), None)
        if kind is None:
            raise CDPError("步骤看不懂：%s" % short(st))
        extra = sorted(set(st) - {kind, "note"} - set(SIBLING.get(kind, ())))
        if extra:
            raise CDPError("这一步里有不认识的写法：%s。%s 这一步只认 %s（写错的选项不会被悄悄忽略）" % (
                "、".join(extra), kind, "、".join([kind] + sorted(SIBLING.get(kind, ())))))
        S.n += 1
        do_step(S, "[%d] " % S.n, kind, st)


def do_step(S, num, kind, st):
    v = st[kind]
    if kind == "log":
        S.say(num + str(v))
    elif kind == "wait":
        S.cdp.pump(v / 1000.0)
    elif kind == "until":
        if isinstance(v, dict):
            spec = dict(v)
        elif isinstance(v, str):                                         # 平铺的写法：timeout、optional 写在这一步的上层
            spec = dict((k, x) for k, x in st.items() if k != "until")
            spec["js"] = v
        else:
            raise CDPError("until 后面要么是一段 js，要么是 {\"js\": …, \"timeout\": …}：%s" % short(v))
        if not isinstance(spec.get("js"), str):
            raise CDPError("until 少了 js：%s" % short(v))
        ok = S.wait_until(spec["js"], spec.get("timeout", 20000))
        if not ok:
            if spec.get("optional"):
                S.say(num + "没等到（不影响，接着走）：" + spec["js"][:140])
            else:
                S.fail_and_stop("没等到（%d 毫秒）：%s" % (spec.get("timeout", 20000), spec["js"][:140]) + "；当时的画面：" + S.shot("没等到-%d" % S.n))
        else:
            S.say(num + "等到了：" + spec["js"][:140])
    elif kind == "shot":
        spec = dict((k, x) for k, x in st.items() if k != "shot") if isinstance(v, str) else dict(v)   # 平铺的写法：quarter 写在这一步的上层
        spec["name"] = v
        S.say(num + "截图 → " + S.shot(spec["name"], spec.get("quarter", False)))
        check_textures(S)
    elif kind == "tap":
        p = S.run("__play.designCss(%r, %r)" % (v[0], v[1]))
        S.say(num + "点 (%g, %g)；%s" % (v[0], v[1], S.tap_css(p["x"], p["y"], st.get("hold", 60), label="tap %s" % v)))
    elif kind == "tapCss":
        S.say(num + "点页面坐标 (%g, %g)；%s" % (v[0], v[1], S.tap_css(v[0], v[1], st.get("hold", 60), label="tapCss %s" % v)))
    elif kind == "tapObj":
        spec = dict(v)
        if "hold" in st:                                     # 按久一点可以写在这一步的上层（和 tap 一样），也可以写在对象里
            spec["hold"] = st["hold"]
        S.say(num + "点 %s；%s" % (st.get("note") or "%s.%s" % (spec.get("scene"), spec["find"][:50]), S.tap_obj(spec, st.get("note") or "")))
    elif kind in ("drag", "dragObj"):
        do_drag(S, num, kind, v)
    elif kind == "list":
        do_list(S, num, v if isinstance(v, str) else v["scene"])
    elif kind == "react":
        do_react(S, num, v)
    elif kind == "sounds":
        rows = S.run("__play.playing()")
        S.say(num + "正在响：" + ("、".join("%s%s（已播 %.1f 秒）" % (r["key"], "，循环" if r["loop"] else "", r["seek"]) for r in rows) or "没有"))
    elif kind == "record":
        do_record(S, num, v)
    elif kind == "eval":
        S.say(num + "eval → " + short(S.run(v), 2000))
    elif kind == "check":
        val = S.run(st["is"])
        ok = bool(val)
        S.checks.append({"name": v, "ok": ok, "value": val})
        S.say(("PASS  " if ok else "FAIL  ") + num + str(v) + "  → " + short(val))
    elif kind == "resize":
        S.w, S.h = int(v[0]), int(v[1])
        S.metrics()
        S.cdp.pump(0.6)
        S.say(num + "窗口改成 %d×%d" % (S.w, S.h))
    elif kind == "reload":
        S.cdp.call("Page.reload", {"ignoreCache": True})
        S.cdp.pump(0.5)
        if not S.ready():
            raise CDPError("刷新之后游戏没起来")
        S.say(num + "刷新了，游戏重新起来")
    elif kind == "loop":
        if not isinstance(v, dict):
            raise CDPError("loop 后面要是一个对象：{\"until\": …, \"do\": [ … ], \"max\": 30}")
        cond = v.get("until")
        cond = cond.get("js") if isinstance(cond, dict) else cond
        if not isinstance(cond, str):                                  # 给错了类型，不能当成"条件成立"悄悄放过
            raise CDPError("loop 少了 until（一段 js 条件，或者 {\"js\": …}）：%s" % short(v))
        S.run("__play.iter = 0")
        for i in range(v.get("max", 30)):
            if S.run(cond):
                S.say(num + "循环停了：做了 %d 轮，条件成立" % i)
                return
            S.run("__play.iter = %d" % (i + 1))
            run_steps(S, v.get("do") or [])
            if S.stopped:
                return
        S.fail_and_stop("循环做满了 %d 轮，条件还不成立：%s" % (v.get("max", 30), cond[:140]))
    elif kind == "if":
        run_steps(S, st["then"] if S.run(v) else st.get("else", []))


SAFE = 24      # 四周的安全边距（LS-11）
COVER_MIN = 50  # 能点的东西：看得见的那一块里，点得中的至少要有一半


def hit_problem(cover):
    """点击区和画面对不上的说法；对得上（或者没量）返回空串。cover 是 __play.hitCover 的结果。"""
    if not cover:
        return ""
    if not cover.get("center"):
        return "正中间点不中，整块画面里点得中的只有 %d%%" % cover.get("cover", 0)
    if cover.get("cover", 100) < COVER_MIN:
        return "整块画面里点得中的只有 %d%%" % cover["cover"]
    return ""


def edge_flag(d, width, height):
    """文字和能点的东西：伸出了画面、或者（文字）离边不到 24 像素，就标出来。整片背景和装饰不标。"""
    if not d.get("design") or d["full"]:
        return ""
    x, y, w, h = d["design"]
    if x < 0 or y < 0 or x + w > width + 0.5 or y + h > height + 0.5:
        return "  ⚠ 伸出了画面" if d["interactive"] or d["type"] == "Text" else ""
    if d["type"] == "Text" and (x < SAFE or y < SAFE or x + w > width - SAFE or y + h > height - SAFE):
        return "  ⚠ 离边不到 %d 像素" % SAFE
    return ""


def do_list(S, num, key):
    rows = S.run("__play.list(%s)" % json.dumps(key))
    if isinstance(rows, dict):
        raise CDPError(rows.get("why", "列不出来"))
    width, height = S.run("[__play.design.width, __play.design.height]")
    S.say(num + "%s 里看得见的东西（编号、能不能点、种类、设计坐标 x y 宽 高、字）：" % key)
    bad = {}
    if any(d["interactive"] for d in rows):
        # 能点的东西挨个量一遍：点击区和画面对不对得上（正中间点不中的，人也会点不中）
        found = S.run("(function () { var s = __play.scene(%s); return (%s).filter(function (d) { return d.interactive; })"
                      ".map(function (d) { var c = __play.hitCover(__play.reg[d.ref], s); return c && (!c.center || c.cover < %d) ? [d.ref, c] : null; })"
                      ".filter(Boolean); })()" % (json.dumps(key), json.dumps(rows), COVER_MIN))
        for ref, c in (found if isinstance(found, list) else []):
            bad[ref] = c
    flagged = 0
    for d in rows:
        flag = edge_flag(d, width, height) + ("  ⚠ " + hit_problem(bad[d["ref"]]) if d["ref"] in bad else "")
        flagged += 1 if flag else 0
        S.say("    #%-3d %s %-9s %-26s %s%s%s%s" % (
            d["ref"], "可点" if d["interactive"] else "  —", d["type"], d["design"],
            "'%s'" % d["text"] if d.get("text") else "", ("  data " + d["data"]) if d.get("data") else "", "  占了大半屏" if d["full"] else "", flag))
    for c in bad.values():
        S.note_mismatch(c, announce=False)
        S.say_mismatch(c)
    if flagged:
        S.say("    有 %d 样贴边、伸出了画面，或者点击区对不上：文字和要操作的东西，四周留 %d 像素。挪过位置的东西，看一眼它挪到的地方。" % (flagged, SAFE))


def check_textures(S):
    """问一句：画面上有没有东西用了不存在的贴图。框架不报错，只把它显示成黑块，所以每次截图都查。"""
    try:
        found = S.run("__play.missing()")
    except (CDPError, OSError):
        return []
    new = [what for what in (found if isinstance(found, list) else []) if what not in S.missing]
    for what in new:
        S.missing[what] = S.n
        S.say("    ⚠ 用了不存在的贴图，画面上是黑块：%s" % what)
    return new


def do_drag(S, num, kind, v):
    design = lambda xy: S.run("__play.designCss(%r, %r)" % (xy[0], xy[1]))
    scene = None
    if kind == "dragObj":
        scene = v.get("scene")
        loc = S.run("(function () { var o = (function (s) { return (%s); })(__play.scene(%s)); return __play.locate(o, __play.scene(%s), {}); })()" % (
            v["find"], json.dumps(scene), json.dumps(scene)))
        if not loc.get("ok"):
            raise CDPError("拖不了：%s" % loc.get("why"))
        p0, start = S.run("__play.toCss(%r, %r)" % (loc["cx"], loc["cy"])), tuple(round(x) for x in loc["design"])
    else:
        p0, start = design(v["from"]), tuple(v["from"])
    p1 = design(v["to"])
    ms, steps = v.get("ms", 400), 0
    S.press(p0["x"], p0["y"])
    S.cdp.pump(0.08)
    steps = max(2, int(ms / 16))
    for i in range(1, steps + 1):
        f = i / float(steps)
        S.move(p0["x"] + (p1["x"] - p0["x"]) * f, p0["y"] + (p1["y"] - p0["y"]) * f)
        S.cdp.pump(ms / 1000.0 / steps)
    S.release(p1["x"], p1["y"])
    S.cdp.pump(0.2)
    S.say(num + "从 (%g, %g) 拖到 (%g, %g)，%d 毫秒" % (start[0], start[1], v["to"][0], v["to"][1], ms))


def do_react(S, num, v):
    spec = {"scene": v} if isinstance(v, str) else v
    key = spec["scene"]
    rows = S.run("__play.list(%s)" % json.dumps(key))
    if isinstance(rows, dict):
        raise CDPError(rows.get("why", "列不出来"))
    items = [d for d in rows if d["interactive"] and not d["full"]]
    skip = spec.get("skip") or []
    start = S.run("__play.activeKeys().join(',')")
    S.say(num + "把 %s 里能点的东西挨个点一遍（%d 样，每样点完等 %d 毫秒）：" % (key, len(items), spec.get("ms", 500)))
    for d in items:
        name = d.get("text") or d.get("name") or ""
        if name and any(s in name for s in skip):
            S.say("    #%-3d '%s'  跳过" % (d["ref"], name))
            continue
        try:
            r = S.tap_obj({"scene": key, "find": "__play.reg[%d]" % d["ref"]}, "#%d %s '%s'" % (d["ref"], d["type"], name))
        except CDPError as e:
            r = str(e)
        S.say("    #%-3d %-9s '%s'  %s" % (d["ref"], d["type"], name, r))
        S.cdp.pump(spec.get("ms", 500) / 1000.0)
        now = S.run("__play.activeKeys().join(',')")
        if now != start:
            S.say("    点它之后换了画面（%s → %s），后面的没测" % (start, now))
            break


def do_record(S, num, v):
    folder = S.out / fresh_name(S.out, safe_name(v["name"]), "")        # 证据不覆盖：重名就加 -2、-3
    folder.mkdir(parents=True, exist_ok=True)
    S.rec_frames, S.rec_data = [], []
    S.cdp.call("Page.startScreencast", {"format": "jpeg", "quality": 80, "everyNthFrame": 1})
    S.cdp.pump(0.3)
    S.run("__play.recStart = performance.now(); true")
    try:
        run_steps(S, v["do"])
        S.cdp.pump(v.get("ms", 1200) / 1000.0)
    finally:
        S.cdp.call("Page.stopScreencast")
        frames, data = S.rec_frames, S.rec_data
        S.rec_frames = None
    # 第 0 毫秒定在按下去的那一刻（连拍里点过的话）；没点过就定在第一帧
    down = S.run("(__play.lastDownT || 0) >= __play.recStart ? __play.timeOrigin + __play.lastDownT : 0")
    if not frames:
        S.say(num + "连拍 %s：一帧都没录到" % v["name"])
        return
    keep = [(t, b) for t, b in zip(frames, data) if not down or t >= down - 250]      # 按下之前最多留 250 毫秒
    base = down or keep[0][0]
    stem = safe_name(v["name"])
    meta = [round(t - base) for t, b in keep]
    # 只存最多 24 帧：按下去之后的前 600 毫秒多给格子（动作的细节都在那里），后面隔开取
    early = [i for i, m in enumerate(meta) if 0 <= m <= 600]
    rest = [i for i, m in enumerate(meta) if m > 600]
    every_e = max(1, (len(early) + 17) // 18)
    every_r = max(1, (len(rest) + 5) // 6)
    picks = sorted(set(early[::every_e][:18] + rest[::every_r][:6]))
    for old in folder.glob(stem + "-*.jpg"):
        old.unlink()
    for n, i in enumerate(picks):
        (folder / (stem + "-%03d.jpg" % (n + 1))).write_bytes(keep[i][1])
    (folder / "frames.json").write_text(json.dumps({
        "base": "按下去的那一刻" if down else "第一帧", "ms": [meta[i] for i in picks],
        "all_ms": meta}, ensure_ascii=False), encoding="utf-8")
    S.shots.append(str(folder))
    sheet = make_sheet(folder, stem, len(picks))
    S.say(num + "连拍 %s：共 %d 帧、%d 毫秒；总览图 %d 格，每格是按下之后的第 %s 毫秒（第 0 格%s）。每帧和各自的时间在 %s%s" % (
        v["name"], len(meta), meta[-1], len(picks), "、".join(str(meta[i]) for i in picks), "之前" if picks and meta[picks[0]] < 0 else "",
        folder, "；总览图 " + sheet if sheet else "；没拼总览图（要装 ffmpeg）"))


def make_sheet(folder, stem, count):
    """从连拍里每隔几帧挑一张，拼成一张总览图（最多 24 格），一眼看得出动作分了几段。"""
    ff = shutil.which("ffmpeg")
    if not ff:
        return ""
    every = max(1, (count + 23) // 24)
    cols = min(6, (count + every - 1) // every)
    rows = max(1, (count + every * cols - 1) // (every * cols))
    sheet = folder / (stem + "-总览.jpg")
    try:
        subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(folder / (stem + "-%03d.jpg")),
                        "-vf", "select='not(mod(n\\,%d))',scale=320:-2,tile=%dx%d:padding=4" % (every, cols, rows),
                        "-frames:v", "1", str(sheet)],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return str(sheet) if sheet.is_file() else ""


def read_job(path):
    """读一份步骤表。文件可能还在写：读到一半不是合法的 JSON，就稍后再读。"""
    for _ in range(40):
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            time.sleep(0.1)
    raise CDPError("步骤表读不出来：%s" % path)


def job_summary(S):
    """会话模式里每跑完一份步骤表，前台看到的一行小结（整次的总结果在会话收摊时才写）。"""
    text = "到这一份为止：检查 %d/%d 通过；没反应的点击 %d 次；页面报错 %d 条；用了不存在的贴图 %d 处" % (
        sum(1 for c in S.checks if c["ok"]), len(S.checks), len(S.unreactive), len(S.errors), len(S.missing))
    return text + ("；点击区和画面对不上 %d 处" % len(S.mismatch) if S.mismatch else "")


def finish_job(folder, n, lines, code):
    """一份步骤表跑完了：先写经过，最后写 .done（前台那一半等的就是它）。"""
    (folder / ("%03d.log" % n)).write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / ("%03d.done" % n)).write_text(str(code), encoding="utf-8")


def serve_loop(S, folder, max_idle):
    """会话模式的后台那一半：按编号等步骤表，来一份跑一份。画面一直在，下一份接着上一份往下走。"""
    (folder / "ready").write_text("ok", encoding="utf-8")
    n, idle, any_failed = 1, 0.0, False
    while True:
        job = folder / ("%03d.json" % n)
        if not job.is_file():
            if idle >= max_idle:
                S.say("会话 %d 秒没有新的步骤，自己收摊了" % max_idle)
                break
            time.sleep(0.1)
            idle += 0.1
            continue
        idle = 0.0
        start, code = len(S.log), 0
        if read_job(job) == [{"quit": True}]:
            S.say("玩完了，收摊")
            finish_job(folder, n, S.log[start:] + [job_summary(S)], 0)
            break
        S.stopped = False                                   # 上一份里有没等到的，不挡这一份：接着看、接着点
        try:
            run_steps(S, read_job(job))
            if S.cdp:
                check_textures(S)
        except CDPError as e:
            S.say("停在第 %d 步：%s" % (S.n, e))
            code = 1
            try:
                S.run("1")                                   # 页面还连着吗：连不上就别再等下一份了
            except CDPError:
                finish_job(folder, n, S.log[start:] + [job_summary(S)], code)
                break
        if S.stopped:
            code = 1
        any_failed = any_failed or code == 1
        finish_job(folder, n, S.log[start:] + [job_summary(S)], code)
        n += 1
    S.stopped = any_failed
    for name in ("ready",):                                   # 收摊了：再来调用会重新起一个（画面从头开始）
        try:
            (folder / name).unlink()
        except OSError:
            pass
    (folder / "closed").write_text("ok", encoding="utf-8")


def session_client(ap, args):
    """会话模式的前台那一半：把一份步骤表交给后台，等它跑完，把经过打出来。后台没起，就先把它起起来。"""
    folder = Path(args.session).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if args.end and not (folder / "ready").is_file():
        print("后台已经收摊了，不用再关。")
        return 0
    if not (folder / "ready").is_file():
        if not args.project and not args.url:
            ap.exit(2, "会话的第一次调用要带 --project <游戏目录>（或 --url <地址>），之后的不用。\n")
        cmd = [sys.executable, str(Path(__file__).resolve()), "--serve", str(folder), "--max-idle", str(args.max_idle),
               "--size", args.size, "--dpr", str(args.dpr), "--timeout", str(args.timeout)]
        for key, val in (("--project", args.project), ("--url", args.url), ("--lang", args.lang), ("--chrome", args.chrome)):
            if val:
                cmd += [key, val]
        for flag in ("--touch", "--muted"):
            if getattr(args, flag[2:]):
                cmd.append(flag)
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        popen = {"creationflags": flags} if os.name == "nt" else {"start_new_session": True}
        try:
            (folder / "closed").unlink()
        except OSError:
            pass
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **popen)
        end = time.time() + args.timeout + 40
        while not (folder / "ready").is_file():
            if time.time() > end:
                ap.exit(2, "后台的浏览器没起来。经过在 %s 的 server.log 里；找不到浏览器就用 --chrome 给路径。\n" % folder)
            time.sleep(0.2)
    steps = []
    if not args.end:
        for text in args.steps or []:
            part = json.loads(text if text.strip().startswith("[") else Path(text).read_text(encoding="utf-8-sig"))
            if not isinstance(part, list):
                ap.exit(2, "步骤表要是一个 JSON 数组：%s\n" % text[:80])
            steps += part
        if not steps:
            ap.exit(2, "没给步骤：--steps <步骤表.json>（玩完了用 --end）。\n")
    else:
        steps = [{"quit": True}]
    n = 1 + max([int(p.stem) for p in folder.glob("[0-9][0-9][0-9].json")] or [0])
    tmp, job = folder / ("%03d.tmp" % n), folder / ("%03d.json" % n)
    tmp.write_text(json.dumps(steps, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp), str(job))                            # 整份写好才露出来：后台不会读到一半
    done, end = folder / ("%03d.done" % n), time.time() + args.max_run
    while not done.is_file():
        if (folder / "closed").is_file() or time.time() > end:
            ap.exit(1, "后台没有回话（步骤表里是不是有等不完的等待？）。已经跑到的经过在 %s\n" % (folder / ("%03d.log" % n)))
        time.sleep(0.1)
    print((folder / ("%03d.log" % n)).read_text(encoding="utf-8", errors="replace").rstrip())
    return int(done.read_text(encoding="utf-8").strip() or 0)


def main():
    ap = argparse.ArgumentParser(description="在无头浏览器里真实试玩一个游戏，留下证据")
    ap.add_argument("--project", help="游戏目录（含 index.html）")
    ap.add_argument("--url", help="已经起好的地址")
    ap.add_argument("--steps", action="append",
                    help="步骤表：JSON 文件的路径，或者直接把 JSON 数组写在这里。可以给几个，按顺序接起来"
                         "（进游戏、跳示范这种每张表都要的开头，单独写一个文件，各剧本前面接一份）")
    ap.add_argument("--out", help="截图和连拍放哪儿（默认：游戏目录的 build/shots）")
    ap.add_argument("--session", help="边看边点：同一个会话目录，每次调用接着上一回的画面往下走（第一次调用把浏览器起在后台）")
    ap.add_argument("--end", action="store_true", help="和 --session 一起用：玩完了，关掉后台的浏览器，写结果文件")
    ap.add_argument("--max-idle", type=int, default=900, help="会话模式下这么多秒没有新的步骤，后台自己收摊（默认 900）")
    ap.add_argument("--serve", help=argparse.SUPPRESS)       # 内部用：--session 的后台那一半
    ap.add_argument("--size", default="1280x720", help="窗口大小 宽x高（默认 1280x720）")
    ap.add_argument("--dpr", type=float, default=1, help="像素密度（默认 1；高分屏用 2）")
    ap.add_argument("--touch", action="store_true", help="用手指点（触摸事件），不用鼠标")
    ap.add_argument("--muted", action="store_true", help="地址后面加 ?muted=1（模板认识它：静音调试）")
    ap.add_argument("--lang", help="地址后面加 ?lang=…（模板认识它：临时切语言）")
    ap.add_argument("--chrome", help="Chrome 或 Edge 的路径（不给就自己找）")
    ap.add_argument("--timeout", type=int, default=30, help="等游戏起来最多几秒（默认 30）")
    ap.add_argument("--max-run", type=int, default=900, help="整次最多跑几秒，到了自己停（默认 900）")
    args = ap.parse_args()
    if args.session and not args.serve:
        return session_client(ap, args)                       # 边看边点的前台那一半，不起浏览器
    if not args.project and not args.url:
        ap.exit(2, "要么给 --project <游戏目录>，要么给 --url <地址>。\n")
    if args.serve:                                            # 后台那一半：输出都进会话目录，不占前台
        Path(args.serve).mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(Path(args.serve).resolve() / "server.log", "a", encoding="utf-8", buffering=1)
    try:
        w, h = [int(x) for x in args.size.lower().replace("×", "x").split("x")]
    except ValueError:
        ap.exit(2, "--size 写成 宽x高，例如 1280x720\n")
    browser = find_browser(args.chrome)
    if not browser:
        ap.exit(2, "找不到 Chrome 或 Edge。装一个，或者用 --chrome 给出它的路径。\n")
    steps = None
    for text in args.steps or []:
        part = json.loads(text if text.strip().startswith("[") else Path(text).read_text(encoding="utf-8-sig"))
        if not isinstance(part, list):
            ap.exit(2, "步骤表要是一个 JSON 数组：%s\n" % text[:80])
        steps = (steps or []) + part

    server, root = None, None
    if args.project:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        sys.dont_write_bytecode = True                              # 不在 skill 目录里留 __pycache__
        import serve
        root = Path(args.project).resolve()
        if not (root / "index.html").is_file():
            ap.exit(2, "游戏目录里没有 index.html：%s\n" % root)
        serve.Handler.log_message = lambda *a, **k: None       # 每个文件打一行日志，太吵
        server = serve.make_server(root, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d/" % server.server_address[1]
    else:
        url = args.url
    query = {k: v for k, v in (("muted", "1" if args.muted else None), ("lang", args.lang)) if v}
    if query:
        url += ("&" if "?" in url else "?") + urlencode(query)
    out = (Path(args.out).resolve() if args.out
           else (Path(args.serve).resolve() / "shots" if args.serve else (root or Path.cwd()) / "build" / "shots"))
    out.mkdir(parents=True, exist_ok=True)

    S = Session(out, w, h, args.dpr, args.touch)
    S.timeout = args.timeout * 1000
    code = 0
    proc, profile = None, tempfile.mkdtemp(prefix="v2p-play-")

    def bail():
        # 跑太久：把连接掐断，让等在那里的调用报错返回，后面的收尾照常做
        S.say("跑满了 %d 秒，自己停下（步骤表里可能有等不完的等待；用 --max-run 调）" % args.max_run)
        try:
            S.cdp.sock.shutdown(socket.SHUT_RDWR)
            S.cdp.sock.close()
        except Exception:
            pass
    watchdog = threading.Timer(args.max_run, bail)
    watchdog.daemon = True
    try:
        port = free_port()
        proc = subprocess.Popen([browser, "--headless=new", "--remote-debugging-port=%d" % port, "--user-data-dir=%s" % profile,
                                 "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "--mute-audio",
                                 "--autoplay-policy=no-user-gesture-required", "--disable-background-timer-throttling",
                                 "--disable-renderer-backgrounding", "--disable-features=CalculateNativeWinOcclusion",
                                 "--window-size=%d,%d" % (w, h), "about:blank"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ver = None
        for _ in range(100):
            try:
                ver = http_json("http://127.0.0.1:%d/json/version" % port)
                break
            except Exception:
                if proc.poll() is not None:
                    break
                time.sleep(0.25)
        if not ver:
            raise CDPError("浏览器没起来（%s）。换一个试试：--chrome <路径>" % browser)
        targets = [t for t in http_json("http://127.0.0.1:%d/json/list" % port) if t.get("type") == "page"]
        S.cdp = CDP(targets[0]["webSocketDebuggerUrl"], S.on_event)
        if not args.serve:                                    # 会话模式靠"多久没有新步骤"收摊，不设总时限
            watchdog.start()
        for domain in ("Page", "Runtime", "Log", "Network"):
            S.cdp.call("%s.enable" % domain)
        S.cdp.call("Emulation.setFocusEmulationEnabled", {"enabled": True})
        S.metrics()
        if args.touch:
            S.cdp.call("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})
        S.cdp.call("Page.navigate", {"url": url})
        info = S.ready()
        if not info:
            S.shot("没起来")
            print("游戏没在 %d 秒内起来（window.game 没出现）。画面：%s" % (args.timeout, S.shots[-1]))
            code = 2
        else:
            d, c = info["design"], info["canvas"]
            print("地址 %s" % url)
            print("窗口 %d×%d，像素密度 %g，%s；画布 %d×%d，设计分辨率 %d×%d，倍率 %g%s" % (
                w, h, args.dpr, "手指点" if args.touch else "鼠标点", c["width"], c["height"], d["width"], d["height"], info["rs"],
                "" if info["designKnown"] else "（没找到 config.js，把画布尺寸当设计分辨率）"))
            S.design = d
            try:
                if args.serve:
                    serve_loop(S, Path(args.serve).resolve(), args.max_idle)
                elif steps:
                    run_steps(S, steps)
                else:
                    keys = S.run("__play.activeKeys()")
                    print("在前台的场景：%s；截图 → %s" % ("、".join(keys), S.shot("看一眼")))
                    for k in keys:
                        do_list(S, "", k)
            except CDPError as e:
                print("停在第 %d 步：%s" % (S.n, e))
                try:
                    print("当时的画面：" + S.shot("出错-%d" % S.n))
                except CDPError:
                    pass
                code = 1
            if S.cdp:
                check_textures(S)                                        # 收尾再查一遍：走过的画面有没有留下黑块
    except (CDPError, OSError) as e:
        print("工具出错：%s" % e)
        code = 2
    finally:
        watchdog.cancel()
        try:
            if S.cdp:
                S.cdp.notify("Browser.close")
        except Exception:
            pass
        if proc is not None:
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        for _ in range(6):
            shutil.rmtree(profile, ignore_errors=True)
            if not os.path.isdir(profile):
                break
            time.sleep(0.5)
        if server is not None:
            server.shutdown()

    if code != 2:
        errors, failed = list(S.errors), list(S.failed)
        ext = {k: v for k, v in S.hosts.items() if k not in LOCAL}
        print("")
        print("== 结果")
        print("检查 %d/%d 通过" % (sum(1 for c in S.checks if c["ok"]), len(S.checks)) if S.checks else "没有写检查")
        print("没反应的点击 %d 次%s" % (len(S.unreactive), "：" + "；".join(S.unreactive[:6]) if S.unreactive else ""))
        print("页面报错 %d 条；加载失败 %d 条；弹窗 %d 个；访问过的外部地址 %d 个" % (len(errors), len(failed), len(S.dialogs), len(ext)))
        for e in errors[:8]:
            print("    报错：" + e)
        for f in failed[:8]:
            print("    失败：" + f)
        for d in S.dialogs[:8]:
            print("    弹窗：" + d)
        if S.missing:
            print("    ⚠ 用了不存在的贴图（画面上是黑块）：%s" % "；".join(list(S.missing)[:4]))
        if S.mismatch:
            print("    ⚠ 点击区和画面对不上 %d 处：%s" % (len(S.mismatch), "；".join(
                "%s（第 %d 步：%s）" % (k, v["step"], v["problem"]) for k, v in list(S.mismatch.items())[:4])))
        if errors or failed or S.dialogs or ext or S.stopped or S.missing or any(not c["ok"] for c in S.checks):
            code = 1
        target = out / "play-result.json"
        kept = ""
        if target.is_file():                                  # 上一次的结果不扔：挪成 play-result-N.json（N 越大越新）
            n = 1
            while (out / ("play-result-%d.json" % n)).exists():
                n += 1
            target.replace(str(out / ("play-result-%d.json" % n)))
            kept = "；上一次的留成了 play-result-%d.json" % n
        target.write_text(json.dumps({
            "ok": code == 0, "checks": S.checks, "errors": errors, "failedRequests": failed, "dialogs": S.dialogs,
            "externalHosts": ext, "unreactive": S.unreactive, "missingTextures": S.missing, "hitMismatches": S.mismatch,
            "shots": S.shots, "log": S.log,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print("结果写在 %s%s" % (target, kept))
    sys.exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
