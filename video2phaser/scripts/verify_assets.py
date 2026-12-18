#!/usr/bin/env python3
# coding: utf-8
"""对账：清单、文件、台词表、代码引用四方面对一遍，机器能查的都查。

用法：
  python verify_assets.py --project <游戏目录> [--strict]

查什么：
  结构      index.html 引用的本地文件都在；Phaser 在本地；content.json、assets.json 合法且写明了默认语言；
            模块 import 的文件都在
  图片      清单里每张图：文件在、尺寸对、声明透明的确实带透明通道；网格的格子和尺寸对得上
  声音      台词表里每一句都有音频文件、时长够、不是静音；音效和音乐同理；各语言台词键一致（LG-01）
  引用      代码里用到的台词键、音效名、音乐名都在清单里（写错键名是运行时报错的主要来源）
  孤儿      assets/ 下没有登记的文件
  外链      源码里没有外部网址（游戏要离线可玩）
  体积      合计和单个文件的体积

结果分三级：
  问题   必须修。退出码 1。
  待办   骨架阶段可以有、交付前必须清零：[DEMO] 示例代码、占位音效。加 --strict 时也算失败。
  提醒   看一眼自己判断，不影响退出码。

退出码：0 通过；1 有问题（或 --strict 下有待办）；2 参数或工具的问题。
只读，不改游戏目录。要用 ffprobe 和 ffmpeg。Python 这边只用标准库。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SKIP_DIRS = {"build", "node_modules", ".git", "__pycache__"}
SIZE_TOTAL, SIZE_FILE, SIZE_IMAGE = 10 * 1048576, 5 * 1048576, 1536 * 1024
URL = re.compile(r"https?://", re.I)
IMPORT = re.compile(r"(?:\bfrom\s+|\bimport\s*\(\s*|\bimport\s+)['\"](\.[^'\"]+)['\"]")
TAG = re.compile(r"\b(?:src|href)\s*=\s*[\"']([^\"']+)[\"']", re.I)
# 代码里的三种用法：say('键')、t('键')、label(场景, x, y, '键')
USE_LINE = [re.compile(r"\b(?:say|t)\s*\(\s*['\"]([A-Za-z0-9_\-\.]+)['\"]"),
            re.compile(r"\blabel\s*\(\s*[^,]+,\s*[^,]+,\s*[^,]+,\s*['\"]([A-Za-z0-9_\-\.]+)['\"]")]
USE_SFX = re.compile(r"\bsfx\s*\(\s*['\"]([A-Za-z0-9_\-\.]+)['\"]")
USE_MUSIC = re.compile(r"\bplayMusic\s*\(\s*['\"]([A-Za-z0-9_\-\.]+)['\"]")
USE_DYNAMIC = re.compile(r"\b(?:say|sfx|playMusic)\s*\(\s*(?!['\"])[^)\s]")


def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)


def probe_json(ffprobe, path, entries):
    p = run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", entries, "-of", "json", str(path)])
    if p.returncode != 0:
        return None
    return json.loads(p.stdout.decode("utf-8", "replace"))


def image_info(ffprobe, path):
    data = probe_json(ffprobe, path, "stream=width,height,pix_fmt")
    streams = (data or {}).get("streams") or []
    if not streams:
        return None
    s = streams[0]
    return int(s.get("width") or 0), int(s.get("height") or 0), str(s.get("pix_fmt") or "")


def audio_info(ffprobe, ffmpeg, path):
    """(秒, 峰值 dBFS)。读不出来返回 None。"""
    p = run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    try:
        seconds = float(p.stdout.decode("utf-8", "replace").strip())
    except ValueError:
        return None
    p = run([ffmpeg, "-v", "info", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"])
    m = re.search(r"max_volume:\s*(-?[0-9.]+) dB", p.stderr.decode("utf-8", "replace"))
    return seconds, (float(m.group(1)) if m else -100.0)


class Report:
    def __init__(self):
        self.problems, self.todos, self.notes = [], [], []

    def problem(self, text):
        self.problems.append(text)

    def todo(self, text):
        self.todos.append(text)

    def note(self, text):
        self.notes.append(text)


def strip_comments(text):
    """去掉 // 和 /* */ 注释；字符串里的网址（前面是冒号）不动。"""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"^[ \t]*//.*$|([^:'\"])//.*$", r"\1", text, flags=re.M)


