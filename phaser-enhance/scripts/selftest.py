#!/usr/bin/env python3
# coding: utf-8
"""standard_tool.py 的自测：在临时目录里搭几个假游戏，检查每条命令的输出和退出码。

改过 standard_tool.py 之后运行：
  python scripts/selftest.py
exit 0 = 全部通过。只依赖标准库，不读写任何真实的游戏目录。
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

sys.dont_write_bytecode = True   # keep the skill folder free of __pycache__
sys.path.insert(0, str(Path(__file__).resolve().parent))
import standard_tool as tool  # noqa: E402

WORK = Path(tempfile.mkdtemp(prefix="phaser-enhance-selftest-"))
results = []


def call(function, **options):
    """Run one command the way the CLI does. Return (exit code, output)."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = function(Namespace(**options)) or 0
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else 1
        if isinstance(stop.code, str):  # the interpreter prints this at exit; do its job while capturing
            out.write(stop.code + "\n")
    return code, out.getvalue().replace("\r\n", "\n")


def expect(name, result, code, has=(), has_not=()):
    got, out = result
    missing = [item for item in has if item not in out]
    extra = [item for item in has_not if item in out]
    results.append(got == code and not missing and not extra)
    print(("PASS  " if results[-1] else "FAIL  ") + name)
    if not results[-1]:
        print("   exit %s (want %s)\n   missing: %s\n   unexpected: %s\n%s" % (got, code, missing, extra, out))


