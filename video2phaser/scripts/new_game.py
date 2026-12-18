#!/usr/bin/env python3
# coding: utf-8
"""搭游戏骨架：复制模板和 Phaser，按视频定好语言和画幅，合成占位音效。

用法：
  python new_game.py <输出目录> --lang <主语言> --video <参考视频> [--also <语言> ...]
  python new_game.py <输出目录> --lang <主语言> --size 宽x高 [--also <语言> ...]

语言和画幅是每个游戏自己的事，模板不替你猜：--lang 必须给（视频是什么语言就写什么）；
画幅给 --video 让脚本按视频的宽高算，或者用 --size 自己写。

产物直接能玩：python serve.py --project <输出目录>
  里面是一个示例回合（找星星），用来说明"指令 → 操作 → 反馈 → 推进"怎么串起来。
  做自己的游戏时把标了 [DEMO] 的逻辑换掉，骨架（加载、声音、重开）留着。

输出目录可以已经存在（比如里面已经有 build/ 抽帧）；已经有 index.html 就拒绝，免得盖掉做好的游戏。
--video 要用 ffprobe 读视频的宽高；其余只依赖 Python 标准库。
"""
import argparse
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL / "assets" / "template"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LANG_CODE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")

RATE = 44100


def suggest_size(width, height):
    """按视频显示时的宽高给出设计分辨率：接近 16:9、9:16 的取整到标准尺寸，其他比例照视频、长边 1280。"""
    ratio = width / float(height)
    even = lambda v: max(2, 2 * int(round(v / 2.0)))               # noqa: E731
    if abs(ratio - 16 / 9.0) < 0.03:
        return 1280, 720
    if abs(ratio - 9 / 16.0) < 0.02:
        return 720, 1280
    if ratio >= 1:
        return 1280, even(1280 / ratio)
    return even(1280 * ratio), 1280


def video_size(ffprobe, path):
    """视频显示时的宽高。手机竖拍的文件里宽高可能是反的（带旋转标记），以显示为准。"""
    p = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-of", "json",
                        "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation",
                        str(path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        s = json.loads(p.stdout.decode("utf-8", "replace"))["streams"][0]
        width, height = int(s["width"]), int(s["height"])
        rotation = 0
        for side in s.get("side_data_list") or []:
            rotation = int(float(side.get("rotation") or 0)) or rotation
        rotation = rotation or int(float((s.get("tags") or {}).get("rotate") or 0))
    except (ValueError, KeyError, IndexError, TypeError):
        raise RuntimeError("读不出视频的宽高：%s" % path)
    return (height, width) if rotation % 360 in (90, 270) else (width, height)


def parse_size(text):
    m = re.fullmatch(r"\s*(\d{3,5})\s*[x×*]\s*(\d{3,5})\s*", text)
    if not m:
        raise ValueError("尺寸写成 宽x高，例如 1280x720")
    w, h = int(m.group(1)), int(m.group(2))
    if not (320 <= w <= 4096 and 320 <= h <= 4096):
        raise ValueError("宽高各要在 320 到 4096 之间")
    return w, h


def write_text(path, text):
    # 统一用 LF：不跟随系统的换行风格
    with open(str(path), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def write_config(target, width, height):
    text = target.read_text(encoding="utf-8")
    text, n = re.subn(r"(width:\s*)\d+", r"\g<1>%d" % width, text, count=1)
    text, m = re.subn(r"(height:\s*)\d+", r"\g<1>%d" % height, text, count=1)
    if n != 1 or m != 1:
        raise RuntimeError("模板 src/config.js 里没找到 width / height")
    write_text(target, text)


def write_content(target, langs):
    """把游戏的几种语言写进 content.json：第一种是默认语言。模板只带中英文的示例文案，
    别的语言先用英文那份占位，示例回合照样能跑；换成自己的玩法时一并换成这个语言的台词。"""
    data = json.loads(target.read_text(encoding="utf-8"))
    strings = data.setdefault("strings", {})
    titles = data.setdefault("title", {})
    for code in langs:
        if code not in strings:
            strings[code] = dict(strings.get("en") or next(iter(strings.values())))
        if code not in titles:
            titles[code] = titles.get("en") or next(iter(titles.values()), "")
    data["languages"] = langs
    data["defaultLanguage"] = langs[0]
    write_text(target, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


# ---------------------------------------------------------------- 占位音效
# 用正弦波合成的四个短音：只是让骨架有声音、让音效通道跑通。正式音效用 gen_audio.py 生成。
def tone(freq, seconds, decay=9.0, attack=0.004, harmonics=(1.0, 0.25)):
    out = []
    for i in range(int(RATE * seconds)):
        t = i / RATE
        env = min(1.0, t / attack) * math.exp(-decay * t)
        v = 0.0
        for k, amp in enumerate(harmonics, start=1):
            v += amp * math.sin(2 * math.pi * freq * k * t)
        out.append(v * env)
    return out


def silence(seconds):
    return [0.0] * int(RATE * seconds)


def join(*parts):
    out = []
    for p in parts:
        out.extend(p)
    return out


def overlay(*parts):
    n = max(len(p) for p in parts)
    return [sum(p[i] if i < len(p) else 0.0 for p in parts) for i in range(n)]


def clamp(samples):
    peak = max(1e-9, max(abs(s) for s in samples))
    gain = 0.6 / peak if peak > 0.6 else 1.0
    return [max(-1.0, min(1.0, s * gain)) for s in samples]


def write_wav(path, samples):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(s * 32767)) for s in clamp(samples)))