def human(n):
    return "%.1f MB" % (n / 1048576.0) if n >= 1048576 else "%d KB" % (n // 1024)


def load_json(path, what, report):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        report.problem("%s 读不了：%s" % (what, e))
        return None


def verify(project, tools):
    ffprobe, ffmpeg = tools
    r = Report()
    content = load_json(project / "content.json", "content.json", r)
    manifest = load_json(project / "assets.json", "assets.json", r)
    files = [p for p in project.rglob("*") if p.is_file()
             and not (set(p.relative_to(project).parts) & SKIP_DIRS)]

    # ---- 结构
    index = project / "index.html"
    if not index.is_file():
        r.problem("没有 index.html")
    else:
        html = index.read_text(encoding="utf-8", errors="replace")
        for ref in TAG.findall(html):
            if URL.match(ref) or ref.startswith(("data:", "#")):
                continue
            target = project / ref.split("?")[0].split("#")[0]
            if not target.exists():
                r.problem("index.html 引用的文件不存在：%s" % ref)
        if not (project / "lib" / "phaser.min.js").is_file():
            r.problem("lib/phaser.min.js 不在本地（游戏要离线可玩，不能用 CDN）")
        if not list((project / "lib").glob("*LICENSE*")):
            r.problem("lib/ 里没有 Phaser 的许可文件（lib/PHASER-LICENSE.md）")
    # 自己写的代码：lib/ 里是第三方库，不扫
    sources = [p for p in files if p.relative_to(project).parts[0] != "lib"
               and p.suffix in (".js", ".mjs", ".html", ".css")]
    demos = []
    for src in sources:
        text = src.read_text(encoding="utf-8", errors="replace")
        for ref in IMPORT.findall(text):
            if not (src.parent / ref).resolve().exists():
                r.problem("import 的文件不存在：%s → %s" % (src.relative_to(project).as_posix(), ref))
        code = strip_comments(text)
        for m in URL.finditer(code):
            r.problem("源码里有外部网址，游戏要离线可玩：%s：…%s…" % (
                src.relative_to(project).as_posix(), code[max(0, m.start() - 30):m.start() + 40].replace("\n", " ")))
        if "[DEMO]" in text:
            demos.append(src.relative_to(project).as_posix())
    if demos:
        r.todo("模板的示例代码还在：%s（换成自己的玩法）" % "、".join(demos))

    if not manifest:
        return r, 0, 0
    audio = manifest.get("audio") or {}
    images = manifest.get("images") or {}
    listed = set()

    # ---- 图片
    for image_id, item in sorted(images.items()):
        rel = item.get("file")
        if not rel:
            continue                                             # source 是 code 的图没有文件
        path = project / rel
        if not path.is_file():
            r.problem("图片清单里的文件不存在：%s → %s" % (image_id, rel))
            continue
        listed.add(path.resolve())
        info = image_info(ffprobe, path)
        if not info:
            r.problem("不是能读的图片：%s" % rel)
            continue
        size = item.get("size")
        if size and (list(size) != [info[0], info[1]]):
            r.problem("图片尺寸和清单不符：%s 清单 %dx%d，实际 %dx%d" % (image_id, size[0], size[1], info[0], info[1]))
        if item.get("transparent") and "a" not in info[2].replace("gray", "").replace("pal8", ""):
            r.problem("清单说透明，文件没有透明通道：%s（%s）" % (image_id, info[2]))
        grid = item.get("grid")
        if grid and size:
            if size[0] % grid[0] or size[1] % grid[1]:
                r.problem("网格除不尽：%s %dx%d 分成 %d×%d" % (image_id, size[0], size[1], grid[0], grid[1]))
            elif item.get("cell") and list(item["cell"]) != [size[0] // grid[0], size[1] // grid[1]]:
                r.problem("格子尺寸和清单不符：%s" % image_id)
        if path.stat().st_size > SIZE_IMAGE:
            r.note("图片偏大：%s %s（透明图留 PNG，不透明的转 JPG，或缩小到游戏里实际显示的大小）" % (rel, human(path.stat().st_size)))

    # ---- 声音
    def check_audio(rel, what, low=0.2, high=None, label=""):
        path = project / rel
        if not path.is_file():
            r.problem("%s的音频文件不存在：%s" % (what, rel))
            return None
        listed.add(path.resolve())
        info = audio_info(ffprobe, ffmpeg, path)
        if not info:
            r.problem("读不出音频：%s" % rel)
            return None
        seconds, peak = info
        if seconds < low:
            r.problem("%s的音频太短：%s 只有 %.2f 秒" % (what, rel, seconds))
        if peak < -40:
            r.problem("%s的音频是静音：%s（峰值 %s dB）" % (what, rel, peak))
        if high and seconds > high:
            r.note("%s偏长：%s %.1f 秒%s" % (what, rel, seconds, label))
        return seconds
    if content:
        languages = content.get("languages") or [content.get("defaultLanguage") or "zh-Hans"]
        default = content.get("defaultLanguage")
        if not default:
            r.problem("content.json 没有写 defaultLanguage：游戏默认用哪种语言要写明（跟视频的语言）")
        elif default not in languages:
            r.problem("content.json 的 defaultLanguage（%s）不在 languages %s 里" % (default, languages))
        strings = content.get("strings") or {}
        silent = set(content.get("silent") or [])
        keys_of = {lang: set(strings.get(lang) or {}) for lang in languages}
        if len(languages) > 1:
            base = keys_of[languages[0]]
            for lang in languages[1:]:
                for missing in sorted(base - keys_of[lang]):
                    r.problem("%s 缺少台词键 \"%s\"（%s 里有）" % (lang, missing, languages[0]))
                for extra in sorted(keys_of[lang] - base):
                    r.problem("%s 多出台词键 \"%s\"（%s 里没有）" % (lang, extra, languages[0]))
        narrated = content.get("voice", "all") == "all"
        spoken = 0
        for lang in languages:
            lines = (audio.get("lines") or {}).get(lang) or {}
            for key in sorted(keys_of[lang] - silent):
                entry = lines.get(key)
                if not narrated:
                    continue
                spoken += 1
                if not entry or not entry.get("file"):
                    r.problem("台词没有音频：%s / \"%s\"（gen_audio.py speech --lang %s --missing）" % (lang, key, lang))
                    continue
                check_audio(entry["file"], "台词 \"%s\" " % key)
        for voice_id, voice in sorted((audio.get("voices") or {}).items()):
            anchor = voice.get("anchor")
            if anchor and not (project / anchor).is_file():
                r.problem("音色锚点文件不存在：%s → %s" % (voice_id, anchor))
            elif anchor:
                listed.add((project / anchor).resolve())
        placeholders = []
        for sfx_id, item in sorted((audio.get("sfx") or {}).items()):
            if not item.get("file"):
                r.problem("音效没有登记文件：%s" % sfx_id)
                continue
            check_audio(item["file"], "音效 \"%s\" " % sfx_id, low=0.03, high=3.0, label="（音效最好 1–3 秒）")
            if item.get("source") == "template":
                placeholders.append(sfx_id)
        if placeholders:
            r.todo("占位音效还没换成生成的：%s（gen_audio.py sfx --id <名字> --desc \"…\"）" % "、".join(placeholders))
        for music_id, item in sorted((audio.get("music") or {}).items()):
            if item.get("file"):
                seconds = check_audio(item["file"], "音乐 \"%s\" " % music_id, low=4.0)
                if seconds and not 8 <= seconds <= 30:
                    r.note("音乐 \"%s\" 循环 %.1f 秒，一般 15–20 秒" % (music_id, seconds))

        # ---- 引用：代码里用到的键
        tables = [keys_of[lang] for lang in languages]
        sfx_ids = set(audio.get("sfx") or {})
        music_ids = set(audio.get("music") or {})
        dynamic_calls = []
        for src in sources:
            if src.suffix not in (".js", ".mjs"):
                continue
            code = strip_comments(src.read_text(encoding="utf-8", errors="replace"))
            rel = src.relative_to(project).as_posix()
            for pattern in USE_LINE:
                for key in set(pattern.findall(code)):
                    if tables and not all(key in t for t in tables):
                        r.problem("代码用到的台词键在 content.json 里没有：%s → \"%s\"" % (rel, key))
            for key in set(USE_SFX.findall(code)) - sfx_ids:
                r.problem("代码用到的音效在 assets.json 里没有：%s → \"%s\"" % (rel, key))
            for key in set(USE_MUSIC.findall(code)) - music_ids:
                r.todo("代码里想要音乐 \"%s\"，assets.json 里还没有（gen_audio.py music --id %s --desc \"…\"）" % (key, key))
            if USE_DYNAMIC.search(code):
                dynamic_calls.append(rel)
        if dynamic_calls:
            r.note("检测到动态传参的音频/台词调用（静态正则不校验具体键，请在实机试玩中核对）：%s" % "、".join(sorted(dynamic_calls)))

    # ---- 孤儿
    orphans = [p for p in files if p.relative_to(project).parts[:1] == ("assets",) and p.resolve() not in listed]
    for p in orphans:
        r.problem("assets/ 下有没登记的文件：%s（登记进 assets.json，或者删掉）" % p.relative_to(project).as_posix())

    # ---- 体积
    total = sum(p.stat().st_size for p in files)
    biggest = max(files, key=lambda p: p.stat().st_size) if files else None
    if biggest and biggest.name == "phaser.min.js":
        rest = [p for p in files if p.name != "phaser.min.js"]
        biggest = max(rest, key=lambda p: p.stat().st_size) if rest else None
    if total > SIZE_TOTAL:
        r.note("合计 %s，超过 10 MB：WAV 换 MP3、透明图只给真正需要的、背景转 JPG" % human(total))
    if biggest and biggest.stat().st_size > SIZE_FILE:
        r.note("单个文件偏大：%s %s" % (biggest.relative_to(project).as_posix(), human(biggest.stat().st_size)))
    return r, total, spoken


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="对账：清单、文件、台词表、代码引用")
    ap.add_argument("--project", required=True, help="游戏目录")
    ap.add_argument("--strict", action="store_true", help="待办也算失败（交付前用）")
    args = ap.parse_args()
    project = Path(args.project).resolve()
    if not project.is_dir():
        sys.stderr.write("游戏目录不存在：%s\n" % project)
        return 2
    ffprobe, ffmpeg = shutil.which("ffprobe"), shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        sys.stderr.write("找不到 ffprobe 或 ffmpeg。对账要用它们。\n")
        return 2

    report, total, spoken = verify(project, (ffprobe, ffmpeg))
    failed = len(report.problems) + (len(report.todos) if args.strict else 0)
    print("verify: %s | 问题 %d · 待办 %d · 提醒 %d · 体积 %s%s | %s" % (
        "FAIL" if failed else "PASS", len(report.problems), len(report.todos), len(report.notes), human(total),
        "（--strict）" if args.strict else "", project.name))
    for text in report.problems:
        print("  问题  " + text)
    for text in report.todos:
        print("  待办  " + text)
    for text in report.notes:
        print("  提醒  " + text)
    if failed:
        print("结论：先解决问题%s，再跑一遍。" % ("和待办" if args.strict and report.todos else ""))
    else:
        print("结论：文件、清单、台词表对得上。这只证明东西齐全，好不好玩要真实玩过才知道。")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
