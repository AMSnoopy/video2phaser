#!/usr/bin/env python3
# coding: utf-8
"""抽帧看视频：把"两遍看"里重复的手工活做掉——拼总览图、拼细看的条、放大一小块，并把每一格是第几秒打出来。

用法：
  python frames.py probe    <视频>
      时长、显示时的宽高（带旋转标记的以显示为准）、帧率、有没有音轨。
  python frames.py overview <视频> [--out build/frames] [--fps 2] [--start 秒] [--dur 秒]
      第一遍看全貌：按固定间隔抽帧，拼成一张张总览图。
  python frames.py strip    <视频> --at 25.6 [--dur 2] [--fps 10] [--crop 宽:高:左:上 | --frac 宽:高:左:上] [--cell 120x90] [--out build/frames]
      第二遍看细：从某一秒起抽成一条。--crop 只看画面的一部分（像素，按显示方向）；--frac 是占画面的比例（0–1）。
      裁了会放大：一帧很小，一张图能放几十格。再配 --cell 把格子调小，一张能放上百帧——用来确认"某个东西这一段里有没有被碰过"。
  python frames.py zoom     <视频> --at 25.9 [26.0 …] [--crop … | --frac …] [--scale 5] [--grid [N]] [--tag 名字] [--out build/frames]
      把某一刻放大了认小字和图标。给几个时刻就各出一张，另拼一张对比图（同一个东西换个状态是什么样子）。
      --grid 画格子（细线每 N 像素一条，粗线每 5N 一条；小视频默认 20，大视频默认 50），照着数出裁剪框。
  python frames.py scenes   <视频> [--thresh 0.05] [--gap 1] [--out build/frames]
      长视频先找"哪里有事"：画面突变的时间点，各存一张。
  python frames.py volume   <视频> [--win 2] [--start 0] [--dur 秒] [--out build/frames]
      一段一段量响度，对上画面里的事件。
  python frames.py motion   <视频> [--crop 宽:高:左:上 | --frac …] [--thresh 8] [--gap 0.15] [--start 0] [--dur 秒] [--out build/frames]
      逐帧和前一帧比，列出什么时候、哪里变了——按视频自己的帧率，一帧不漏。看整个画面，或者用 --crop 只盯一小块
      （一个键、一个图标）。"它全程有没有被碰过""按下是哪几帧"到这里来问，比在拼图上用眼睛找可靠。

只用 Python 标准库和 ffmpeg、ffprobe。每条 ffmpeg 命令有时限（--timeout，默认 300 秒）。
退出码：0 成功；1 ffmpeg 没跑成或者没出文件；2 用法或环境的问题（找不到 ffmpeg、参数不对）。

文件按时间命名：sheet_00m22s5-00m30s_2fps.jpg、strip_00m25s6-00m27s6_10fps.jpg、zoom_00m25s9.png（裁了的带左上角：zoom_00m25s9_165x10.png）。
每一格是第几秒都打出来，不用心算。那是名义时间（起始秒 + 第几格 ÷ 每秒几帧），和那一格真正的时刻差不到一格。
strip 和 zoom 都是逐帧准的（实测：按键变深的那几帧，两种取法取到的和逐帧比对的结果一致）。一次按下只有两三帧长：
它在哪几帧，先问 motion，再用 zoom 取那几个时刻。缩小过的拼图上，细微的深浅、快慢看不准——拿不准，就量。
drawtext 在有些 Windows 上会闪退，所以时间不打在图上，打在屏幕上。
拼好的图宽、高都不超过 1560 像素：再大，看图时会被缩小，格子里的细节就没了。
"""
import argparse
import json
import math
import operator
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

NO_WINDOW = 0x08000000 if os.name == "nt" else 0
SHEET_MAX = 1560          # 拼好的图宽、高都不超过它
PAD = 4                   # 格和格之间的缝
OVERVIEW_BOX = (500, 300)  # 总览图里一格最大多大
OVERVIEW_FPS = 2.0         # 总览默认每秒几帧
STRIP_BOX = (360, 220)    # 细看的条里一格最大多大
MOTION_WIDTH = 160        # motion 比较用的宽度：不超过它。小细节并进小块，比较快，也不受噪声干扰
BLOCK = 8                 # motion：多少像素见方算一小块（按键这么大的东西占得下好几块）


class Fail(Exception):
    """ffmpeg 没跑成，或者没出文件。"""


class Usage(Exception):
    """参数或环境的问题。"""


# ---------------------------------------------------------------- 纯计算（自测用）
def time_name(t):
    """秒数写成文件名里的时间：25.6 → 00m25s6，7.5 → 00m07s5，125.04 → 02m05s0，59.96 → 01m00s0。"""
    tenths = int(math.floor(t * 10 + 0.5))
    minutes, rest = divmod(tenths, 600)
    seconds, tenth = divmod(rest, 10)
    return "%02dm%02ds%d" % (minutes, seconds, tenth)


