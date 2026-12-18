#!/usr/bin/env python3
# coding: utf-8
"""video2phaser-remix 的自测。

本 skill 默认复用 video2phaser 的脚本和模板。这里查四件事：
  1. 本 skill 的 SKILL.md 没问题，它提到的参考文件都在；
  2. video2phaser 找得到，版本够新，本 skill 指过去的脚本、模板、章节标题都还在；
  3. 本 skill 文档里引用的规则编号（PX-01、L-08 等）在那边找得到，若写了踩坑编号也能校验；
  4. 从这里调那边的脚本，能按 --stages remix 搭出 7 环节骨架、过得了对账。

用法：
  python selftest.py [video2phaser 的目录]
exit 0 = 全部通过。只依赖标准库，不联网；会在临时目录里搭一个骨架，查完删掉。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent.parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RULE_ID = re.compile(r"\b(?:PX|LS|LG|AP|SP|EN|L)-\d{2}\b")
results = []


def expect(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS  " if ok else "FAIL  ") + name)
    if not ok and detail:
        print("   " + detail.strip().replace("\n", "\n   "))


def read(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def missing_headings(text, wanted):
    return [h for h in wanted if not re.search(r"^" + re.escape(h), text, re.M)]


def skill_roots():
    home = Path.home()
    return [HERE.parent, home / ".agents" / "skills", home / ".claude" / "skills",
            home / ".workbuddy" / "skills", home / ".zcode" / "skills"]


def find_skill(name):
    for root in skill_roots():
        if (root / name / "SKILL.md").is_file():
            return root / name
    return None


def run(args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
    return p.returncode, p.stdout.decode("utf-8", "replace").replace("\r\n", "\n")


# ---------------------------------------------------------------- 找 video2phaser
v2p = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else find_skill("video2phaser")
if v2p is None or not (v2p / "SKILL.md").is_file():
    print("FAIL  找不到 video2phaser")
    print("      请将 video2phaser 并排安装，或传参：python selftest.py <video2phaser 目录>")
    sys.exit(1)
print("video2phaser：%s\n" % v2p)

# ---------------------------------------------------------------- 本 skill
skill = read(HERE / "SKILL.md")
name = re.search(r"^name:\s*(\S+)", skill, re.M)
expect("本 skill：SKILL.md 的 name 和目录名一致", name and name.group(1) == HERE.name,
       "name 是 %s，目录名是 %s" % (name.group(1) if name else "（没写）", HERE.name))
desc = re.search(r"^description:\s*(.+)", skill, re.M)
length = len(desc.group(1).strip()) if desc else 0
expect("本 skill：description 在，而且不到 1024 字（现在是 %d 字）" % length, 0 < length < 1024)

docs = sorted((HERE / "references").glob("*.md")) if (HERE / "references").is_dir() else []
expect("本 skill：references/workflow.md 和 references/remix.md 都在",
       all((HERE / "references" / n).is_file() for n in ("workflow.md", "remix.md")))
refs_in_skill = sorted(set(re.findall(r"(?<!V2P/)(?<!\$S/)references/([\w\-]+\.md)", skill)))
for rel in refs_in_skill:
    expect("本 skill：SKILL.md 提到的 references/%s 存在" % rel, (HERE / "references" / rel).is_file())
missing = sorted(set(p.name for p in docs) - set(refs_in_skill))
expect("本 skill：references/ 里没有 SKILL.md 没提到的文件", not missing, "没人读它们：" + "、".join(missing))

# ---------------------------------------------------------------- 那边的文件
skill_v2p = read(v2p / "SKILL.md")
version = re.search(r"v(\d+)\.(\d+)", "\n".join(skill_v2p.splitlines()[:12]))
expect("video2phaser：版本不低于 v1.7",
       version and (int(version.group(1)), int(version.group(2))) >= (1, 7),
       "那边 SKILL.md 开头没有版本号" if not version else "那边的版本是 %s" % version.group(0))
expect("video2phaser：SKILL.md 的 name 是 video2phaser", bool(re.search(r"^name:\s*video2phaser\s*$", skill_v2p, re.M)))

for rel in ("scripts/new_game.py", "scripts/gen_image.py", "scripts/gen_audio.py", "scripts/verify_assets.py",
            "scripts/serve.py", "scripts/play.py", "scripts/frames.py", "scripts/check_build.py", "scripts/store.py",
            "assets/phaser.min.js", "assets/PHASER-LICENSE.md",
            "assets/template/index.html", "assets/template/src/core/ui.js",
            "references/quality.md", "references/assets.md", "references/pitfalls.md"):
    expect("video2phaser：%s 在" % rel, (v2p / rel).is_file())

quality = read(v2p / "references" / "quality.md")
gone = missing_headings(quality, ["## 二、", "## 三、", "## 四、"])
expect("video2phaser：quality.md 的第二到四节还在", not gone, "找不到：" + "、".join(gone))
pitfalls = read(v2p / "references" / "pitfalls.md")
gone = missing_headings(pitfalls, ["## 接口", "## ffmpeg", "## 素材", "## Phaser", "## key"])
expect("video2phaser：pitfalls.md 的接口、ffmpeg、素材、Phaser、key 五节还在", not gone, "找不到：" + "、".join(gone))
expect("video2phaser：模板的界面层 toHud 与 centeredHit 都在",
       "export function toHud" in read(v2p / "assets" / "template" / "src" / "core" / "ui.js")
       and "export function centeredHit" in read(v2p / "assets" / "template" / "src" / "core" / "ui.js"))
expect("video2phaser：模板按倍率出图（RENDER_SCALE）",
       "export const RENDER_SCALE" in read(v2p / "assets" / "template" / "src" / "core" / "ui.js"))

# ---------------------------------------------------------------- 本 skill 引用过去的编号
own = skill + "\n" + "\n".join(read(p) for p in docs)
cited = sorted(set(RULE_ID.findall(own)))
known = set(RULE_ID.findall(quality))
unknown = [rid for rid in cited if rid not in known]
expect("本 skill 引用的 %d 个规则编号，在 quality.md 里都找得到" % len(cited),
       bool(cited) and not unknown, "那边没有这些编号：" + "、".join(unknown))

# 兼容单条与连写形式："pitfalls.md 第 32 条" 或 "pitfalls.md 第 32、33、34 条"
pitfall_refs = set()
for chunk in re.findall(r"pitfalls\.md`?\s*第\s*([\d、，,\s]+)\s*条", own):
    for num in re.findall(r"\d+", chunk):
        pitfall_refs.add(int(num))
if pitfall_refs:
    have = set(int(n) for n in re.findall(r"^(\d+)\. \*\*", pitfalls, re.M))
    bad_nums = sorted(pitfall_refs - have)
    expect("本 skill 引用的踩坑编号（%s）在 pitfalls.md 里都在" % "、".join(map(str, sorted(pitfall_refs))),
           not bad_nums, "缺失编号：" + "、".join(map(str, bad_nums)))

# ---------------------------------------------------------------- 真的调一次那边的脚本
work = Path(tempfile.mkdtemp(prefix="video2phaser-remix-selftest-"))
try:
    game = work / "smoke-game"
    extra = ["--stages", "remix"] if "v1.8" in skill_v2p or (version and (int(version.group(1)), int(version.group(2))) >= (1, 8)) else []
    code, out = run([sys.executable, str(v2p / "scripts" / "new_game.py"), str(game), "--lang", "en", "--size", "1280x720"] + extra)
    expect("从这里调 new_game.py：搭出骨架（页面、进度文件）",
           code == 0 and (game / "index.html").is_file() and (game / "build" / "progress.md").is_file(), out)
    if extra:
        expect("new_game.py --stages remix 生成 7 环节（含 2 改编）进度表",
               "| 2 改编 |" in read(game / "build" / "progress.md"))
    try:
        content = json.loads((game / "content.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        content = {}
    expect("骨架的主语言写成 defaultLanguage", content.get("defaultLanguage") == "en",
           "content.json 里是 %r" % content.get("defaultLanguage"))
    code, out = run([sys.executable, str(v2p / "scripts" / "verify_assets.py"), "--project", str(game)])
    expect("从这里调 verify_assets.py：干净的骨架通过（不加 --strict）", code == 0 and "PASS" in out, out)
finally:
    shutil.rmtree(str(work), ignore_errors=True)

# ---------------------------------------------------------------- 交接的伙伴
if find_skill("phaser-enhance"):
    print("PASS  phaser-enhance 也在：做完之后的优化、体检、整改、送审归它")
else:
    print("提醒  没找到 phaser-enhance：要用的话把它也装上")

print("\n%d/%d checks passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