def placeholder_sfx(project):
    c6, e6, g5, c5, e5, g3 = 1046.5, 1318.5, 784.0, 523.25, 659.25, 196.0
    files = {
        "tap": join(tone(1100, 0.07, decay=45, attack=0.002)),
        "correct": join(tone(c6, 0.16, decay=10), tone(e6, 0.28, decay=8)),
        "wrong": join(tone(g3, 0.22, decay=9, attack=0.02, harmonics=(1.0,))),
        "win": join(tone(c5, 0.11, decay=8), tone(e5, 0.11, decay=8), tone(g5, 0.11, decay=8),
                    overlay(tone(c6, 0.5, decay=6), tone(e6, 0.5, decay=7), tone(523.25 * 2, 0.5, decay=6))),
    }
    for name, samples in files.items():
        write_wav(project / "assets" / "audio" / "sfx" / (name + ".wav"), samples)
    return sorted(files)


def phaser_version(project):
    try:
        head = (project / "lib" / "phaser.min.js").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return "?"
    m = re.search(r'VERSION:"(\d+\.\d+\.\d+)"', head)
    return m.group(1) if m else "?"


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description="搭游戏骨架：模板 + Phaser + 占位音效；语言和画幅按视频给")
    ap.add_argument("out", help="输出目录（游戏目录）")
    ap.add_argument("--lang", required=True, help="游戏的主语言：视频是什么语言就写什么（en、zh-Hans、ja…）")
    ap.add_argument("--also", action="append", default=[], metavar="语言", help="再加一门语言，可以重复；主语言不变")
    ap.add_argument("--video", help="参考视频：画幅按它显示时的宽高算")
    ap.add_argument("--size", help="设计分辨率，宽x高；不给 --video 时必须给")
    ap.add_argument("--stages", choices=("video", "remix"), default="video",
                    help="progress.md 的环节表：video（默认 6 环节）或 remix（7 环节）")
    args = ap.parse_args()

    langs = [args.lang] + [code for code in args.also if code != args.lang]
    for code in langs:
        if not LANG_CODE.fullmatch(code):
            ap.exit(2, "语言代码不对：%s（写成 en、zh-Hans、ja 这样）\n" % code)
    if args.video:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            ap.exit(2, "找不到 ffprobe：按视频算画幅要用它。装上，或者改用 --size 宽x高。\n")
        try:
            vw, vh = video_size(ffprobe, args.video)
        except (RuntimeError, OSError) as e:
            ap.exit(2, "%s\n" % e)
        width, height = suggest_size(vw, vh)
        source = "跟视频 %dx%d" % (vw, vh)
    elif args.size:
        try:
            width, height = parse_size(args.size)
        except ValueError as e:
            ap.exit(2, "尺寸不对：%s\n" % e)
        source = "自己指定"
    else:
        ap.exit(2, "画幅没定：画幅要跟视频走。给 --video <参考视频> 让脚本按视频算，或者用 --size 宽x高自己写。\n")

    out = Path(args.out).resolve()
    if (out / "index.html").exists():
        print("拒绝：%s 里已经有 index.html，不覆盖做好的游戏。要重来请换个目录。" % out)
        return 1
    if not TEMPLATE.is_dir():
        print("找不到模板：%s" % TEMPLATE)
        return 1

    name = out.name
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        print("提醒：目录名建议只用小写字母、数字和连字符（平台导入会拒绝大写和中文名），现在是：%s" % name)

    shutil.copytree(str(TEMPLATE), str(out), dirs_exist_ok=True)
    (out / "lib").mkdir(exist_ok=True)
    shutil.copyfile(str(SKILL / "assets" / "phaser.min.js"), str(out / "lib" / "phaser.min.js"))
    shutil.copyfile(str(SKILL / "assets" / "PHASER-LICENSE.md"), str(out / "lib" / "PHASER-LICENSE.md"))
    write_config(out / "src" / "config.js", width, height)
    write_content(out / "content.json", langs)
    made = placeholder_sfx(out)
    (out / "build").mkdir(exist_ok=True)
    progress = out / "build" / "progress.md"
    if not progress.exists():
        tpl = PROGRESS_REMIX if args.stages == "remix" else PROGRESS
        write_text(progress, tpl % ("主语言 %s%s · 画幅 %dx%d（%s）" % (
            args.lang, "，另加 " + "、".join(langs[1:]) if len(langs) > 1 else "", width, height, source)))

    print("骨架已搭好：%s" % out)
    print("  设计分辨率 %dx%d（%s）· 主语言 %s · Phaser %s · 占位音效 %d 个（%s）" % (
        width, height, source, "、".join(langs), phaser_version(out), len(made), "、".join(made)))
    print("  试玩：python \"%s\" --project \"%s\"" % (SKILL / "scripts" / "serve.py", out))
    print("  骨架里的示例回合标着 [DEMO]，做完自己的玩法后不能留；示例文案换成你自己的台词。")
    return 0