def num_text(x):
    """数字打成字：10 → 10，0.5 → 0.5。"""
    return ("%.3f" % x).rstrip("0").rstrip(".")


def num_name(x):
    """数字写进文件名：10 → 10，0.5 → 0p5。"""
    return num_text(x).replace(".", "p")


def even(n):
    return max(2, int(round(float(n) / 2.0)) * 2)


def fit(width, height, box_w, box_h, fill=False):
    """把 width×height 装进 box_w×box_h。fill 为假只缩不放（小视频保持原尺寸）；为真放满，最多放大 8 倍。"""
    ratio = min(box_w / float(width), box_h / float(height))
    ratio = min(ratio, 8.0) if fill else min(ratio, 1.0)
    return even(width * ratio), even(height * ratio)


def grid(width, height, box, fill=False):
    """一格多大、一张放几列几行：格子装进 box，整张图不超过 SHEET_MAX。返回 (列, 行, 格宽, 格高)。"""
    cell_w, cell_h = fit(width, height, box[0], box[1], fill)
    cols = max(1, min(SHEET_MAX // (cell_w + PAD), 12))
    rows = max(1, min(SHEET_MAX // (cell_h + PAD), 12))
    return int(cols), int(rows), cell_w, cell_h


def parse_box(text):
    """格子多大：宽x高，例如 120x90。"""
    m = re.fullmatch(r"\s*(\d{2,4})\s*[x×*]\s*(\d{2,4})\s*", str(text))
    if not m:
        raise Usage("格子大小写成 宽x高，例如 120x90")
    return int(m.group(1)), int(m.group(2))


def parse_crop(text, width, height, frac=False):
    """裁剪框 宽:高:左:上。frac 为假是像素（按显示方向），为真是占画面的比例（0–1）。超出画面的收回来，都取成偶数。"""
    try:
        parts = [float(p) for p in str(text).split(":")]
        if len(parts) != 4 or any(p != p or p in (float("inf"), float("-inf")) for p in parts):
            raise ValueError
    except ValueError:
        raise Usage("裁剪框写成 宽:高:左:上" + ("，比例是 0 到 1 之间的小数，例如 0.3:0.4:0.1:0.05" if frac else "，像素，例如 230:150:20:50"))
    w = parts[0] * (width if frac else 1)
    h = parts[1] * (height if frac else 1)
    x = parts[2] * (width if frac else 1)
    y = parts[3] * (height if frac else 1)
    if w <= 0 or h <= 0:
        raise Usage("裁剪框的宽和高要大于 0")
    w, h = min(w, width), min(h, height)
    x, y = min(max(x, 0.0), width - w), min(max(y, 0.0), height - h)
    x, y = int(x) // 2 * 2, int(y) // 2 * 2
    w, h = even(w), even(h)
    if x + w > width:
        w = even(width - x)
    if y + h > height:
        h = even(height - y)
    return int(w), int(h), int(x), int(y)


def display_size(stream):
    """视频显示时的 (宽, 高, 是否带旋转标记)。手机竖拍的文件里宽高可能是反的，以显示为准。"""
    width, height = int(stream["width"]), int(stream["height"])
    rotation = 0
    for side in stream.get("side_data_list") or []:
        rotation = int(float(side.get("rotation") or 0)) or rotation
    rotation = rotation or int(float((stream.get("tags") or {}).get("rotate") or 0))
    turned = rotation % 360 in (90, 270)
    return (height, width, True) if turned else (width, height, False)


# ---------------------------------------------------------------- 跑 ffmpeg
def tools():
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise Usage("找不到 ffmpeg 或 ffprobe。装好，或者把它们所在的目录加进 PATH。")
    return ffmpeg, ffprobe


def run(cmd, timeout):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                           creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise Fail("ffmpeg 超过 %d 秒没跑完，已经停掉。把范围改小（--start、--dur），或者调大 --timeout。" % timeout)
    if p.returncode != 0:
        lines = [ln for ln in p.stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
        raise Fail("ffmpeg 没跑成（退出码 %d）%s" % (p.returncode, ("：" + " | ".join(lines[-3:])) if lines else ""))
    return p


def made(path):
    """退出码是 0 不代表有输出（ffmpeg 的老脾气）：以文件为准。"""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise Fail("ffmpeg 说自己成功了，却没有出文件：%s" % path)
    return path


def probe(ffprobe, path):
    if not Path(path).is_file():
        raise Usage("找不到视频：%s" % path)
    try:
        p = subprocess.run([ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, creationflags=NO_WINDOW,
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise Fail("ffprobe 60 秒没读完：%s" % path)
    try:
        data = json.loads(p.stdout.decode("utf-8", "replace"))
        video = [s for s in data["streams"] if s.get("codec_type") == "video"][0]
        audio = [s for s in data["streams"] if s.get("codec_type") == "audio"]
        try:
            duration = float(data["format"]["duration"])
        except (KeyError, ValueError):
            duration = float(video["duration"])
    except (ValueError, KeyError, IndexError, TypeError):
        raise Fail("读不出视频的信息（不是视频文件，或者它坏了）：%s" % p.stderr.decode("utf-8", "replace").strip()[-300:])
    rate = str(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1")
    try:
        num, den = rate.split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    except ValueError:
        fps = float(rate) if rate.replace(".", "", 1).isdigit() else 0.0
    width, height, turned = display_size(video)
    return {"duration": duration, "width": width, "height": height, "turned": turned,
            "stored": (int(video["width"]), int(video["height"])), "codec": video.get("codec_name") or "?", "fps": fps,
            "audio": audio}


def prepare_out(folder):
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    return out


def region(args, width, height):
    """这一条/这一张看画面的哪一块：(宽, 高, 左, 上, 是不是裁了)。"""
    if args.crop and args.frac:
        raise Usage("--crop 和 --frac 只给一个")
    if args.crop or args.frac:
        w, h, x, y = parse_crop(args.crop or args.frac, width, height, frac=bool(args.frac))
        return w, h, x, y, True
    return width, height, 0, 0, False


def print_rows(count, cols, start, step, indent="    "):
    """按行打出每一格是第几秒。count 是有画面的格数，按行从左到右数。"""
    decimals = 1 if step >= 0.099 else 2
    per_sheet = int(math.ceil(count / float(cols)))
    for r in range(per_sheet):
        cells = [start + (r * cols + c) * step for c in range(cols) if r * cols + c < count]
        print("%s第 %d 行   %s" % (indent, r + 1, "   ".join(("%." + str(decimals) + "f") % t for t in cells)))


def fps_tag(fps):
    return "_%sfps" % num_name(fps)


# ---------------------------------------------------------------- 各条命令
def do_probe(a):
    ffmpeg, ffprobe = tools()
    info = probe(ffprobe, a.video)
    print("%s" % a.video)
    shape = "横屏" if info["width"] >= info["height"] else "竖屏"
    sound = "有音轨（%s）" % ", ".join(s.get("codec_name") or "?" for s in info["audio"]) if info["audio"] else "没有音轨"
    rate = ("每秒 %.2f 帧" % info["fps"]).rstrip("0").rstrip(".") if info["fps"] else "帧率读不出"
    print("时长 %.2f 秒 · 显示 %d×%d（%s）· %s，%s · %s" % (info["duration"], info["width"], info["height"], shape,
                                                         info["codec"], rate, sound))
    if info["turned"]:
        print("  文件里存的是 %d×%d，带旋转标记：--crop、--frac 的坐标按显示方向（%d×%d）算。" % (info["stored"] + (info["width"], info["height"])))
    if info["width"] < 800:
        print("  这是小视频（宽不到 800）：小字和图标用 zoom 裁出来放大了认，放大也读不准的写推断。")
    cols, rows, cw, ch = grid(info["width"], info["height"], OVERVIEW_BOX)
    per_sheet = cols * rows / OVERVIEW_FPS
    sheets = int(math.ceil(info["duration"] * OVERVIEW_FPS / (cols * rows)))
    print("  overview（每秒 %s 帧）会出 %d 张总览，一张 %.1f 秒，每格 %d×%d（文件名里写的是首、末两格的时刻）。" % (
        num_text(OVERVIEW_FPS), sheets, per_sheet, cw, ch))
    print("  要裁哪一块：先 zoom --grid 出一张带格子的图，照着量。哪些时刻有东西变了：用 motion 逐帧找。")
    if sheets > 16:
        print("  张数有点多：先 --fps 0.5 认出它分几段，再对每一段用 strip 看细。")
    return 0


def do_overview(a):
    ffmpeg, ffprobe = tools()
    info = probe(ffprobe, a.video)
    start = a.start
    dur = a.dur if a.dur is not None else max(0.0, info["duration"] - start)
    if dur <= 0:
        raise Usage("--start 已经超过了视频时长（%.1f 秒）" % info["duration"])
    cols, rows, cw, ch = grid(info["width"], info["height"], a.cell or OVERVIEW_BOX)
    cells = cols * rows
    step = 1.0 / a.fps
    frames = int(math.ceil(dur / step - 1e-6))
    sheets = int(math.ceil(frames / float(cells)))
    out = prepare_out(a.out)
    for old in out.glob(".sheet_*.jpg"):
        old.unlink()
    if sheets > 16:
        print("提醒：一共 %d 张，有点多。先 --fps 0.5 认出它分几段，再对每一段用 strip 看细。" % sheets)
    vf = "fps=%s,scale=%d:%d:flags=lanczos,tile=%dx%d:padding=%d" % ("%g" % a.fps, cw, ch, cols, rows, PAD)
    cmd = [ffmpeg, "-hide_banner", "-v", "error", "-y", "-an"]
    if start > 0:
        cmd += ["-ss", "%g" % start]
    cmd += ["-t", "%g" % dur, "-i", str(a.video), "-vf", vf, "-q:v", "3", str(out / ".sheet_%02d.jpg")]
    run(cmd, a.timeout)
    made_list = sorted(out.glob(".sheet_*.jpg"))
    if not made_list:
        raise Fail("ffmpeg 没有出图：%s" % a.video)
    print("总览：每秒 %s 帧，%d 列 × %d 行，每格 %d×%d，共 %d 张（%s）" % ("%g" % a.fps, cols, rows, cw, ch, len(made_list), out))
    for k, path in enumerate(made_list):
        first = k * cells
        count = min(cells, frames - first)
        t0, t1 = start + first * step, start + (first + count - 1) * step
        final = out / ("sheet_%s-%s%s.jpg" % (time_name(t0), time_name(t1), fps_tag(a.fps)))
        path.replace(str(final))
        tail = "" if count == cells else "（最后 %d 格是空的）" % (cells - count)
        print("── %s   每格 %s 秒%s" % (final.name, num_text(step), tail))
        print_rows(count, cols, t0, step)
    return 0


def do_strip(a):
    ffmpeg, ffprobe = tools()
    info = probe(ffprobe, a.video)
    if a.at >= info["duration"]:
        raise Usage("--at %g 秒已经超过了视频时长（%.1f 秒）" % (a.at, info["duration"]))
    dur = min(a.dur, info["duration"] - a.at)
    w, h, x, y, cropped = region(a, info["width"], info["height"])
    cols, rows_max, cw, ch = grid(w, h, a.cell or STRIP_BOX, fill=cropped)
    step = 1.0 / a.fps
    frames = max(1, int(math.ceil(dur / step - 1e-6)))
    per_sheet = cols * rows_max
    sheets = int(math.ceil(frames / float(per_sheet)))
    rows = min(rows_max, int(math.ceil(frames / float(cols)))) if sheets == 1 else rows_max
    out = prepare_out(a.out)
    for old in out.glob(".strip_*.jpg"):
        old.unlink()
    chain = ["fps=%s" % ("%g" % a.fps)]
    if cropped:
        chain.append("crop=%d:%d:%d:%d" % (w, h, x, y))
    chain += ["scale=%d:%d:flags=lanczos" % (cw, ch), "tile=%dx%d:padding=%d" % (cols, rows, PAD)]
    target = out / (".strip_%02d.jpg" if sheets > 1 else "strip_%s-%s%s.jpg" % (
        time_name(a.at), time_name(a.at + (frames - 1) * step), fps_tag(a.fps)))
    cmd = [ffmpeg, "-hide_banner", "-v", "error", "-y", "-an", "-ss", "%g" % a.at, "-t", "%g" % (frames * step),
           "-i", str(a.video), "-vf", ",".join(chain), "-q:v", "3", str(target)]
    run(cmd, a.timeout)
    made_list = sorted(out.glob(".strip_*.jpg")) if sheets > 1 else [made(target)]
    if sheets > 1:
        made_list = []
        for k in range(sheets):
            first = k * per_sheet
            count = min(per_sheet, frames - first)
            final = out / ("strip_%s-%s%s.jpg" % (time_name(a.at + first * step), time_name(a.at + (first + count - 1) * step),
                                                  fps_tag(a.fps)))
            (out / (".strip_%02d.jpg" % (k + 1))).replace(str(final))
            made_list.append(final)
    what = "只看 %d×%d 那一块（左上角在 %d,%d），" % (w, h, x, y) if cropped else "整幅画面，"
    print("细看：从第 %g 秒起 %s 秒，每秒 %s 帧（每格 %s 秒），%d 列 × %d 行，每格 %d×%d%s" % (
        a.at, "%g" % (frames * step), "%g" % a.fps, num_text(step), cols, rows, cw, ch,
        ("，" + what + "放大 %.1f 倍" % (cw / float(w))) if cropped else ""))
    first_total = 0
    for path in made_list:
        made(path)
        count = min(per_sheet, frames - first_total)
        print("── %s" % path.name)
        print_rows(count, cols, a.at + first_total * step, step)
        first_total += per_sheet
    return 0


def do_zoom(a):
    ffmpeg, ffprobe = tools()
    info = probe(ffprobe, a.video)
    w, h, x, y, cropped = region(a, info["width"], info["height"])
    for t in a.at:
        if t >= info["duration"]:
            raise Usage("--at %g 秒已经超过了视频时长（%.1f 秒）" % (t, info["duration"]))
    scale = a.scale if a.scale is not None else (5.0 if cropped else min(4.0, 1500.0 / w))
    scale = min(scale, 2000.0 / w)
    parts = []
    g = a.grid or (20 if info["width"] < 800 else 50)
    if a.grid is not None:
        parts.append("drawgrid=w=%d:h=%d:t=1:c=red@0.4" % (g, g))
        parts.append("drawgrid=w=%d:h=%d:t=2:c=yellow@0.9" % (g * 5, g * 5))
    if cropped:
        parts.append("crop=%d:%d:%d:%d" % (w, h, x, y))
    parts.append("scale=iw*%.4f:-2:flags=lanczos" % scale)
    vf = ",".join(parts)
    out = prepare_out(a.out)
    stem = "_%dx%d" % (x, y) if cropped else ""
    if a.tag:
        stem += "_" + re.sub(r"[^\w-]+", "_", a.tag).strip("_")
    files = []
    for t in sorted(a.at):
        final = out / ("zoom_%s%s.png" % (time_name(t), stem))
        cmd = [ffmpeg, "-hide_banner", "-v", "error", "-y", "-an", "-ss", "%g" % t, "-i", str(a.video),
               "-frames:v", "1", "-vf", vf, str(final)]
        run(cmd, a.timeout)
        made(final)
        files.append(final)
        print("第 %g 秒 → %s%s" % (t, final, ("（裁 %d×%d，左上角在 %d,%d，放大 %.1f 倍）" % (w, h, x, y, scale)) if cropped
                                 else "（放大 %.2f 倍）" % scale))
    if a.grid is not None:
        print("  细线每 %d 像素一条，粗线每 %d 像素一条，从画面左上角数；量好要裁哪一块，写成 --crop 宽:高:左:上。" % (g, g * 5))
    if len(files) > 1:
        cols = len(files) if len(files) <= 4 else int(math.ceil(math.sqrt(len(files))))
        rows = int(math.ceil(len(files) / float(cols)))
        final = out / ("compare_%s-%s%s.png" % (time_name(sorted(a.at)[0]), time_name(sorted(a.at)[-1]), stem))
        inputs, chain = [], []
        for i in range(len(files)):
            inputs += ["-i", str(files[i])]
            chain.append("[%d:v]" % i)
        graph = "".join(chain) + "concat=n=%d:v=1:a=0,tile=%dx%d:padding=%d" % (len(files), cols, rows, PAD)
        cmd = [ffmpeg, "-hide_banner", "-v", "error", "-y"] + inputs + ["-filter_complex", graph, str(final)]
        run(cmd, a.timeout)
        made(final)
        print("对比图 → %s（按顺序：%s）" % (final.name, "、".join("%g 秒" % t for t in sorted(a.at))))
    return 0


def do_scenes(a):
    ffmpeg, ffprobe = tools()
    info = probe(ffprobe, a.video)
    out = prepare_out(a.out)
    for old in out.glob(".scene_*.jpg"):
        old.unlink()
    width = min(fit(info["width"], info["height"], 960, 600)[0], info["width"])
    expr = "if(gt(scene,%g),if(isnan(prev_selected_t),1,gt(t-prev_selected_t,%g)),0)" % (a.thresh, a.gap)
    vf = "select='%s',scale=%d:-2:flags=lanczos,showinfo" % (expr, width)
    tmp = out / ".scene_%03d.jpg"
    p = run([ffmpeg, "-hide_banner", "-v", "info", "-nostats", "-y", "-an", "-i", str(a.video), "-vf", vf,
             "-fps_mode", "vfr", "-q:v", "3", str(tmp)], a.timeout)
    times = [float(m) for m in re.findall(r"pts_time:\s*(-?[\d.]+)", p.stderr.decode("utf-8", "replace"))]
    made_list = sorted(out.glob(".scene_*.jpg"))
    if not made_list:
        print("没有找到画面突变（阈值 %g）。调低 --thresh 再试；游戏录屏镜头固定，阈值要从 0.05 起，别用 0.3。" % a.thresh)
        return 0
    shown, used = [], set()
    for i, path in enumerate(made_list):
        t = times[i] if i < len(times) else 0.0
        name = "scene_%s.jpg" % time_name(t)
        if name in used:
            name = "scene_%s_%d.jpg" % (time_name(t), i)
        used.add(name)
        path.replace(str(out / name))
        shown.append((t, name))
    print("画面突变的地方（阈值 %g，相隔不到 %g 秒的只留头一个），共 %d 处（%s）：" % (a.thresh, a.gap, len(shown), out))
    line = []
    for t, name in shown:
        line.append("%g" % t)
        if len(line) == 12:
            print("  " + "   ".join(line))
            line = []
    if line:
        print("  " + "   ".join(line))
    print("  每处存了一张，名字是 scene_时间.jpg（例如 %s）。换关、出结果一般就在这些时间点的前后：挑那里用 strip 看细。" % shown[0][1])
    print('  突变只认得出"换画面"这一种变化：同一个画面里的小变化它认不出来，还要靠总览图找。')
    return 0


def do_volume(a):
    ffmpeg, ffprobe = tools()
    info = probe(ffprobe, a.video)
    if not info["audio"]:
        raise Usage("这个视频没有音轨")
    start = a.start
    dur = a.dur if a.dur is not None else max(0.0, info["duration"] - start)
    if dur <= 0:
        raise Usage("--start 已经超过了视频时长（%.1f 秒）" % info["duration"])
    count = int(math.ceil(dur / a.win - 1e-6))
    if count > 200:
        raise Usage("要量 %d 段，太多了：把 --win 调大。" % count)
    rows = []
    for i in range(count):
        t0 = start + i * a.win
        length = min(a.win, start + dur - t0)
        p = run([ffmpeg, "-hide_banner", "-v", "info", "-nostats", "-ss", "%g" % t0, "-t", "%g" % length, "-i", str(a.video),
                 "-vn", "-af", "volumedetect", "-f", "null", "-"], min(a.timeout, 120))
        text = p.stderr.decode("utf-8", "replace")
        mean = re.search(r"mean_volume:\s*(-?[\d.]+)", text)
        peak = re.search(r"max_volume:\s*(-?[\d.]+)", text)
        rows.append((t0, t0 + length, float(mean.group(1)) if mean else None, float(peak.group(1)) if peak else None))
    lines = ["响度（dB，越高越响；峰值比两旁明显高出一段的那一行，就是一次动静）"]
    for t0, t1, mean, peak in rows:
        bar = "█" * max(0, min(30, int((peak + 60) / 2))) if peak is not None else ""
        lines.append("  %6.1f–%-6.1f 秒   均值 %6s   峰值 %6s   %s" % (
            t0, t1, "%.1f" % mean if mean is not None else "?", "%.1f" % peak if peak is not None else "?", bar))
    return emit(lines, "volume_%s-%s.txt" % (time_name(start), time_name(start + dur)), a)


# ---------------------------------------------------------------- motion：逐帧找变化
def motion_runs(events, gap, fps):
    """把"哪些帧变了"并成一段段：相邻两次变化隔得不比 gap 远，就算同一段。events 是按时间排好的
    (时刻, 强度, x, y, 是否整幅)。返回 [{start, end, peak, x, y, whole}]。"""
    runs = []
    for t, score, x, y, whole in events:
        if runs and t - runs[-1]["end"] <= gap + 0.5 / fps:
            r = runs[-1]
            r["end"] = t
            r["whole"] = r["whole"] or whole
            if score > r["peak"]:
                r["peak"], r["x"], r["y"] = score, x, y
        else:
            runs.append({"start": t, "end": t, "peak": score, "x": x, "y": y, "whole": whole})
    return runs


def stream_gray(cmd, size, timeout, handle):
    """跑一条逐帧吐 RGB 图的 ffmpeg 命令（每像素 3 个字节）：一帧一帧地交给 handle(序号, 这一帧, 上一帧)，不把整段读进内存。
    返回 (每一帧的 pts_time, 帧数)。"""
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        state = {"killed": False}

        def kill():
            state["killed"] = True
            proc.kill()

        killer = threading.Timer(timeout, kill)
        killer.start()
        try:
            prev, index = None, 0
            while True:
                buf = proc.stdout.read(size)
                if len(buf) < size:
                    break
                handle(index, buf, prev)
                prev, index = buf, index + 1
            proc.stdout.close()
            code = proc.wait()
        finally:
            killer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        err.seek(0)
        text = err.read().decode("utf-8", "replace")
    if state["killed"]:
        raise Fail("ffmpeg 超过 %d 秒没跑完，已经停掉。把范围改小（--start、--dur），或者调大 --timeout。" % timeout)
    if code != 0:
        lines = [ln for ln in text.splitlines() if ln.strip()]
        raise Fail("ffmpeg 没跑成（退出码 %d）%s" % (code, ("：" + " | ".join(lines[-3:])) if lines else ""))
    return [float(m) for m in re.findall(r"pts_time:\s*(-?[\d.]+)", text)], index


def emit(lines, name, a):
    """打到屏幕上；给了 --out 就同时存一份文字。"""
    for line in lines:
        print(line)
    if getattr(a, "out", None):
        target = prepare_out(a.out) / name
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("  存了一份文字：%s" % target)
    return 0


def do_motion(a):
    ffmpeg, ffprobe = tools()
    info = probe(ffprobe, a.video)
    w, h, x, y, cropped = region(a, info["width"], info["height"])
    start = a.start
    dur = a.dur if a.dur is not None else max(0.0, info["duration"] - start)
    if dur <= 0:
        raise Usage("--start 已经超过了视频时长（%.1f 秒）" % info["duration"])
    fps = info["fps"] or 30.0
    k = min(1.0, MOTION_WIDTH / float(w))
    bw = max(BLOCK, int(w * k) // BLOCK * BLOCK)
    bh = max(BLOCK, int(h * k) // BLOCK * BLOCK)
    cols, rows = bw // BLOCK, bh // BLOCK
    total = float(cols * rows)
    chain = []
    if cropped:
        chain.append("crop=%d:%d:%d:%d" % (w, h, x, y))
    chain += ["scale=%d:%d:flags=area" % (bw, bh), "format=rgb24", "showinfo"]
    cmd = [ffmpeg, "-hide_banner", "-v", "info", "-nostats", "-ss", "%g" % start, "-t", "%g" % dur, "-i", str(a.video), "-an",
           "-vf", ",".join(chain), "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    events = []
    sx, sy = w / float(bw), h / float(bh)          # 比较用的像素 → 显示像素

    def handle(i, cur, prev):
        if prev is None:
            return
        d = bytes(map(abs, map(operator.sub, cur, prev)))
        best, bx0, by0, count = 0.0, 0, 0, 0
        stride = bw * 3                                      # 每行多少字节（RGB，每像素 3 个字节）
        for by in range(rows):
            base = by * BLOCK * stride
            for bx in range(cols):
                total_px = 0
                for r in range(BLOCK):
                    o = base + r * stride + bx * BLOCK * 3
                    total_px += sum(d[o:o + BLOCK * 3])
                m = total_px / float(BLOCK * BLOCK * 3)      # 三个通道一起算平均：只换了颜色、亮度没变的变化也算
                if m >= a.thresh:
                    count += 1
                    if m > best:
                        best, bx0, by0 = m, bx, by
        if count:
            events.append([i, best, int((bx0 + 0.5) * BLOCK * sx) + x, int((by0 + 0.5) * BLOCK * sy) + y, count / total >= 0.5])

    times, frames = stream_gray(cmd, bw * bh * 3, a.timeout, handle)
    timed = [(start + (times[e[0]] if e[0] < len(times) else e[0] / fps), e[1], e[2], e[3], e[4]) for e in events]
    runs = motion_runs(timed, a.gap, fps)
    where = "只看 %d×%d 那一块，左上角在 %d,%d" % (w, h, x, y) if cropped else "整幅画面"
    lines = ["逐帧比较（%s；每秒 %.2f 帧，共 %d 帧）：和前一帧比像素（颜色、亮度都算），强度 ≥ %g 才列（0–255）；位置是显示坐标的约数" % (
        where, fps, frames, a.thresh)]
    shown = runs
    if len(runs) > 120:
        shown = [r for r in runs if r["peak"] >= a.thresh * 2]
    if not runs:
        lines.append("  %.3f–%.3f 秒没有变化。" % (start, start + dur))
    for r in shown:
        place = ("整块" if cropped else "整幅") if r["whole"] else "约 (%d,%d)" % (r["x"], r["y"])
        lines.append("  %7.3f–%-7.3f  %s（最高 %.0f）" % (r["start"], r["end"], place, r["peak"]))
    if len(shown) < len(runs):
        lines.append("  （另有 %d 段较小的没列：把 --thresh 调低，或者用 --crop 只盯一小块）" % (len(runs) - len(shown)))
    lines.append("  怎么读：同一处隔一小段变了两次，多半是按下和松开。要看那几帧，用 zoom --at 取这两个时刻。")
    return emit(lines, "motion_%s-%s%s.txt" % (time_name(start), time_name(start + dur), "_%dx%d" % (x, y) if cropped else ""), a)


# ---------------------------------------------------------------- 入口
def positive(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("要写一个数字：%r" % text)
    if value <= 0:
        raise argparse.ArgumentTypeError("要大于 0：%r" % text)
    return value


def nonneg(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("要写一个数字：%r" % text)
    if value < 0:
        raise argparse.ArgumentTypeError("不能是负数：%r" % text)
    return value


def box_arg(text):
    try:
        return parse_box(text)
    except Usage as e:
        raise argparse.ArgumentTypeError(str(e))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="frames.py", description="抽帧看视频：拼总览、拼细条、放大、找突变、量响度。每一格是第几秒打出来。")
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--timeout", type=int, default=300, help="每条 ffmpeg 命令的时限，秒（默认 300）")
    sub = ap.add_subparsers(dest="cmd")

    def command(name, help_text):
        p = sub.add_parser(name, help=help_text, description=help_text, parents=[shared])
        p.add_argument("video", help="视频文件")
        return p

    command("probe", "时长、显示时的宽高、帧率、有没有音轨")
    p = command("overview", "第一遍看全貌：按固定间隔抽帧，拼成总览图")
    p.add_argument("--out", default="build/frames", help="图放在哪（默认 build/frames）")
    p.add_argument("--fps", type=positive, default=2.0, help="每秒抽几帧（默认 2）")
    p.add_argument("--cell", type=box_arg, default=None, help="一格最大多大，宽x高（默认按视频定，不超过 500x300）")
    p.add_argument("--start", type=nonneg, default=0.0, help="从第几秒开始（默认 0）")
    p.add_argument("--dur", type=positive, default=None, help="看多少秒（默认到结尾）")
    p = command("strip", "第二遍看细：从某一秒起抽成一条")
    p.add_argument("--at", type=nonneg, required=True, help="从第几秒开始")
    p.add_argument("--dur", type=positive, default=2.0, help="看多少秒（默认 2）")
    p.add_argument("--fps", type=positive, default=10.0, help="每秒抽几帧（默认 10）")
    p.add_argument("--crop", help="只看画面的一部分：宽:高:左:上，像素，按显示方向")
    p.add_argument("--frac", help="只看画面的一部分：宽:高:左:上，占画面的比例（0–1）")
    p.add_argument("--cell", type=box_arg, default=None,
                   help="一格最大多大，宽x高（默认 360x220 以内；调小了一张能放更多帧，例如 120x90）")
    p.add_argument("--out", default="build/frames", help="图放在哪（默认 build/frames）")
    p = command("zoom", "把某一刻放大了认小字和图标")
    p.add_argument("--at", type=nonneg, nargs="+", required=True, help="第几秒；可以给几个")
    p.add_argument("--crop", help="只放大画面的一部分：宽:高:左:上，像素，按显示方向")
    p.add_argument("--frac", help="只放大画面的一部分：宽:高:左:上，占画面的比例（0–1）")
    p.add_argument("--scale", type=positive, default=None, help="放大几倍（默认：裁了是 5，没裁是放到宽 1500）")
    p.add_argument("--grid", type=positive, nargs="?", const=0, default=None,
                   help="在图上画格子，用来量裁剪框：细线每 N 像素一条（小视频默认 20，大视频默认 50）")
    p.add_argument("--tag", help="文件名后面加一个记号，例如 icon")
    p.add_argument("--out", default="build/frames", help="图放在哪（默认 build/frames）")
    p = command("scenes", "长视频先找哪里有事：画面突变的时间点")
    p.add_argument("--thresh", type=positive, default=0.05, help="多突然才算（默认 0.05；镜头固定的录屏别用 0.3）")
    p.add_argument("--gap", type=positive, default=1.0, help="相隔不到几秒的只留头一个（默认 1）")
    p.add_argument("--out", default="build/frames", help="图放在哪（默认 build/frames）")
    p = command("volume", "一段一段量响度，对上画面里的事件")
    p.add_argument("--win", type=positive, default=2.0, help="每段几秒（默认 2）")
    p.add_argument("--start", type=nonneg, default=0.0, help="从第几秒开始（默认 0）")
    p.add_argument("--dur", type=positive, default=None, help="量多少秒（默认到结尾）")
    p.add_argument("--out", default=None, help="同时把这张表存成文字，放在这个目录里（不给就只打印）")
    p = command("motion", "逐帧比较，列出什么时候、哪里变了（按视频自己的帧率，一帧不漏）")
    p.add_argument("--crop", help="只盯画面的一部分：宽:高:左:上，像素，按显示方向")
    p.add_argument("--frac", help="只盯画面的一部分：宽:高:左:上，占画面的比例（0–1）")
    p.add_argument("--thresh", type=nonneg, default=8.0, help="变化多强才列，0–255（默认 8；只找大的变化就调高）")
    p.add_argument("--gap", type=nonneg, default=0.15, help="隔不到几秒的两次变化算一段（默认 0.15）")
    p.add_argument("--start", type=nonneg, default=0.0, help="从第几秒开始（默认 0）")
    p.add_argument("--dur", type=positive, default=None, help="比多少秒（默认到结尾）")
    p.add_argument("--out", default=None, help="同时把这张表存成文字，放在这个目录里（不给就只打印）")

    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 2
    try:
        return {"probe": do_probe, "overview": do_overview, "strip": do_strip, "zoom": do_zoom, "scenes": do_scenes,
                "volume": do_volume, "motion": do_motion}[a.cmd](a)
    except Usage as e:
        print("用法：%s" % e)
        return 2
    except Fail as e:
        print("没成：%s" % e)
        return 1
    except OSError as e:
        print("没成：%s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
