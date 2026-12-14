#!/usr/bin/env python3
# coding: utf-8
"""收尾核对：把进度表、磁盘、证据三方对一遍，"记录说的"和"实际有的"摆在一起。只读，不改任何东西。

用法：
  python check_build.py --project <游戏目录>

断点恢复时先跑它（别只信进度表）；交付前也跑它（报告里引用的证据，是不是最后一次改动之后留下的）。打印五段：

1. 进度表    build/progress.md 是什么时候写的；哪些环节写着"进行中""未开始"；表里点名、磁盘上却没有的文件。
2. 之后又改过什么    src/、assets/、index.html、content.json 里比进度表新的文件。有，就是进度表落后了，先补记再接着做。
3. 证据是不是最新的    代码和素材最后一次改动是在什么时候；build/ 里的截图、结果文件，有多少是那之前留下的。
                    报告里要引用的证据必须在那之后（修前对照用的旧图除外）。最后一次改动之后一份证据都没有，
                    报告里就不能写"已验证"。
4. 试玩结果    build/ 下每个 play-result*.json：通过没有、检查几条、几条报错、几次没反应的点击。
5. 对账    顺带跑一遍 verify_assets（不加 --strict）；装了 ffmpeg、ffprobe 才跑。

退出码：0 跑完了（它只报告，不当关卡）；2 目录不像游戏目录。
只用 Python 标准库。
"""
import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

STATUS_KEYS = ("进行中", "未开始", "未完成", "完成")   # 按这个次序找：一格里有"未完成"时别认成"完成"
EVIDENCE_EXT = {".png", ".jpg", ".jpeg", ".json"}
NOT_EVIDENCE = ("rejected", "steps")                    # build/ 下这两样不算证据：被拒的素材、步骤表


def stamp(t):
    return time.strftime("%m-%d %H:%M", time.localtime(t)) if t else "没有"


def rel(project, path):
    try:
        return path.relative_to(project).as_posix()
    except ValueError:
        return str(path)


def files_under(*folders):
    """这几个目录里的全部文件：[(路径, 修改时间)]。"""
    out = []
    for folder in folders:
        if not folder.is_dir():
            continue
        for p in folder.rglob("*"):
            if p.is_file():
                try:
                    out.append((p, p.stat().st_mtime))
                except OSError:
                    pass
    return out


def parse_progress(text):
    """进度表里的环节行：[(环节, 状态)]。状态那一格按关键词认，不管它在第几列。"""
    rows = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        for i, cell in enumerate(cells):
            hit = next((k for k in STATUS_KEYS if k in cell), None)
            if hit and i > 0:
                name = next((c for c in reversed(cells[:i]) if c and not c.isdigit()), cells[0])
                rows.append((name, hit))
                break
    return rows


def missing_paths(text, project):
    """进度表里用反引号点名的项目内路径（src/、assets/、build/、lib/ 开头的），磁盘上没有的。"""
    missing = []
    for name in re.findall(r"`([^`\n]+)`", text):
        if name.split("/")[0] not in ("src", "assets", "build", "lib") or " " in name or name in missing:
            continue
        if any(ch in name for ch in "{}*<>|"):           # 写成 play-result-{A,B1}.json、build/*-rec-*/ 这种样式的，不是具体哪个文件
            continue
        if not (project / name).exists():
            missing.append(name)
    return missing


def is_evidence(path):
    return path.suffix.lower() in EVIDENCE_EXT and not any(part in NOT_EVIDENCE for part in path.parts)


