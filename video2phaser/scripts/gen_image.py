#!/usr/bin/env python3
# coding: utf-8
"""生图：调 Seedream 5.5 生成游戏素材，校验、记账、落盘。

用法：
  python gen_image.py --project <游戏目录> --id <ID> --prompt <提示词> [--size 512x512] [--transparent]
                      [--grid 3x2] [--ref <ID或图片文件>]... [--hint <这次追加的要求>] [--complex]
  python gen_image.py --project <游戏目录> --jobs <jobs.json>        一次出多张

jobs.json 是一个数组，每项：{"id": "fox", "prompt": "…", "size": "512x512", "transparent": true,
                           "refs": ["style-anchor"], "grid": [3, 2], "hint": "…"}，后四项可省。

脚本替你做、你不用再操心的：
  - 请求体是纯 ASCII 的 JSON（提示词里的中文不会变成乱码）、关掉水印、显式写尺寸
  - 尺寸太小（总像素不到 1280×720）时自动放大去生成，回来再缩到你要的尺寸
  - 透明图：验证四角透明、主体不贴边；网格图：验证每格有内容、不压格线。不过就带着纠正要求重试
  - 每个素材最多 3 次尝试；接口生成的图默认最多 30 张（--complex 时 50）。次数和来源记进 assets.json
  - 几批同时跑也不丢别人的记录：清单按条目合并、原子写入（store.py）
  - 返回的网址 24 小时失效，所以当场下载

内容对不对（主体、有没有多余的字、和参照像不像）脚本判断不了：看图，不满意用 --hint 带着要求重跑。

key 从用户主目录的 ~/.video2phaser.env 读，一行一个：ARK_API_KEY=…  DASHSCOPE_API_KEY=…。
校验和缩放要用 ffmpeg、ffprobe。Python 这边只用标准库。
退出码：0 成功；1 试完仍不合格；2 参数、key 或工具的问题；3 被上限或次数拦下。
"""
import argparse
import base64
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))          # 同目录的 store：清单的读和写
sys.dont_write_bytecode = True                         # 不在 skill 目录里留 __pycache__
import store  # noqa: E402

ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
MODEL = os.environ.get("V2P_IMAGE_MODEL") or "doubao-seedream-5-5-261028"
MIN_PIXELS, MAX_PIXELS = 1280 * 720, 2880 * 2880       # 接口对显式尺寸的总像素限制
MAX_REFS = 10
MAX_ATTEMPTS = 3                                        # 每个素材最多几次尝试
DEFAULT_CAP, COMPLEX_CAP = 30, 50
TIMEOUT = 180
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ApiError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Guard(Exception):
    """被上限或次数拦下。"""


def starting_attempts(entry, prompt, force=False):
    """(已经试了几次, 之前几轮一共几次, 这次最多试到第几次, 是不是重新开始的一轮)。
    每个素材最多 3 次；--force 再给 3 次。上一轮 3 次都没出合格、这次提示词改了：也重新给 3 次。
    已经出成功、只是想换一版的，仍然占原来的次数。"""
    api = entry.get("source") == "api"
    used = int(entry.get("attempts", 0)) if api else 0
    before = int(entry.get("attemptsBefore", 0)) if api else 0
    if used >= MAX_ATTEMPTS and not entry.get("file") and entry.get("prompt") not in (None, prompt):
        return 0, used + before, MAX_ATTEMPTS, True
    return used, before, used + MAX_ATTEMPTS if force else MAX_ATTEMPTS, False


def bail(message, code=2):
    sys.stderr.write(message.rstrip("\n") + "\n")
    raise SystemExit(code)


KEYS_FILE = Path.home() / ".video2phaser.env"       # 两个 key 都放这里：用户主目录，一行一个 NAME=key


def read_env_file(path):
    """读 KEY=value 形式的文件：允许注释、空行、export、引号。读不了就当空的。"""
    values = {}
    try:
        lines = Path(path).expanduser().read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name[7:].strip() if name.strip().startswith("export ") else name.strip()
        value = value.strip()
        if value[:1] in "\"'":
            quote = value[0]
            value = value[1:value.find(quote, 1) if quote in value[1:] else len(value)]
        else:
            value = value.split(" #", 1)[0].strip()            # 不带引号时，后面的注释不算值
        values[name] = value
    return values


def read_key(name):
    """从 ~/.video2phaser.env 读一个 key；文件里没有就返回 None。"""
    return read_env_file(KEYS_FILE).get(name)