def put(root, rel, text="x"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def audit_of(root):
    return call(tool.audit, game=str(root))


# ---------------------------------------------------------------- verify-rules
expect("verify-rules: rules.md matches canonical", call(tool.verify_rules), 0, ["verify-rules: PASS | 规则 67 条，带数值的 18 条"])

# ---------------------------------------------------------------- audit
plain = WORK / "plain"
put(plain, "index.html", '<link rel="stylesheet" href="src/style.css"><script src="lib/phaser.min.js"></script>'
    '<script type="module" src="src/entry.js"></script>')
put(plain, "lib/phaser.min.js", "var Phaser={};")
put(plain, "lib/PHASER-LICENSE.md", "MIT")
put(plain, "src/style.css", "body{margin:0}")
put(plain, "src/entry.js", 'import { createGame } from "./game.js";\n'
    'import { connectGame } from "../shared/finite-games-v1/game-connection.js";')
put(plain, "src/game.js", 'export function createGame() { const ask = "数一数，再选一个数字。"; return {}; }\n'
    'const shown = `一共有${flowers.length}朵花，请你选一选。`;\nconst unit = "朵";\n')
put(plain, "game.json", json.dumps({"schema": "creator-game-profile/1", "engine": "Phaser", "name": {"zh-Hans": "数数"},
                                    "viewport": {"minWidth": 1024, "minHeight": 672, "landscape": True},
                                    "localization": {"content": ["zh-Hans", "en"]}}))
put(plain, "content.json", json.dumps({"intendedAges": [4, 5],
                                       "strings": {"zh-Hans": {"start": "数一数，再选一个数字。", "help": "一起数"},
                                                   "en": {"start": "Count, then pick."}},
                                       "levels": [{"id": "c1", "name": "第一关", "ages": {"min": 4, "max": 5},
                                                   "activities": [{"id": "c-two"}]}]}))
put(plain, "materials.json", '{"schema": "partner-game-materials/1"}')
put(plain, "dependency-pins.json", json.dumps({"phaser": {"version": "4.2.1", "files": [
    {"path": "lib/phaser.min.js", "sha256": "0" * 64}]}}))
expect("audit: importable game, every clue kind", audit_of(plain), 0,
       ["audit: PASS | 导入障碍 0 · 缺口 0 · 提醒 2 · 线索 4 | plain", "声明年龄 4–5 · 路线 Phaser",
        "结论：可以导入 GEP", "引用了宿主连接层", "关卡 1 个，其中声明了年龄的 1 个",
        "EN-01 代码里可能有内容文本，2 处，共 20 个汉字：src/game.js:1 数一数，再选一个数字、src/game.js:2 朵花，请你选一选",
        "LG-01、LG-02 en 与 zh-Hans 的台词键不一致：en 缺 help；多出 无",
        "LS-03 按 3–4 岁档每句不超过 8 字，有 3 句超了：src/game.js:1 数一数，再选一个数字（9 字）、"
        "src/game.js:2 一共有${flowers.length}朵花，请你选一选（11 字）、content.json strings.zh-Hans.start（9 字）",
        "EN-12 这些依赖文件与 dependency-pins.json 记录的哈希不一致：lib/phaser.min.js"])

scattered = WORK / "scattered"
put(scattered, "index.html")
put(scattered, "src/main.js", 'const unit = "朵";\n')
expect("audit: stray characters in code are still reported", audit_of(scattered), 1,
       ["EN-01 代码里只有零散的汉字，共 1 个：src/main.js"], has_not=["EN-01 代码里可能有内容文本"])
lines, lengths = tool.spoken_lines, tool.spoken_length
cases = [
    ('const t = `一共有${flowers.length}朵花。请你选一选。`;', [("一共有${flowers.length}朵花", 6), ("请你选一选", 5)]),
    ('el.innerHTML = `<h1>有几朵花？</h1><p>数一数，再选一个数字。</p>`;', [("有几朵花", 4), ("数一数，再选一个数字", 9)]),
    ("'一朵、两朵、三朵、四朵、五朵，花园真美！'", [("一朵、两朵、三朵、四朵、五朵，花园真美", 14)]),
    ("a.textContent = '小花园'; b.textContent = '开满花了';", [("小花园", 3), ("开满花了", 4)]),
]
for index, (source, wanted) in enumerate(cases, 1):
    got = [(piece.strip(), lengths(piece)) for piece in lines(source) if tool.cjk(piece)]
    expect("spoken lines: case %d" % index, (0 if got == wanted else 1, repr(got)), 0)

messy = WORK / "messy"
put(messy, "index.html")
put(messy, "src/main.js", 'import { x } from "./gone.js";')
put(messy, "assets/蜜蜂.png", "png")
put(messy, "__pycache__/a.pyc", "pyc")
put(messy, "DELIVERY-INVENTORY.json", "{}")
(messy / "big.bin").write_bytes(b"\0" * (17 * 1048576))
expect("audit: every blocker kind", audit_of(messy), 1,
       ["audit: FAIL | 导入障碍 5 · 缺口 3 · 提醒 1 · 线索 0 | messy", "声明年龄 未声明 · 路线 无法识别",
        "文件名含中文或非 ASCII 字符，工具会拒绝：assets/蜜蜂.png", "单文件超过 16 MiB：big.bin",
        "导入前删掉：__pycache__/a.pyc", "保留文件名", "DELIVERY-INVENTORY.json", "缺 game.json",
        "引用的本地文件不存在，游戏无法启动：src/main.js:1 ./gone.js", "缺 materials.json", "没有许可文件",
        "结论：先解决导入障碍，再补齐缺口"])

raw = WORK / "MyRawProject"
put(raw, "Assets/a.txt")
put(raw, "ProjectSettings/a.txt")
expect("audit: raw project folder is recognised as not a finished game", audit_of(raw), 1,
       ["项目源文件", "路线 项目源文件"], has_not=["缺 game.json"])
put(plain, "game.json", "{oops")
expect("audit: broken game.json is reported once", audit_of(plain), 1,
       ["game.json 不是合法 JSON，工具会把游戏显示成错误状态"], has_not=["game.json 是空的", "缺 game.json"])
age3 = WORK / "age3"
put(age3, "index.html")
put(age3, "game.json", json.dumps({"schema": "creator-game-profile/1", "engine": "Phaser", "name": {"zh-Hans": "幼龄"}}))
put(age3, "content.json", json.dumps({"intendedAges": [3], "strings": {"zh-Hans": {"a": "一二三四五六七八九"}}}))
put(age3, "materials.json", '{"schema": "partner-game-materials/1"}')
put(age3, "lib/LICENSE", "MIT")
expect("audit: LS-03 enforces 8-char limit for ages=[3]", audit_of(age3), 0,
       ["LS-03 按 3–4 岁档每句不超过 8 字"])
en_long = WORK / "en_long"
put(en_long, "index.html")
put(en_long, "game.json", json.dumps({"schema": "creator-game-profile/1", "engine": "Phaser", "name": {"en": "Demo"}}))
put(en_long, "content.json", json.dumps({"intendedAges": [6], "strings": {"en": {
    "long": "Please count every single bright little star floating across the wide night sky right now."}}}))
put(en_long, "materials.json", '{"schema": "partner-game-materials/1"}')
put(en_long, "lib/LICENSE", "MIT")
expect("audit: LS-03 enforces 12-word limit for English strings", audit_of(en_long), 0,
       ["content.json strings.en.long（15 词，上限 12）"])
expect("audit: missing directory", call(tool.audit, game=str(WORK / "nope")), 2, ["游戏目录不存在"])

# ---------------------------------------------------------------- ledger
ledger = plain / "standards-ledger.json"
expect("ledger: check before init", call(tool.ledger_check, game=str(plain)), 2, ["没有台账，先运行 ledger init"])
expect("ledger: init", call(tool.ledger_init, game=str(plain), ages=[5, 4], route="phaser-enhance"), 0, ["年龄 4–5 · 路线 phaser-enhance"])
expect("ledger: file is written with LF line endings", (0 if b"\r\n" not in ledger.read_bytes() else 1, ""), 0)
expect("ledger: init never overwrites", call(tool.ledger_init, game=str(plain), ages=[4], route="new"), 1, ["台账已存在"])
expect("ledger: empty ledger leaves 47 open", call(tool.ledger_check, game=str(plain)), 1,
       ["需人工 0 · 未验证 67", "必须项缺口（AI 可验证的 47 条里 47 条未完成）", "  - 未验证（47）：",
        "需人工提供证据（AI 不能标 pass）\n  - 未验证（5）：PX-16、PX-17、PX-18、L-06、L-11", "结论：还不能说“达标”"])


def write(rules, version="043-review.1"):
    ledger.write_text(json.dumps({"schema": "kids-game-standard-ledger/1", "requirementsVersion": version,
                                  "route": "phaser-enhance", "ages": [4, 5], "rules": rules}, ensure_ascii=False),
                      encoding="utf-8")


write({"PX-01": {"status": "pass", "evidence": "看过", "files": ["src/game.js"]},
       "PX-02": {"status": "pass", "evidence": "算过", "level": 1, "files": ["src/game.js"]},
       "PX-03": {"status": "inferred", "evidence": "跑过", "level": 3},
       "PX-04": {"status": "pass", "evidence": "x", "level": 9, "files": ["index.html"]},
       "PX-16": {"status": "pass", "evidence": "看过", "level": 2, "files": ["src/game.js"]},
       "EN-07": {"status": "na"},
       "XX-99": {"status": "na", "note": "x"}})
expect("ledger: evidence-level and other format problems", call(tool.ledger_check, game=str(plain)), 1,
       ["PX-01 是 已验证，要写 level", "PX-02 的证据只是 1 级，还不能记 pass", "PX-03 的证据已到 3 级，应该记 pass",
        "PX-04 的 level 是 9", "PX-16 只能由人提供证据", "EN-07 是不适用，note 要写理由", "XX-99 不是标准里的规则 ID",
        "结论：先修正格式问题。"])

items = tool.standard()[1]
good = {}
for rid, rule in items.items():
    if rule["method"] in ("owner", "playtest", "data"):
        good[rid] = {"status": "studio"}
    elif rule["must"] and rule["method"] == "review":
        good[rid] = {"status": "inferred", "evidence": "读了 content.json", "level": 0}
    else:
        good[rid] = {"status": "na", "note": "自测用"}
good["PX-01"] = {"status": "pass", "note": "ok", "evidence": "随机试玩脚本 500 局", "level": 3, "files": ["src/game.js"]}
good["PX-04"] = {"status": "pass", "note": "ok", "evidence": "浏览器里量到 80 ms", "level": 2, "files": ["index.html"]}
good["PX-16"] = {"status": "pass", "evidence": "负责人看过", "files": ["src/game.js"], "by": "human"}
write(good)
expect("ledger: pass without seal does not count", call(tool.ledger_check, game=str(plain)), 1,
       ["必须项缺口（AI 可验证的 47 条里 2 条未完成）", "  - 已验证（2）：PX-01、PX-04",
        "PX-01  没有封存", "PX-04  没有封存", "PX-16  没有封存"], has_not=["格式问题\n  - "])
expect("ledger: seal rejects unknown id", call(tool.ledger_seal, game=str(plain), rules="PX-01,XX-01"), 1,
       ["没有写入任何改动", "XX-01 不是标准里的规则 ID"])
expect("ledger: seal", call(tool.ledger_seal, game=str(plain), rules="PX-04, PX-01 ,PX-04,PX-16"), 0,
       ["已封存 3 条：PX-04、PX-01、PX-16"])
expect("ledger: PASS with evidence levels", call(tool.ledger_check, game=str(plain)), 0,
       ["ledger: PASS", "证据级别：可复现的自动化 1 · 实机观察 1 · 人确认 1",
        "结论：AI 可验证的 47 条必须项已全部验证，证据有效。", "这不等于工作室审核通过。"],
       has_not=["证据已过期或没有封存（已验证的按未验证处理）\n  - "])
put(plain, "src/game.js", "changed")
expect("ledger: edited file makes its evidence stale", call(tool.ledger_check, game=str(plain)), 1,
       ["必须项缺口（AI 可验证的 47 条里 1 条未完成）", "  - 已验证（1）：PX-01",
        "PX-01  留证后已改动：src/game.js", "PX-16  留证后已改动：src/game.js"],
       has_not=["PX-04  留证后已改动"])
put(plain, "src/game.js", 'export function createGame() { const ask = "数一数，再选一个数字。"; return {}; }\n')
write(good, version="000-old")
expect("ledger: other requirements version", call(tool.ledger_check, game=str(plain)), 1,
       ["台账写的要求版本是 000-old，当前标准是 043-review.1"])
ledger.write_text('{"rules": []}', encoding="utf-8")
expect("ledger: wrong shape", call(tool.ledger_seal, game=str(plain), rules="PX-01"), 2, ["台账格式不对"])

shutil.rmtree(str(WORK), ignore_errors=True)
print("\n%d/%d checks passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
