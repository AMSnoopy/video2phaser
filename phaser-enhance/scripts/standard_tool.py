#!/usr/bin/env python3
# coding: utf-8
"""3–8 岁儿童游戏标准工具：导入审查、证据台账、规则表校验。

  audit --game <dir>                 游戏目录能否导入 GEP 工具、评审包是否完整（平台文件齐不齐、
                                     有没有引用不存在的本地文件），以及 EN-01、LS-03、SP-01、
                                     LG-01、EN-12 的文件层线索。只读。
                                     exit 0 = 没有导入障碍，也没有缺口；1 = 有。
  ledger init  --game <dir> [...]    生成 standards-ledger.json（已存在则不覆盖）。
  ledger seal  --game <dir> --rules  给验证过的规则记下所依赖文件的 SHA-256。
  ledger check --game <dir>          台账格式、必须项缺口、证据是否过期。只读。
                                     pass 需要 2 级以上的证据：2 是实机观察，3 是可复现的自动化。
                                     exit 0 = AI 可验证的必须项全部完成，1 = 仍有缺口，
                                     2 = 台账缺失或格式错误。
  verify-rules                       校验 references/rules.md 与 canonical 一致（维护用）。

改过这个脚本之后运行 scripts/selftest.py。

只依赖 Python 3.8+ 标准库。audit 和 ledger check 不写游戏目录。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

REFS = Path(__file__).resolve().parent.parent / "references"
CANON = REFS / "canonical"
LEDGER = "standards-ledger.json"
SCHEMA = "kids-game-standard-ledger/1"

# GEP 工具的边界，与 Game-Enhancement-Prep/app/server.py 保持一致。
BLOCK = {".git", ".kit", "node_modules", "__pycache__", "Library", "Temp", "obj", "deliveries"}
IMPORT_REFUSED = {"__pycache__", "deliveries"}   # BLOCK 里导入时不会被跳过的两个
SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_. -]*")
MAX_FILE, MAX_TOTAL, MAX_FILES, MAX_JSON = 16 * 1048576, 48 * 1048576, 4096, 4 * 1048576
RESERVED = {"readiness-report.json", "DELIVERY-INVENTORY.json"}
ROUTES = ("unity-convert", "phaser-enhance", "new")

HUMAN = {"owner": "负责人", "playtest": "儿童试玩", "data": "数据"}
LABEL = {"auto": "可测", "review": "复核", **HUMAN}            # rules.md「验证」列的写法
STATUS = {"pass": "已验证", "inferred": "推断未验证", "fail": "不达标",
          "blocked": "受阻", "na": "不适用", "studio": "需人工"}
SEALED = ("pass", "inferred", "fail")   # 证据会随文件变化而过期的三种状态
LEVEL = {0: "推断", 1: "静态核对", 2: "实机观察", 3: "可复现的自动化"}   # 证据级别；pass 至少 2 级
VENDOR = re.compile(r"(^|/)(lib|vendor)/|\.min\.js$", re.I)
CJK = re.compile(r"[\u4e00-\u9fff]+(?:[，。！？、：；…—][\u4e00-\u9fff]+)*")
URL = re.compile(r"https?://[^\s\"'<>)]+")
COMMENT = re.compile(r"\s*(//|/\*|\*)")
CODE = (".html", ".htm", ".css", ".js", ".mjs")
PLACE = re.compile(r"\$\{[^}]*\}|\{[^}]*\}|\d+")      # 数台词字数时，占位符和数字各算 1 个字
CUT = re.compile(r"[。！？；?!;\"'`]")                # 一句到一个句末标点，或一个字符串结束
TAG = re.compile(r"<[^>]*>")
REF = re.compile(r"""\b(?:from\s+|import\s*\(?\s*)["']([^"']+)["']|<script[^>]*\ssrc\s*=\s*["']([^"']+)["']|<link[^>]*\shref\s*=\s*["']([^"']+)["']""")
HOST_LAYER = "shared/finite-games-v1/"   # 宿主连接层：包内示例说明它由工作室的导出器插入


def section(title, items):
    """Print a titled list. An item may wrap onto indented lines with newlines."""
    print()
    print(title)
    if not items:
        print("  无")
    for item in items:
        head, *rest = item.split("\n")
        print("  - " + head)
        for line in rest:
            print("    " + line)


def show(names, limit=5):
    names = list(names)
    return "、".join(names[:limit]) + (" 等 %d 个" % len(names) if len(names) > limit else "")


def cjk(text):
    return sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")


def spoken_lines(text):
    """Lines a child would hear inside one source line: text between markup tags, cut at sentence ends."""
    for chunk in TAG.split(text):
        for piece in CUT.split(chunk):
            if piece.strip():
                yield piece


def spoken_length(piece):
    return cjk(piece) + len(PLACE.findall(piece))


def digest(path):
    value = hashlib.sha256()
    with open(str(path), "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            value.update(chunk)
    return value.hexdigest()


def read_json(path):
    """Return (value, problem). (None, None) means the file does not exist."""
    if not path.is_file():
        return None, None
    if path.stat().st_size > MAX_JSON:
        return None, "超过 4 MiB"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, ValueError):
        return None, "不是合法 JSON"


def standard():
    quality, problem = read_json(CANON / "QUALITY-REFERENCE.json")
    if not isinstance(quality, dict) or not isinstance(quality.get("items"), list):
        raise SystemExit("references/canonical/QUALITY-REFERENCE.json " + (problem or "内容不对"))
    return quality.get("requirementsVersion", ""), {rule["id"]: rule for rule in quality["items"]}


def bail(message):
    print(message, file=sys.stderr)
    raise SystemExit(2)


def game_dir(args):
    root = Path(args.game).resolve()
    if not root.is_dir():
        bail("游戏目录不存在: " + str(args.game))
    return root


def name_problem(rel):
    """None when GEP accepts this relative path, otherwise why it refuses."""
    if len(rel) > 512:
        return "路径超过 512 字符"
    for part in rel.split("/"):
        if part.startswith("."):
            return "以点开头"
        if not SEGMENT.fullmatch(part):
            if any(ord(ch) > 127 for ch in part):
                return "含中文或非 ASCII 字符"
            return "只能用字母、数字、下划线、点、空格、连字符，并以字母、数字或下划线开头"
    return None


def age_text(ages):
    values, runs, start = sorted(set(ages)), [], None
    for age in values:
        if start is None:
            start = prev = age
        elif age == prev + 1:
            prev = age
        else:
            runs.append((start, prev))
            start = prev = age
    if start is not None:
        runs.append((start, prev))
    return "、".join("%d" % a if a == b else "%d–%d" % (a, b) for a, b in runs) or "?"


def ages_in(value):
    """Ages one declaration covers: [4, 5], {"min": 4, "max": 5} or {"selected": [4, 5]}."""
    if isinstance(value, dict):
        value = value.get("selected") if isinstance(value.get("selected"), list) else [value.get("min"), value.get("max")]
    if isinstance(value, list) and value and all(isinstance(age, int) and 3 <= age <= 8 for age in value):
        return set(range(min(value), max(value) + 1))
    return set()


def collect(root):
    """Return (files GEP keeps, files whose import GEP refuses, count GEP skips, symlinks)."""
    kept, refused, links = [], [], []
    skipped = 0
    for base, dirs, names in os.walk(str(root), followlinks=False):
        here = Path(base)
        links += [(here / name).relative_to(root).as_posix() for name in dirs if (here / name).is_symlink()]
        dirs[:] = sorted(name for name in dirs if not (here / name).is_symlink())
        for name in sorted(names):
            full = here / name
            rel = full.relative_to(root).as_posix()
            parts = rel.split("/")
            if full.is_symlink():
                links.append(rel)
            elif any(part.startswith(".") for part in parts):
                skipped += 1
            elif any(part in IMPORT_REFUSED for part in parts):
                refused.append(rel)
            elif any(part in BLOCK for part in parts):
                skipped += 1
            else:
                kept.append(rel)
    return sorted(kept), sorted(refused), skipped, sorted(links)


# ---------------------------------------------------------------- audit
def audit(args):
    root = game_dir(args)
    version, _ = standard()
    # 导入障碍：不解决就导不进 GEP，或导入后显示为错误。
    # 缺口：能导入，但评审包不完整：运行检查会报缺，或引用的本地文件不存在、游戏无法启动。
    walls, gaps, notes, clues = [], [], [], []
    files, refused, skipped, links = collect(root)
    sizes = {rel: (root / rel).stat().st_size for rel in files}

    # ---- 导入障碍：与 GEP 的导入和清点逻辑一致 ----
    identifier = re.sub(r"[^a-z0-9-]", "-", root.name.lower()).strip("-")
    if not re.match(r"[a-z]", identifier):
        walls.append("顶层文件夹名“%s”不能用：改一个以字母开头的英文名" % root.name)
    elif identifier != root.name:
        notes.append("导入后工作副本在 workspace/games/%s/" % identifier)
    named = {}
    for rel in files:
        problem = name_problem(rel)
        if problem:
            named.setdefault(problem, []).append(rel)
    for problem, group in sorted(named.items()):
        walls.append("文件名%s，工具会拒绝：%s" % (problem, show(group)))
    big = [rel for rel in files if sizes[rel] > MAX_FILE]
    if big:
        walls.append("单文件超过 16 MiB：%s" % show(big))
    if sum(sizes.values()) > MAX_TOTAL:
        walls.append("合计 %.1f MiB，超过 48 MiB" % (sum(sizes.values()) / 1048576))
    if len(files) > MAX_FILES:
        walls.append("%d 个文件，超过 4096" % len(files))
    folded = {}
    for rel in files:
        folded.setdefault(rel.casefold(), []).append(rel)
    twins = [" / ".join(group) for group in folded.values() if len(group) > 1]
    if twins:
        walls.append("只有大小写不同的路径，工具会拒绝：%s" % show(twins))
    if refused:
        walls.append("含工具拒绝的目录，导入前删掉：%s" % show(refused))
    if links:
        walls.append("符号链接，工具会拒绝：%s" % show(links))
    thick = [rel for rel in files if rel.endswith(".json") and sizes[rel] > MAX_JSON]
    if thick:
        walls.append("JSON 超过 4 MiB，工具读不了：%s" % show(thick))
    kept = [rel for rel in RESERVED if rel in files]
    if kept:
        walls.append("保留文件名，保存评审包会被拒绝：%s" % show(kept))
    if skipped:
        notes.append("%d 个隐藏项或生成目录（如 .git、node_modules）不进入工作副本，也不在备份里" % skipped)

    # ---- 平台文件：识别不出游戏的算导入障碍，其余与 GEP“运行检查”的文件观察一致 ----
    game, problem = read_json(root / "game.json")
    content, content_problem = read_json(root / "content.json")
    for name, issue in (("game.json", problem), ("content.json", content_problem)):
        if issue:
            walls.append("%s %s，工具会把游戏显示成错误状态" % (name, issue))
    strings = content.get("strings") if isinstance(content, dict) else None
    levels = content.get("levels") if isinstance(content, dict) else None
    if (root / "Assets").is_dir() and (root / "ProjectSettings").is_dir():
        route = "项目源文件（不是做好的游戏）"
        notes.append("这个目录是没做好的项目源文件（有 Assets/ 和 ProjectSettings/），不是能导入的 Phaser 游戏")
    elif problem is not None:
        route = "无法识别"  # the problem itself is already reported above
    elif not isinstance(game, dict):
        route = "无法识别"
        walls.append("缺 game.json：导入后工具无法识别为 Phaser 游戏")
    elif not game:
        route = "无法识别"
        walls.append("game.json 是空的，工具按没有处理")
    elif not (game.get("engine") == "Phaser" or game.get("schema") == "creator-game-profile/1"):
        route = "无法识别"
        walls.append("game.json 的 engine 不是 Phaser、schema 也不是 creator-game-profile/1，工具无法识别路线")
    else:
        route = "Phaser"
        viewport = game.get("viewport") if isinstance(game.get("viewport"), dict) else {}
        if not (isinstance(viewport.get("minWidth"), int) and isinstance(viewport.get("minHeight"), int)):
            notes.append("game.json 没声明 viewport，工具按 1024×672 处理")
        elif viewport.get("landscape") is not True:
            notes.append("viewport.landscape 不是 true；平台上的游戏都是横屏")
    if content_problem is None and content is not None and not isinstance(content, dict):
        walls.append("content.json 必须是一个 JSON 对象")
    if content_problem is None and content is None:
        notes.append("缺 content.json：工具里没有关卡下拉框")
    elif isinstance(content, dict) and not isinstance(levels, list):
        notes.append("content.json 没有 levels 数组：工具里没有关卡下拉框")
    elif isinstance(levels, list):
        with_ages = sum(1 for level in levels if isinstance(level, dict) and level.get("ages"))
        notes.append("关卡 %d 个，其中声明了年龄的 %d 个" % (len(levels), with_ages))
        odd = [str(level.get("id")) for level in levels
               if isinstance(level, dict) and not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", str(level.get("id") or ""))]
        if odd:
            notes.append("关卡 id 不合规，工具会忽略：%s" % show(odd))
    for name in ("materials.json", "material.json"):
        declared, issue = read_json(root / name)
        if issue:
            gaps.append("%s %s，运行检查会报错" % (name, issue))
            break
        if declared:
            break
    else:
        gaps.append("缺 materials.json：整款游戏的素材声明")
    if not any("license" in rel.lower() or "licence" in rel.lower() or rel.endswith("OFL.txt") for rel in files):
        gaps.append("没有许可文件：路径里要含 license、licence，或以 OFL.txt 结尾")

    # ---- 规则线索：只给方向，结论靠人 ----
    hits, urls, missing, speech, totals = {}, [], [], [], {}
    for rel in files:
        if not rel.endswith(CODE) or VENDOR.search(rel) or sizes[rel] > MAX_JSON:
            continue
        try:
            lines = (root / rel).read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            if COMMENT.match(line):
                continue
            for groups in REF.findall(line):
                # HTML src/href: any relative path. JS import: only ./x, ../x, /x (a bare name is a package).
                spec = groups[1] or groups[2] or groups[0] or ""
                relative = bool(groups[1] or groups[2]) or spec.startswith((".", "/"))
                spec = spec.split("?")[0].split("#")[0]
                if relative and not re.match(r"[a-zA-Z][\w+.-]*:|^//", spec):
                    base = root if spec.startswith("/") else (root / rel).parent
                    if not (base / spec.lstrip("/")).is_file():
                        missing.append("%s:%d %s" % (rel, number, spec))
            for url in URL.findall(line):
                host = url.split("/")[2].lower()
                if "w3.org" not in host and not host.startswith(("127.0.0.1", "localhost")):
                    urls.append("%s:%d %s" % (rel, number, url[:80]))
            if rel.endswith((".js", ".mjs")) and cjk(line):
                totals[rel] = totals.get(rel, 0) + cjk(line)
                runs = [run for run in CJK.findall(line) if cjk(run) >= 4]
                if runs:
                    hits.setdefault((rel, number), []).extend(runs)
                speech.extend((rel, number, piece.strip()) for piece in spoken_lines(line) if cjk(piece))
    if hits:
        # One entry per line: a long template literal can hold many sentences on its own.
        lines = ["%s:%d %s" % (rel, number, runs[0][:40] + (" 等 %d 处" % len(runs) if len(runs) > 1 else ""))
                 for (rel, number), runs in sorted(hits.items())]
        clues.append("EN-01 代码里可能有内容文本，%d 处，共 %d 个汉字：%s\n确认它们是不是题目、提示或台词" % (
            sum(len(runs) for runs in hits.values()), sum(totals.values()), show(lines, 12)))
    elif totals:
        clues.append("EN-01 代码里只有零散的汉字，共 %d 个：%s\n确认是单位、标签之类，还是漏掉的内容" % (
            sum(totals.values()), show(sorted(totals))))
    if urls:
        clues.append("SP-01、SP-02、AP-03 运行代码里有外部地址，%d 处：%s\n确认儿童区域不会出现链接、不会发送数据、断网后仍能运行"
                     % (len(urls), show(urls, 5)))
    host = [item for item in missing if HOST_LAYER in item]
    lost = [item for item in missing if HOST_LAYER not in item]
    if host:
        notes.append("引用了宿主连接层，它没有随包提供；示例说明它由工作室的导出器插入：%s" % show(host))
    if lost:
        gaps.append("引用的本地文件不存在，游戏无法启动：%s" % show(lost))
    if isinstance(strings, dict) and len(strings) > 1:
        keys = {lang: set(value) for lang, value in strings.items() if isinstance(value, dict)}
        if len(keys) > 1:
            first = next(iter(keys))
            for lang in list(keys)[1:]:
                if keys[lang] != keys[first]:
                    clues.append("LG-01、LG-02 %s 与 %s 的台词键不一致：%s 缺 %s；多出 %s" % (
                        lang, first, lang, show(sorted(keys[first] - keys[lang])) or "无",
                        show(sorted(keys[lang] - keys[first])) or "无"))
    localization = game.get("localization") if isinstance(game, dict) else None
    declared = localization.get("content") if isinstance(localization, dict) else None
    if isinstance(declared, list) and isinstance(strings, dict):
        for lang in declared:
            if lang not in strings:
                clues.append("LG-01 game.json 声明了 %s，content.json 的 strings 里却没有" % lang)

    # LS-03：每句的字数上限。年龄取法和 GEP 一样：各关 ages → game.json 的 ages → content.json 的 intendedAges。
    ages = set()
    for level in levels if isinstance(levels, list) else []:
        ages |= ages_in(level.get("ages") if isinstance(level, dict) else None)
    ages = ages or ages_in(game.get("ages") if isinstance(game, dict) else None) \
        or ages_in(content.get("intendedAges") if isinstance(content, dict) else None)
    limit = 8 if any(a in (3, 4) for a in ages) else 18   # 跨档时取最严的一档：3–4 岁档每句 8 字，其余 18 字
    long_lines = ["%s:%d %s（%d 字）" % (rel, number, piece[:32], spoken_length(piece))
                  for rel, number, piece in speech if spoken_length(piece) > limit]
    for lang, table in strings.items() if isinstance(strings, dict) else []:
        is_en = str(lang).lower().startswith("en")
        for key, value in table.items() if isinstance(table, dict) else []:
            if isinstance(value, str):
                for piece in spoken_lines(value):
                    if cjk(piece) and spoken_length(piece) > limit:
                        long_lines.append("content.json strings.%s.%s（%d 字）" % (lang, key, spoken_length(piece)))
                    elif is_en:
                        words = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", piece)
                        if len(words) > 12:
                            long_lines.append("content.json strings.%s.%s（%d 词，上限 12）" % (lang, key, len(words)))
    if long_lines:
        clues.append("LS-03 按 %s每句不超过 %d 字，有 %d 句超了：%s" % (
            "3–4 岁档" if limit == 8 else "默认档", limit, len(long_lines), show(long_lines, 8)))

    # EN-12：依赖文件的哈希要与 dependency-pins.json 记录的一致（文件格式照包内示例）。
    pins, _ = read_json(root / "dependency-pins.json")
    pinned = [(entry.get("path"), entry.get("sha256")) for group in pins.values() if isinstance(group, dict)
              for entry in group.get("files", []) if isinstance(entry, dict)] if isinstance(pins, dict) else []
    drifted = [path for path, want in pinned if isinstance(path, str)
               and (not (root / path).is_file() or digest(root / path) != want)]
    if drifted:
        clues.append("EN-12 这些依赖文件与 dependency-pins.json 记录的哈希不一致：%s\n确认是有意更新还是拷贝出了错" % show(drifted))

    failed = bool(walls or gaps)
    print("audit: %s | 导入障碍 %d · 缺口 %d · 提醒 %d · 线索 %d | %s" % (
        "FAIL" if failed else "PASS", len(walls), len(gaps), len(notes), len(clues), root.name))
    print("要求版本 %s · 声明年龄 %s · 路线 %s" % (version, age_text(ages) if ages else "未声明", route))
    section("导入障碍（不解决就导不进 GEP，或导入后显示为错误）", walls)
    section("缺口（能导入，但评审包不完整：运行检查会报缺，或游戏无法启动）", gaps)
    section("提醒", notes)
    section("线索（方向，不是结论）", clues)
    print()
    print("结论：%s。以上只是文件层面的观察，不代表通过任何规则。" % (
        "先解决导入障碍，再补齐缺口" if walls else "补齐缺口后，这个目录才算完整" if gaps else "可以导入 GEP"))
    return 1 if failed else 0


# ---------------------------------------------------------------- ledger
def load_ledger(root):
    path = root / LEDGER
    if not path.is_file():
        bail("没有台账，先运行 ledger init: " + str(path))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bail("台账不是合法 JSON: " + str(path))
    if not isinstance(data, dict) or not isinstance(data.get("rules"), dict):
        bail("台账格式不对，需要顶层对象和 rules 对象: " + str(path))
    return path, data


def text(value):
    return value.strip() if isinstance(value, str) else ""


def save(path, data):
    # newline="\n" keeps the ledger in LF like the rest of the game files, whatever the platform writes by default.
    with open(str(path), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def ledger_init(args):
    root = game_dir(args)
    path = root / LEDGER
    if path.exists():
        raise SystemExit("台账已存在，不覆盖: " + str(path))
    ages = sorted(set(args.ages))
    if ages[0] < 3 or ages[-1] > 8:
        raise SystemExit("--ages 要给 3 到 8 之间的整数，例如 --ages 4 5")
    version, _ = standard()
    data = {"schema": SCHEMA, "requirementsVersion": version, "route": args.route, "ages": ages, "rules": {}}
    save(path, data)
    print("已生成 %s\n年龄 %s · 路线 %s\n接下来给每条规则写 status，以及它要求的 note、evidence、files。" % (
        path, age_text(ages), args.route))


def ledger_seal(args):
    root = game_dir(args)
    path, data = load_ledger(root)
    _, rules = standard()
    problems, done = [], []
    for rid in dict.fromkeys(part.strip() for part in args.rules.split(",") if part.strip()):
        entry = data["rules"].get(rid)
        if rid not in rules:
            problems.append("%s 不是标准里的规则 ID" % rid)
        elif not isinstance(entry, dict):
            problems.append("%s 还不在台账里：先写 status、note、evidence、files" % rid)
        elif entry.get("status") not in SEALED:
            problems.append("%s 的 status 是 %s，只有 %s 需要封存" % (rid, entry.get("status"), "、".join(SEALED)))
        else:
            names = entry.get("files")
            if not isinstance(names, list) or not names or not all(isinstance(name, str) for name in names):
                problems.append("%s 的 files 不是非空列表，证据没法绑定到文件" % rid)
                continue
            hashes = {}
            for name in names:
                issue = name_problem(name)
                if issue:
                    problems.append("%s 的 files 里 %s 工具不接受（%s）" % (rid, name, issue))
                elif not (root / name).is_file():
                    problems.append("%s 的 files 里没有这个文件：%s" % (rid, name))
                else:
                    hashes[name] = digest(root / name)
            if len(hashes) == len(set(names)):
                entry["hashes"] = hashes
                entry["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                entry.setdefault("by", "ai")
                done.append(rid)
    if problems:
        raise SystemExit("没有写入任何改动：\n  - " + "\n  - ".join(problems))
    if not done:
        raise SystemExit("没有封存任何规则：--rules 是空的")
    save(path, data)
    print("已封存 %d 条：%s" % (len(done), "、".join(done)))


def grouped(ids, state):
    """Items like '未验证（45）：PX-01、PX-02、…', ten ids per line."""
    buckets = {}
    for rid in ids:
        buckets.setdefault(state.get(rid), []).append(rid)
    items = []
    for status in [None] + list(STATUS):
        names = buckets.get(status)
        if not names:
            continue
        chunks = ["、".join(names[i:i + 10]) for i in range(0, len(names), 10)]
        items.append("%s（%d）：%s" % ("未验证" if status is None else STATUS[status], len(names), chunks[0])
                     + ("\n" + "\n".join(chunks[1:]) if chunks[1:] else ""))
    return items


def ledger_check(args):
    root = game_dir(args)
    _, data = load_ledger(root)
    version, rules = standard()
    entries = data["rules"]
    problems = []

    # ---- 格式 ----
    if data.get("schema") != SCHEMA:
        problems.append("schema 不是 %s" % SCHEMA)
    if data.get("requirementsVersion") != version:
        problems.append("台账写的要求版本是 %s，当前标准是 %s" % (data.get("requirementsVersion"), version))
    if not isinstance(data.get("ages"), list) or not data["ages"] or any(
            not isinstance(age, int) or not 3 <= age <= 8 for age in data["ages"]):
        problems.append("ages 必须是 3 到 8 的整数列表")
    if data.get("route") not in ROUTES:
        problems.append("route 必须是 %s 之一" % "、".join(ROUTES))
    for rid in sorted(entries):
        entry = entries[rid]
        if not isinstance(entry, dict):
            problems.append("%s 的记录不是对象" % rid)
            continue
        status = entry.get("status")
        if rid not in rules:
            problems.append("%s 不是标准里的规则 ID" % rid)
        if status not in STATUS:
            problems.append("%s 的 status 是 %r，只能是 %s" % (rid, status, "、".join(STATUS)))
        if status in ("fail", "blocked") and not text(entry.get("note")):
            problems.append("%s 是 %s，note 要写清情况" % (rid, STATUS[status]))
        if status == "na" and not text(entry.get("note")):
            problems.append("%s 是不适用，note 要写理由" % rid)
        if status in ("pass", "inferred") and not text(entry.get("evidence")):
            problems.append("%s 是 %s，evidence 要写怎么验证的" % (rid, STATUS[status]))
        rule = rules.get(rid)
        if rule and status in STATUS:
            if rule["method"] in HUMAN:
                if status == "pass" and entry.get("by") != "human":
                    problems.append("%s 只能由人提供证据，AI 不能标 pass，改回 studio" % rid)
            elif status == "studio":
                problems.append("%s 不是人工类规则：缺资料用 blocked，不适用用 na" % rid)
        if not isinstance(entry.get("files", []), list):
            problems.append("%s 的 files 必须是路径列表" % rid)
        # 证据级别：脚本只守住底线（pass 不能只靠读代码），往上能到几级由验证的人决定。
        level = entry.get("level")
        if level is not None and (type(level) is not int or not 0 <= level <= 3):
            problems.append("%s 的 level 是 %r，只能是 0 到 3" % (rid, level))
        if status == "pass" and entry.get("by") != "human":
            if level is None:
                problems.append("%s 是 已验证，要写 level：2 是实机观察，3 是可复现的自动化" % rid)
            elif isinstance(level, int) and level < 2:
                problems.append("%s 的证据只是 %d 级，还不能记 pass，改回 inferred" % (rid, level))
        if status == "inferred" and isinstance(level, int) and level >= 2:
            problems.append("%s 的证据已到 %d 级，应该记 pass" % (rid, level))

    # ---- 每条规则的状态，以及证据是否过期 ----
    counts = dict.fromkeys(STATUS, 0)
    state, outdated = {}, []
    for rid in rules:
        entry = entries.get(rid)
        status = entry.get("status") if isinstance(entry, dict) else None
        if status not in STATUS:
            state[rid] = None
            continue
        counts[status] += 1
        state[rid] = status
        if status not in SEALED:
            continue
        hashes = entry.get("hashes")
        if not isinstance(hashes, dict) or not hashes:
            if status == "pass":
                outdated.append("%s  没有封存，证据没有绑定到文件（运行 ledger seal）" % rid)
            continue
        changed = [name for name, want in hashes.items()
                   if name_problem(name) or not (root / name).is_file() or digest(root / name) != want]
        if changed:
            outdated.append("%s  留证后已改动：%s" % (rid, "、".join(changed)))

    # ---- 必须项缺口：只看 AI 能验证的那部分 ----
    mine = [rid for rid, rule in rules.items() if rule["must"] and rule["method"] == "auto"]
    weak = {line.split("  ", 1)[0] for line in outdated}
    unresolved = [rid for rid in mine if state[rid] != "na" and not (state[rid] == "pass" and rid not in weak)]
    review = [rid for rid, rule in rules.items() if rule["must"] and rule["method"] == "review"]
    human = [rid for rid, rule in rules.items() if rule["method"] in HUMAN]
    missing = sum(1 for status in state.values() if status is None)

    passed = not problems and not unresolved
    print("ledger: %s | %s" % ("PASS" if passed else "FAIL", root.name))
    print("要求版本 %s · 年龄 %s · 路线 %s" % (
        data.get("requirementsVersion"), age_text(data.get("ages") or []), data.get("route")))
    print("%d 条：%s · 未验证 %d" % (len(rules), " · ".join("%s %d" % (STATUS[key], counts[key]) for key in STATUS), missing))
    passed_by_ai = [entries[rid].get("level") for rid in rules
                    if state[rid] == "pass" and isinstance(entries.get(rid), dict) and entries[rid].get("by") != "human"]
    confirmed = sum(1 for rid in rules if state[rid] == "pass" and isinstance(entries.get(rid), dict)
                    and entries[rid].get("by") == "human")
    print("证据级别：%s" % " · ".join(["%s %d" % (LEVEL[key], passed_by_ai.count(key)) for key in (3, 2) if key in passed_by_ai]
                                    + (["人确认 %d" % confirmed] if confirmed else [])))
    section("必须项缺口（AI 可验证的 %d 条里 %d 条未完成）" % (len(mine), len(unresolved)), grouped(unresolved, state))
    section("证据已过期或没有封存（已验证的按未验证处理）", outdated)
    section("复核类必须项（AI 的观察不等于通过，要人确认）", grouped(review, state))
    section("需人工提供证据（AI 不能标 pass）", grouped(human, state))
    section("格式问题", problems)
    print()
    if problems:
        print("结论：先修正格式问题。")
    elif unresolved:
        print("结论：还不能说“达标”。完成上面的必须项缺口之后，才是“AI 可验证的必须项已全部验证”。")
    else:
        print("结论：AI 可验证的 %d 条必须项已全部验证，证据有效。" % len(mine))
        print("复核类规则仍要人确认，人工类 %d 条要负责人或儿童试玩的证据。这不等于工作室审核通过。" % len(human))
    return 0 if passed else 1


# ---------------------------------------------------------------- verify-rules
def verify_rules(_args):
    version, rules = standard()
    budgets, problem = read_json(CANON / "BUDGET-REFERENCE.json")
    if not isinstance(budgets, dict) or not isinstance(budgets.get("budgets"), dict):
        raise SystemExit("references/canonical/BUDGET-REFERENCE.json " + (problem or "内容不对"))
    numbered = {rid for entry in budgets["budgets"].values() for rid in entry["usedBy"]}
    rows, stage, problems = {}, None, []
    for line in (REFS / "rules.md").read_text(encoding="utf-8").splitlines():
        heading = re.match(r"## (\w+)", line)
        if heading:
            stage = heading.group(1)
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 5 and re.fullmatch(r"[A-Z]+-\d+", cells[0]):
            if cells[0] in rows:
                problems.append("%s 出现了两次" % cells[0])
            rows[cells[0]] = (stage, cells[1], cells[2], cells[3], cells[4])
    for rid, rule in rules.items():
        row = rows.get(rid)
        if row is None:
            problems.append("%s 缺失" % rid)
            continue
        want = (rule["stage"], "硬性" if rule["firm"] else "必须" if rule["must"] else "推荐",
                LABEL[rule["method"]], rid in numbered)
        got = (row[0], row[2], row[3], row[4] != "—")
        if got != want:
            problems.append("%s 与 canonical 不一致（rules.md / canonical）：阶段 %s/%s，强制 %s/%s，验证 %s/%s，有数值 %s/%s" % (
                rid, got[0], want[0], got[1], want[1], got[2], want[2], got[3], want[3]))
        if not row[1]:
            problems.append("%s 没有中文规则文本" % rid)
    problems += ["%s 不在标准里" % rid for rid in sorted(set(rows) - set(rules))]
    print("verify-rules: %s | 规则 %d 条，带数值的 %d 条 | 要求版本 %s" % (
        "PASS" if not problems else "FAIL", len(rules), len(numbered & set(rules)), version))
    for item in problems:
        print("  - " + item)
    return 1 if problems else 0


def main():
    # Piped output on Windows defaults to the ANSI code page; force UTF-8 so Chinese survives.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    run_audit = commands.add_parser("audit", help="游戏目录能否导入 GEP，平台文件是否齐全")
    run_audit.add_argument("--game", required=True, help="游戏目录")
    run_audit.set_defaults(run=audit)

    ledger = commands.add_parser("ledger", help="证据台账")
    verbs = ledger.add_subparsers(dest="verb", required=True)
    init = verbs.add_parser("init", help="生成空台账")
    init.add_argument("--game", required=True, help="游戏目录")
    init.add_argument("--ages", type=int, nargs="+", required=True, help="面向的年龄，例如 --ages 4 5")
    init.add_argument("--route", choices=ROUTES, required=True, help="路线")
    init.set_defaults(run=ledger_init)
    seal = verbs.add_parser("seal", help="给验证过的规则记录文件哈希")
    seal.add_argument("--game", required=True, help="游戏目录")
    seal.add_argument("--rules", required=True, help="规则 ID，逗号分隔，例如 PX-07,LS-01")
    seal.set_defaults(run=ledger_seal)
    check = verbs.add_parser("check", help="检查格式、缺口和证据是否过期")
    check.add_argument("--game", required=True, help="游戏目录")
    check.set_defaults(run=ledger_check)

    verify = commands.add_parser("verify-rules", help="校验 rules.md 与 canonical 一致")
    verify.set_defaults(run=verify_rules)
    args = parser.parse_args()
    sys.exit(args.run(args))


if __name__ == "__main__":
    main()