# ---------------------------------------------------------------- 请求
def parse_size(text):
    if isinstance(text, (list, tuple)):
        text = "x".join(str(int(v)) for v in text[:2])
    try:
        w, h = [int(x) for x in str(text).lower().replace("×", "x").split("x")]
    except ValueError:
        raise ValueError("尺寸写成 宽x高，例如 512x512")
    if w < 64 or h < 64 or w > 8192 or h > 8192:
        raise ValueError("宽和高各要在 64 到 8192 之间")
    ratio = w / h
    if not 1 / 16 <= ratio <= 16:
        raise ValueError("宽高比要在 1:16 到 16:1 之间")
    return w, h


def api_size(width, height):
    """实际发给接口的尺寸：总像素不够就等比放大到够（接口的下限是 1280×720），回来再缩小。"""
    total = width * height
    if MIN_PIXELS <= total <= MAX_PIXELS:
        return width, height, False
    scale = math.sqrt((MIN_PIXELS if total < MIN_PIXELS else MAX_PIXELS) / total)
    aw = max(2, 2 * math.ceil(width * scale / 2))
    ah = max(2, 2 * math.ceil(height * scale / 2))
    while aw * ah > MAX_PIXELS:
        aw -= 2
        ah -= 2
    return aw, ah, True


def encode_body(body):
    return json.dumps(body, ensure_ascii=True).encode("ascii")     # 请求体里不留非 ASCII 字符


def build_body(prompt, width, height, transparent, refs, model=None):
    body = {
        "model": model or MODEL,
        "prompt": prompt,
        "size": "%dx%d" % (width, height),
        "output_format": "png",
        "background": "transparent" if transparent else "opaque",
        "response_format": "url",
        "watermark": False,                 # 接口默认会加"AI 生成"水印
    }
    if refs:
        body["image"] = refs[:MAX_REFS]
    return body


def request(url, data, headers, timeout, what):
    """POST 一次，连接层的问题自动重试两次。只要拿到了服务器的应答（包括报错）就直接返回或抛出。"""
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                last = ApiError("%s：接口返回 %d，稍后重试" % (what, e.code), e.code)
                time.sleep(3 * (attempt + 1))
                continue
            try:
                message = json.loads(text).get("error", {}).get("message", "")
            except ValueError:
                message = text[:300]
            raise ApiError("%s：接口返回 %d。%s%s" % (what, e.code, message, hint_for(e.code, message)), e.code)
        except (urllib.error.URLError, OSError) as e:          # 连不上、超时都在这里
            if attempt < 2:
                last = ApiError("%s：连不上接口（%s），稍后重试" % (what, e))
                time.sleep(3 * (attempt + 1))
                continue
            raise ApiError("%s：连不上接口。%s" % (what, e))
    raise last


def hint_for(status, message):
    known = (
        ("ModelNotOpen", "这个模型没有开通：到火山方舟控制台开通 %s。" % MODEL),
        ("AuthenticationError", "key 不对：检查 ~/.video2phaser.env 里的 ARK_API_KEY。"),
        ("AccessDenied", "这个 key 没有权限：检查火山方舟里的授权。"),
        ("RateLimitExceeded", "请求太密：等一会儿再试。"),
        ("AccountOverdue", "账户欠费或额度用完了。"),
        ("Sensitive", "提示词没过内容安全检查：换个说法。"),
    )
    for code, text in known:
        if code in message:
            return " " + text
    return ""


def download(url, target):
    with urllib.request.urlopen(url, timeout=120) as resp:
        target.write_bytes(resp.read())
    return target.stat().st_size > 0


# ---------------------------------------------------------------- 看图（机器能看的部分）
def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)


def image_size(ffprobe, path):
    p = run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "json", str(path)])
    if p.returncode != 0:
        return None
    stream = json.loads(p.stdout.decode("utf-8", "replace"))["streams"][0]
    return int(stream["width"]), int(stream["height"])


def alpha_map(ffmpeg, path, width, height):
    """整张图的透明通道，每像素一个字节（0 全透明，255 不透明）。"""
    p = run([ffmpeg, "-v", "error", "-i", str(path), "-vf", "format=rgba,alphaextract",
             "-f", "rawvideo", "-pix_fmt", "gray", "-"])
    data = p.stdout
    return data if p.returncode == 0 and len(data) == width * height else None