def result_line(path, where=""):
    """一个试玩结果文件的一行摘要。where 是它所在的目录（不在 build/ 顶层时带上）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        when = stamp(path.stat().st_mtime)
    except (OSError, ValueError):
        return "   %s%s  读不出这个结果文件" % (where, path.name)
    checks = data.get("checks") or []
    thin = ""
    if not checks and not data.get("shots"):
        thin = "  ← 没写检查、也没截图：只有一段日志，撑不起一条已验证"
    hits = data.get("hitMismatches") or {}
    return "   %s%s（%s）  %s · 检查 %d/%d · 报错 %d · 没反应的点击 %d%s%s" % (
        where, path.name, when, "通过" if data.get("ok") else "没通过", sum(1 for c in checks if c.get("ok")), len(checks),
        len(data.get("errors") or []), len(data.get("unreactive") or []),
        " · ⚠ 点击区和画面对不上 %d 处（没修）" % len(hits) if hits else "", thin)


def build_report(project):
    lines = []
    build = project / "build"
    # ---- 1 进度表
    progress = build / "progress.md"
    rows, missing, p_time = [], [], 0
    if progress.is_file():
        p_time = progress.stat().st_mtime
        text = progress.read_text(encoding="utf-8-sig")
        rows, missing = parse_progress(text), missing_paths(text, project)
        lines.append("1. 进度表 build/progress.md（%s 写的）" % stamp(p_time))
        if rows:
            parts = []
            for status in STATUS_KEYS:
                names = [name for name, s in rows if s == status]
                if names:
                    parts.append("%s %d%s" % (status, len(names), "" if status == "完成" else "（%s）" % "、".join(names)))
            lines.append("   " + " · ".join(parts))
        else:
            lines.append("   表里没有认得出的环节行")
        if missing:
            lines.append("   ⚠ 表里点名、磁盘上却没有的：%s" % "、".join(missing[:8]))
    else:
        lines.append("1. 进度表 build/progress.md：没有这个文件")
    # ---- 2 比进度表新的改动
    code = files_under(project / "src", project / "assets")
    code += [(project / n, (project / n).stat().st_mtime) for n in ("index.html", "content.json") if (project / n).is_file()]
    newer = sorted((f for f in code if p_time and f[1] > p_time + 1), key=lambda f: f[1])
    if not progress.is_file():
        lines.append("2. 进度表之后又改过：—（没有进度表可比）")
    else:
        lines.append("2. 进度表之后又改过：%s%s" % ("没有" if not newer else "%d 个文件" % len(newer),
                                                "" if not newer else "  ← 进度表落后了，先补记再接着做"))
    lines.extend("   %s  %s" % (stamp(t), rel(project, p)) for p, t in newer[-5:])
    # ---- 3 证据是不是最新的
    last = max(code, key=lambda f: f[1]) if code else (None, 0)
    lines.append("3. 代码和素材最后一次改动：%s%s" % (stamp(last[1]), "（%s）" % rel(project, last[0]) if last[0] else ""))
    evidence = [f for f in files_under(build) if is_evidence(f[0])]
    old = sorted((f for f in evidence if f[1] < last[1] - 1), key=lambda f: f[1])
    fresh = sorted((f for f in evidence if f[1] >= last[1] - 1), key=lambda f: f[1])
    lines.append("   build/ 里的截图和结果文件：最后一次改动之后留下的 %d 份，之前的 %d 份" % (len(fresh), len(old)))
    if code and not fresh:
        lines.append('   ⚠ 最后一次改动之后一份证据都没留下：报告里不能写"已验证"，把该玩的再玩一遍')
    lines.extend("   之后的：%s" % rel(project, p) for p, _ in fresh[-6:])
    if old:
        lines.append("   之前的（不能拿来证明现在这一版；修前对照用的旧图除外）：%s 等" % "、".join(p.name for p, _ in old[-5:]))
    # ---- 4 试玩结果
    # 名字里带 play-result 的都算，子目录里的也算（重跑、冷启动的结果常放在子目录里）
    results = sorted((f for f in evidence if "play-result" in f[0].name), key=lambda f: f[1])
    lines.append("4. 试玩结果（build/ 下 %d 个，新的在后；不在顶层的带着目录）" % len(results))
    lines.extend(result_line(p, "" if p.parent == build else rel(project, p.parent) + "/") for p, _ in results[-12:])
    if not results:
        lines.append("   一份都没有")
    # ---- 5 对账
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ffmpeg and ffprobe:
        try:
            sys.dont_write_bytecode = True                     # 不在 skill 目录里留 __pycache__
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import verify_assets
            report = verify_assets.verify(project, (ffprobe, ffmpeg))[0]
            lines.append("5. 对账：问题 %d · 待办 %d" % (len(report.problems), len(report.todos)))
            lines.extend("   问题：" + p for p in report.problems[:5])
        except Exception as e:                                 # noqa: BLE001 - 对账没跑成不该让核对停下，照实写出来
            lines.append("5. 对账没跑成：%r" % (e,))
    else:
        lines.append("5. 对账没跑：找不到 ffmpeg 或 ffprobe")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(prog="check_build.py", description="进度表、磁盘、证据三方核对（只读）")
    ap.add_argument("--project", required=True, help="游戏目录（里面有 index.html）")
    a = ap.parse_args(argv)
    project = Path(a.project).resolve()
    if not (project / "index.html").is_file():
        print("%s 不像游戏目录：里面没有 index.html。" % project)
        return 2
    for line in build_report(project):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