PROGRESS = """# 进度

断点恢复的唯一依据。任何时刻停下，先更新这里。状态只有：未开始 / 进行中 / 完成。

| 环节 | 状态 | 要点与下一步 |
|---|---|---|
| 0 接单 | 完成 | %s |
| 1 拆解 | 未开始 | 产出 build/analysis.md：规则怎么判、一局怎么走、动作分解 |
| 2 立意 | 未开始 | 产出 build/design.md（跟视频、保住清单） |
| 3 骨架 | 进行中 | 核心玩法用占位美术跑通 |
| 4 素材 | 未开始 | 清单在 assets.json |
| 5 打磨 | 未开始 | 检查逐条留证据：状态截图、镜头位置、动作对照 |
| 6 验收 | 未开始 | 产出 build/report.md |

## 卡点与待定

（没有就写"无"）
"""


PROGRESS_REMIX = """# 进度

断点恢复的唯一依据。任何时刻停下，先更新这里。状态只有：未开始 / 进行中 / 完成。

| 环节 | 状态 | 要点与下一步 |
|---|---|---|
| 0 接单 | 完成 | %s |
| 1 拆解 | 未开始 | 产出 build/analysis.md：规则、流程、动作、精华三栏 |
| 2 改编 | 未开始 | 产出 build/design.md：精华清单、保住清单、核心逻辑与体验设计 |
| 3 骨架 | 进行中 | 核心玩法用占位美术跑通 |
| 4 素材 | 未开始 | 清单在 assets.json |
| 5 打磨 | 未开始 | 逐项检查并留证据 |
| 6 验收 | 未开始 | 产出 build/report.md |

## 卡点与待定

（没有就写"无"）
"""


if __name__ == "__main__":
    raise SystemExit(main())