def content_box(alpha, width, height, x0=0, y0=0, w=None, h=None, threshold=40):
    """一块区域里可见内容（alpha ≥ threshold）的包围盒 (left, top, right, bottom)，没有内容返回 None。
    坐标是这块区域自己的。阈值取 40 而不是 1：接口返回的透明图右下角常有一个 alpha≈10 的杂点，肉眼看不见，不算内容。"""
    w = width if w is None else w
    h = height if h is None else h
    table = bytes(0 if v <= threshold else 255 for v in range(256))
    left, right, top, bottom = w, -1, h, -1
    for row in range(h):
        line = alpha[(y0 + row) * width + x0:(y0 + row) * width + x0 + w].translate(table)
        first = line.find(255)
        if first < 0:
            continue
        last = line.rfind(255)
        top, bottom = min(top, row), max(bottom, row)
        left, right = min(left, first), max(right, last)
    return None if bottom < 0 else (left, top, right + 1, bottom + 1)


def corner_alpha(alpha, width, height, size=6):
    values = []
    for (cx, cy) in ((0, 0), (width - size, 0), (0, height - size), (width - size, height - size)):
        block = b"".join(alpha[(cy + r) * width + cx:(cy + r) * width + cx + size] for r in range(size))
        values.append(max(block))
    return values


def check_transparent(alpha, width, height):
    """透明立绘：四角要透明，主体要完整（不贴边）。返回 [(问题, 纠正要求)]。"""
    problems = []
    corners = corner_alpha(alpha, width, height)
    if max(corners) > 16:
        problems.append(("四角不透明（alpha %s），背景没有去掉" % corners,
                         "背景必须完全透明，只有主体本身，不要任何背景色、地面或色块"))
    box = content_box(alpha, width, height)
    if box is None:
        problems.append(("整张图都是透明的，没有内容", "画面中央要有清晰的主体"))
    elif box[0] <= 1 or box[1] <= 1 or box[2] >= width - 1 or box[3] >= height - 1:
        problems.append(("主体贴到了画面边缘（包围盒 %s），可能被裁掉" % (box,),
                         "主体完整地位于画面正中央，四周留出足够的空白，任何部分都不接触画面边缘"))
    return problems


def check_grid(alpha, width, height, cols, rows):
    """物件板：每格都要有内容，内容不能压到格线（否则切开会缺角或带上邻居）。"""
    problems = []
    cell_w, cell_h = width // cols, height // rows
    empties, touching = [], []
    for r in range(rows):
        for c in range(cols):
            box = content_box(alpha, width, height, c * cell_w, r * cell_h, cell_w, cell_h)
            if box is None:
                empties.append(r * cols + c + 1)
            elif box[0] <= 1 or box[1] <= 1 or box[2] >= cell_w - 1 or box[3] >= cell_h - 1:
                touching.append(r * cols + c + 1)
    if empties:
        problems.append(("第 %s 格是空的" % "、".join(map(str, empties)),
                         "严格按 %d 列 %d 行的均匀网格摆放，正好 %d 个物件，每格一个" % (cols, rows, cols * rows)))
    if touching:
        problems.append(("第 %s 格的内容压到了格线" % "、".join(map(str, touching)),
                         "每个物件完整地待在自己的格子里，大小一致，四周留白，彼此不接触、不出格"))
    return problems


# ---------------------------------------------------------------- 清单
def load_manifest(project):
    """清单的读写经 store：几批生成同时跑也不丢别人的记录，写到一半被掐断也不留半个文件。"""
    try:
        book = store.Manifest.load(project / "assets.json")
    except (OSError, ValueError) as e:
        bail("assets.json 读不了：%s" % e, 1)
    book.data.setdefault("images", {})
    return book


def api_image_count(manifest):
    return sum(1 for item in manifest["images"].values() if item.get("source") == "api")


def check_cap(manifest, ids, complex_mode, cap_override=None):
    cap = cap_override if cap_override is not None else (COMPLEX_CAP if complex_mode else DEFAULT_CAP)
    new = [i for i in ids if not (manifest["images"].get(i) or {}).get("source") == "api"]
    used = api_image_count(manifest)
    if used + len(new) > cap:
        raise Guard("接口生成的图已有 %d 张，这次还要新增 %d 张，超过上限 %d 张。\n"
                    "合并成物件板（一张图放多个物件，--grid 切开），或者把简单的改用代码画。" % (used, len(new), cap))


def resolve_ref(project, manifest, ref):
    entry = manifest["images"].get(ref)
    if entry and entry.get("file"):
        return project / entry["file"]
    path = Path(ref)
    if path.is_file():
        return path.resolve()
    raise ValueError("参照 \"%s\" 既不是 assets.json 里的图片 ID，也不是存在的文件" % ref)


ALPHA_FORMATS = ("rgba", "argb", "bgra", "abgr", "ya8", "ya16", "yuva", "gbrap")


def ref_data_uri(ffmpeg, ffprobe, path):
    """参照图缩到长边 1024 再转成 data URI，请求体不至于太大。带透明通道的保持 PNG，其余用 JPG。"""
    fmt = run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=pix_fmt",
               "-of", "csv=p=0", str(path)]).stdout.decode("utf-8", "replace").strip()
    ext = "png" if fmt.startswith(ALPHA_FORMATS) else "jpg"
    workdir = Path(tempfile.mkdtemp(prefix="v2p-ref-"))
    small = workdir / ("ref." + ext)
    args = [ffmpeg, "-v", "error", "-y", "-i", str(path), "-vf",
            "scale=1024:1024:force_original_aspect_ratio=decrease:force_divisible_by=2"]
    if ext == "jpg":
        args += ["-q:v", "3"]
    p = run(args + ["-frames:v", "1", str(small)])
    if p.returncode != 0 or not small.exists():
        shutil.rmtree(str(workdir), ignore_errors=True)
        raise RuntimeError("参照图处理不了（%s）：\n%s" % (path.name, p.stderr.decode("utf-8", "replace").strip()[-300:]))
    uri = "data:image/%s;base64,%s" % ("png" if ext == "png" else "jpeg", base64.b64encode(small.read_bytes()).decode("ascii"))
    shutil.rmtree(str(workdir), ignore_errors=True)
    return uri


# ---------------------------------------------------------------- 主流程
def need_tools():
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        bail("找不到 ffmpeg 或 ffprobe。校验和缩放图片要用它们。")
    return ffmpeg, ffprobe


def keep_rejected(project, image_id, attempt, raw):
    """被拒的图留一份在 build/rejected/，方便回看是哪里不对。"""
    folder = project / "build" / "rejected"
    folder.mkdir(parents=True, exist_ok=True)
    raw.replace(folder / ("%s-%d.png" % (image_id, attempt)))


def resize(ffmpeg, src, dst, width, height):
    p = run([ffmpeg, "-v", "error", "-y", "-i", str(src), "-vf", "scale=%d:%d:flags=lanczos" % (width, height),
             "-frames:v", "1", str(dst)])
    if p.returncode != 0 or not dst.exists():
        raise RuntimeError("缩放失败：\n%s" % p.stderr.decode("utf-8", "replace").strip()[-400:])


def to_jpg(ffmpeg, src, dst):
    p = run([ffmpeg, "-v", "error", "-y", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(dst)])
    if p.returncode != 0 or not dst.exists():
        raise RuntimeError("转 JPG 失败：\n%s" % p.stderr.decode("utf-8", "replace").strip()[-400:])


def generate(project, job, complex_mode, price, tools, dry_run=False, model=None, cap_override=None):
    ffmpeg, ffprobe = tools
    use_model = model or MODEL
    book = load_manifest(project)
    manifest = book.data
    image_id = job["id"]
    entry = manifest["images"].get(image_id) or {}

    width, height = parse_size(job.get("size", "1024x1024"))
    aw, ah, will_resize = api_size(width, height)
    transparent = bool(job.get("transparent"))
    grid = job.get("grid")
    if grid:
        grid = [int(grid[0]), int(grid[1])]
        if not transparent:
            raise ValueError("%s：物件板要加 transparent（--jobs 里写 \"transparent\": true）。校验靠透明通道。" % image_id)
    prompt = job["prompt"].strip()
    if job.get("hint"):
        prompt += "\n" + job["hint"].strip()
    attempts, before, limit, fresh = starting_attempts(entry, prompt, bool(job.get("force")))
    if fresh:
        print("%s：上一轮 %d 次都没出合格。这次提示词改了，重新给 %d 次。" % (image_id, before, MAX_ATTEMPTS))
    if attempts >= limit:
        raise Guard("%s 已经试过 %d 次，都用完了。换个说法（提示词写具体一点）再出，或者改用代码画。\n"
                    "确实要再来，加 --force，但报告里要写明。" % (image_id, attempts))
    fixed = ""                                                  # 机械校验不过时，下一轮追加的纠正要求

    refs = [ref_data_uri(ffmpeg, ffprobe, resolve_ref(project, manifest, ref)) for ref in job.get("refs") or []]
    for stale in (project / "build" / "rejected").glob(image_id + "-*.png"):
        stale.unlink()                                          # 重新出这张图，上一轮被拒的不用留了
    body = build_body(prompt, aw, ah, transparent, refs, use_model)
    if dry_run:
        shown = dict(body, image=["<%d 张参照图>" % len(refs)] if refs else [])
        print(json.dumps(shown, ensure_ascii=False, indent=2))
        return 0

    api_key = read_key("ARK_API_KEY")
    if not api_key:
        bail("在 %s 里没有找到 ARK_API_KEY（生图的 key）。\n"
             "两个 key 都放在这个文件里，一行一个：ARK_API_KEY=…  DASHSCOPE_API_KEY=…" % KEYS_FILE)
    headers = {"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}

    while attempts < limit:
        attempts += 1
        manifest.setdefault("images", {}).setdefault(image_id, {}).update(
            {"source": "api", "attempts": attempts, "attemptsBefore": before, "model": use_model, "prompt": prompt})
        book.save()                                              # 先记账再调用：中途断了次数也不会归零
        full_prompt = prompt + ("\n" + fixed if fixed else "")
        print("%s：第 %d/%d 次%s" % (image_id, attempts, limit, "（带纠正要求）" if fixed else ""))
        data = request(ENDPOINT, encode_body(build_body(full_prompt, aw, ah, transparent, refs, use_model)), headers, TIMEOUT, image_id)
        url = (data.get("data") or [{}])[0].get("url")
        if not url:
            raise ApiError("%s：接口没有返回图片地址。%s" % (image_id, json.dumps(data, ensure_ascii=False)[:300]))
        workdir = Path(tempfile.mkdtemp(prefix="v2p-img-"))
        raw = workdir / "raw.png"
        download(url, raw)
        size = image_size(ffprobe, raw)
        if not size or raw.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            raise ApiError("%s：下载到的不是 PNG 图片。" % image_id)

        problems = []
        if transparent:
            alpha = alpha_map(ffmpeg, raw, size[0], size[1])
            if alpha is None:
                problems.append(("读不到透明通道", "输出带透明通道的 PNG"))
            else:
                problems += check_grid(alpha, size[0], size[1], grid[0], grid[1]) if grid \
                    else check_transparent(alpha, size[0], size[1])
        if problems:
            for text, _ in problems:
                print("  不合格：%s" % text)
            keep_rejected(project, image_id, attempts, raw)
            shutil.rmtree(str(workdir), ignore_errors=True)
            if attempts >= limit:
                print("  被拒的图留在 build/rejected/，可以看看是哪里不对。")
                break
            fixed = "；".join(fix for _, fix in problems)
            continue

        final = project / "assets" / "images" / (image_id + (".png" if transparent else ".jpg"))
        final.parent.mkdir(parents=True, exist_ok=True)
        if will_resize:
            sized = workdir / "sized.png"
            resize(ffmpeg, raw, sized, width, height)
        else:
            sized = raw
        if transparent:
            sized.replace(final)
        else:
            to_jpg(ffmpeg, sized, final)
        shutil.rmtree(str(workdir), ignore_errors=True)

        old_file = entry.get("file")
        manifest["images"][image_id].update({
            "file": final.relative_to(project).as_posix(),
            "size": [width, height],
            "transparent": transparent,
            "prompt": full_prompt,
            "refs": list(job.get("refs") or []),
            "attempts": attempts,
            "attemptsBefore": before,
            "cost": round((attempts + before) * price, 3),
            "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
        if grid:
            manifest["images"][image_id].update({"grid": grid, "cell": [width // grid[0], height // grid[1]]})
        else:
            for stale in ("grid", "cell"):
                manifest["images"][image_id].pop(stale, None)
        book.save()
        if old_file and old_file != manifest["images"][image_id]["file"] and (project / old_file).is_file():
            (project / old_file).unlink()                        # 上一版换了格式，别留下孤儿文件
        print("完成 %s → %s  %d×%d %s%s  第 %d 次 · 一共试了 %d 次 · 约 %.2f 元 · 累计 %d/%d 张" % (
            image_id, final.relative_to(project).as_posix(), width, height, "透明" if transparent else "不透明",
            " · %d×%d 网格" % tuple(grid) if grid else "", attempts, attempts + before,
            (attempts + before) * price, api_image_count(manifest),
            cap_override if cap_override is not None else (COMPLEX_CAP if complex_mode else DEFAULT_CAP)))
        print("  请看图确认：主体对不对、有没有多出来的字、和参照像不像。不满意就带着 --hint 重跑。")
        return 0

    print("%s：试了 %d 次都不合格。" % (image_id, attempts))
    return 1


def load_jobs(args):
    if args.jobs:
        try:
            jobs = json.loads(Path(args.jobs).read_text(encoding="utf-8"))
        except ValueError as e:
            sys.exit("jobs 文件不是合法的 JSON：%s" % e)
        if not isinstance(jobs, list):
            sys.exit("jobs 文件要是一个数组。")
    else:
        jobs = [{"id": args.id, "prompt": args.prompt, "size": args.size, "transparent": args.transparent,
                 "grid": args.grid, "refs": args.ref, "hint": args.hint}]
    for job in jobs:
        for key in ("id", "prompt"):
            if not job.get(key):
                sys.exit("每个任务都要有 id 和 prompt。")
    return jobs


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="生图：Seedream 5.5，带校验、上限和记账")
    ap.add_argument("--project", required=True, help="游戏目录（里面有 assets.json）")
    ap.add_argument("--id", help="素材 ID，也是文件名")
    ap.add_argument("--prompt", help="提示词")
    ap.add_argument("--prompt-file", help="提示词写在文件里时用这个")
    ap.add_argument("--size", default="1024x1024", help="宽x高，默认 1024x1024")
    ap.add_argument("--transparent", action="store_true", help="透明背景的 PNG（立绘、物件）")
    ap.add_argument("--grid", nargs=2, type=int, metavar=("列", "行"), help="一张图里按网格摆多个物件")
    ap.add_argument("--ref", action="append", help="参照图：assets.json 里的图片 ID 或图片文件，可重复")
    ap.add_argument("--hint", help="这次追加的要求（上次哪里不满意）")
    ap.add_argument("--jobs", help="批量：一个 JSON 数组文件")
    ap.add_argument("--complex", action="store_true", help="这个游戏确实复杂：图片上限放宽到 50 张")
    ap.add_argument("--cap", type=int, default=None, help="自定义图片张数上限（覆盖默认 30/50）")
    ap.add_argument("--force", action="store_true", help="次数用完了也要再试；报告里要写明")
    ap.add_argument("--price", type=float, default=0.2, help="估算用的单价（元/张），默认 0.2")
    ap.add_argument("--model", default=None, help="覆盖默认模型 ID（也可用环境变量 V2P_IMAGE_MODEL）")
    ap.add_argument("--dry-run", action="store_true", help="不调接口，只打印将要发送的请求")
    args = ap.parse_args()

    if not args.jobs and not (args.id and (args.prompt or args.prompt_file)):
        ap.exit(2, "要么给 --id 和 --prompt，要么给 --jobs。\n")
    if args.prompt_file:
        args.prompt = Path(args.prompt_file).read_text(encoding="utf-8")
    jobs = load_jobs(args)

    project = Path(args.project).resolve()
    if not (project / "content.json").is_file():
        bail("%s 不像游戏目录：里面没有 content.json。先用 new_game.py 搭骨架。" % project)
    tools = need_tools()

    manifest = load_manifest(project).data
    try:
        check_cap(manifest, [job["id"] for job in jobs], args.complex, args.cap)
    except Guard as e:
        print(str(e))
        return 3

    failed = guarded = 0
    for job in jobs:
        job.setdefault("force", args.force)
        try:
            failed += generate(project, job, args.complex, args.price, tools, args.dry_run, args.model, args.cap)
        except Guard as e:
            print(str(e))
            failed += 1
            guarded += 1
        except (ApiError, ValueError, RuntimeError) as e:
            print(str(e))
            failed += 1
    if len(jobs) > 1:
        print("批量结束：%d 个成功，%d 个没成。" % (len(jobs) - failed, failed))
    return 3 if guarded else (1 if failed else 0)


if __name__ == "__main__":
    raise SystemExit(main())
