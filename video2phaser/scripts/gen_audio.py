#!/usr/bin/env python3
# coding: utf-8
"""生音：调 qwen-audio 生成台词、音效、音乐，校验、转码、记账。

用法（--project 写在子命令前面）：
  # 台词：文本只认 content.json，屏幕上显示的和念出来的必须是同一句
  python gen_audio.py --project <游戏目录> speech --lang zh-Hans --missing
      给 content.json 里还没配音的句子配音。第一次配音要先给一句音色描述：
  python gen_audio.py --project <游戏目录> speech --lang zh-Hans --id <台词键>
                      --style "温柔亲切的年轻女性，语速偏慢"
      单句重出：--id <台词键> [--hint <哪里不满意>]；换音色锚点：--reset-anchor；不用参照：--no-anchor
      哪句由谁来说，写在 content.json 的 speakers 里（{"intro": "fox"}），不写就是 narrator

  # 音效（1–3 秒）
  python gen_audio.py --project <游戏目录> sfx --id pop --desc "气泡破裂的轻快啵声"

  # 音乐：接口生成约 20 秒，这里做成 16 秒左右的无缝循环
  python gen_audio.py --project <游戏目录> music --id bgm --desc "轻快可爱的儿童游戏背景音乐，木琴和拨弦"
                      [--loop-seconds 16] [--xfade 1.5]

脚本替你做、你不用再操心的：
  - 请求体是纯 ASCII 的 JSON；用的是不需要 workspace ID 的通用端点
  - 音色统一：一个音色最早配好的那句存为「音色锚点」，之后的句子都拿它当参照音频（@voice1）  - 时长按字节算（接口返回的 WAV 头部长度字段不准）；静音、时长和字数不相称、音效过长，判不合格并换种子重试
  - 去掉首尾多余静音、统一响度、转成 MP3（Safari 不放 OGG，MP3 哪里都能放）；原始 WAV 不保留
  - 音乐裁到目标长度，结尾交叉淡化进开头，成为无缝循环
  - 每段最多 3 次尝试，来源和次数记进 assets.json；返回的网址 24 小时失效，所以当场下载
  - 几批同时跑也不丢别人的记录：清单按条目合并、原子写入（store.py）

好不好听脚本判断不了（音色合不合适、有没有念错字、音乐顺不顺耳）：报告里列进要人亲耳听的清单。

key 从用户主目录的 ~/.video2phaser.env 读，一行一个：ARK_API_KEY=…  DASHSCOPE_API_KEY=…。
转码和校验要用 ffmpeg、ffprobe。Python 这边只用标准库。
退出码：0 成功；1 试完仍不合格或出错；2 参数、key 或工具的问题；3 被次数拦下。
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
import zlib
from pathlib import Path


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))          # 同目录的 store：清单的读和写
sys.dont_write_bytecode = True                         # 不在 skill 目录里留 __pycache__
import store  # noqa: E402

ENDPOINT = "https://dashscope.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer"
MODEL = os.environ.get("V2P_AUDIO_MODEL") or "qwen-audio-3.1-tts-next"
MAX_ATTEMPTS = 3
TIMEOUT = 300
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ApiError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Guard(Exception):
    """被次数拦下。"""


class Unfit(Exception):
    """这一版不合格（带原因），换种子再来。"""


def starting_attempts(record, prompt, force=False):
    """(已经试了几次, 之前几轮一共几次, 这次最多试到第几次, 是不是重新开始的一轮)。
    每一段最多 3 次；--force 再给 3 次。上一轮 3 次都不合格、这次描述或句子改了：也重新给 3 次。
    已经出成功、只是想换一版的，仍然占原来的次数。"""
    api = record.get("source", "api") == "api"
    used = int(record.get("attempts", 0)) if api else 0
    before = int(record.get("attemptsBefore", 0)) if api else 0
    if used >= MAX_ATTEMPTS and not record.get("file") and record.get("prompt") not in (None, prompt):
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
def build_body(text_prompt, ref_uri=None, rate=None, seed=None, model=None):
    body = {"model": model or MODEL, "input": {"text_prompt": text_prompt, "format": "wav"}}
    if ref_uri:
        body["input"]["references"] = [{"audio_data": ref_uri}]
    if rate:
        body["input"]["rate"] = rate
    if seed is not None:
        body["input"]["seed"] = seed % 2147483647
    return body


def encode_body(body):
    return json.dumps(body, ensure_ascii=True).encode("ascii")     # 请求体里不留非 ASCII 字符


def hint_for(message):
    known = (
        ("InvalidApiKey", "key 不对：检查 ~/.video2phaser.env 里的 DASHSCOPE_API_KEY。"),
        ("AccessDenied", "这个 key 没有权限：检查百炼里的授权。"),
        ("Model not exist", "模型 ID 不对，或者这个账号用不了它。"),
        ("Throttling", "请求太密：等一会儿再试。"),
        ("DataInspectionFailed", "文本没过内容安全检查：换个说法。"),
        ("exceeds the maximum length", "文本太长了：拆短一点。"),
    )
    for code, text in known:
        if code in message:
            return " " + text
    return ""


def request(url, data, headers, timeout, what):
    """POST 一次，连接层的问题自动重试两次。拿到了服务器的应答（包括报错）就直接返回或抛出。"""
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
                message = json.loads(text).get("message", "")
            except ValueError:
                message = text[:300]
            raise ApiError("%s：接口返回 %d。%s%s" % (what, e.code, message, hint_for(message)), e.code)
        except (urllib.error.URLError, OSError) as e:          # 连不上、超时都在这里
            if attempt < 2:
                last = ApiError("%s：连不上接口（%s），稍后重试" % (what, e))
                time.sleep(3 * (attempt + 1))
                continue
            raise ApiError("%s：连不上接口。%s" % (what, e))
    raise last


def download(url, target):
    with urllib.request.urlopen(url, timeout=180) as resp:
        target.write_bytes(resp.read())
    return target.stat().st_size > 0


# ---------------------------------------------------------------- 音频事实
def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)


def wav_info(path):
    """按字节算 WAV 的真实时长，返回 (秒, 声道, 采样率)。接口返回的文件头部时长字段不准，不能信。"""
    data = path.read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    pos, rate, channels, bits = 12, 0, 0, 0
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = int.from_bytes(data[pos + 4:pos + 8], "little")
        body = data[pos + 8:pos + 8 + 16]
        if cid == b"fmt " and len(body) >= 16:
            channels = int.from_bytes(body[2:4], "little")
            rate = int.from_bytes(body[4:8], "little")
            bits = int.from_bytes(body[14:16], "little")
        elif cid == b"data":
            size = min(size, len(data) - pos - 8) if size else len(data) - pos - 8
            if not rate or not channels or not bits:
                return None
            return size / float(rate * channels * (bits // 8)), channels, rate
        pos += 8 + size + (size % 2)
    return None


def probe_seconds(ffprobe, path):
    p = run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    try:
        return float(p.stdout.decode("utf-8", "replace").strip())
    except ValueError:
        return None


def loudness(ffmpeg, path):
    """峰值和平均电平（dBFS）：用来看一段声音是不是静音。"""
    p = run([ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"])
    data = p.stdout
    if not data:
        return None
    peak = 0
    total = 0
    for i in range(0, len(data) - 1, 2):
        v = data[i] | (data[i + 1] << 8)
        if v >= 32768:
            v -= 65536
        v = abs(v)
        if v > peak:
            peak = v
        total += v * v
    rms = math.sqrt(total / max(1, len(data) // 2))

    def db(x):
        return -100.0 if x < 1 else round(20 * math.log10(x / 32768.0), 1)

    return {"peakDb": db(peak), "rmsDb": db(rms)}


def expected_seconds(text):
    """按字数估这句话念出来大概多久：汉字、数字、字母、标点各占不同的时间。"""
    seconds = 0.0
    for ch in text:
        if ch.isspace():
            continue
        if "\u3400" <= ch <= "\u9fff":
            seconds += 0.28
        elif ch.isdigit():
            seconds += 0.24
        elif ch.isalpha():
            seconds += 0.065
        else:
            seconds += 0.15                                           # 逗号、句号是一次小停顿
    return max(0.5, seconds)


# 首尾只留几十毫秒的静音，其余去掉
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
        "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,areverse")


def codec_args(fmt, channels, bitrate):
    """44.1 kHz 的 MP3（哪里都能放），或 OGG。"""
    return ["-ac", str(channels), "-ar", "44100"] + (
        ["-c:a", "libvorbis", "-q:a", "5"] if fmt == "ogg" else ["-c:a", "libmp3lame", "-b:a", bitrate])


def run_ffmpeg(ffmpeg, args, out, what):
    """跑一次 ffmpeg，并确认真的产出了东西：它有时退出码是 0，输出却是空的。"""
    p = run([ffmpeg, "-v", "error", "-y"] + args + [str(out)])
    if p.returncode != 0 or not out.exists() or out.stat().st_size < 1000:
        raise RuntimeError("%s：\n%s" % (what, p.stderr.decode("utf-8", "replace").strip()[-400:]))


def trim_silence(ffmpeg, raw, workdir):
    stage = workdir / "trimmed.wav"
    run_ffmpeg(ffmpeg, ["-i", str(raw), "-af", TRIM, "-c:a", "pcm_s16le"], stage, "去掉首尾静音失败")
    return stage


def normalize(ffmpeg, src, out, target, channels, bitrate, fmt):
    # 响度留 3 dB 余量，MP3 编码后也不会削波
    # 去静音和响度标准化分两次做：放在同一条滤镜链里，ffmpeg 7.1 处理 3 秒以上的音频会崩
    run_ffmpeg(ffmpeg, ["-i", str(src), "-af", "loudnorm=I=%s:TP=-3:LRA=11" % target]
               + codec_args(fmt, channels, bitrate), out, "转码失败")


def loop_length(total, loop_seconds, xfade):
    """实际能做成的循环长度：生成的音乐不够长时，有多长循环多长。"""
    return loop_seconds if total >= loop_seconds + xfade else max(2.0, total - xfade)


def build_loop(ffmpeg, raw, workdir, out, fmt, loop, xfade):
    """把一段音乐裁成 loop 秒长的无缝循环：结尾多出来的 xfade 秒，交叉淡化进开头。
    分两步做：先把开头和结尾各截成一段，再把两段送进 acrossfade。同一段音频在一条滤镜链里用两次，这个滤镜会输出为空。"""
    head, tail = workdir / "head.wav", workdir / "tail.wav"
    cut = ("[0:a]asplit[s1][s2];[s1]atrim=0:%.3f,asetpts=PTS-STARTPTS[a];"
           "[s2]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS[b]" % (loop, loop, loop + xfade))
    p = run([ffmpeg, "-v", "error", "-y", "-i", str(raw), "-filter_complex", cut,
             "-map", "[a]", "-c:a", "pcm_s16le", str(head), "-map", "[b]", "-c:a", "pcm_s16le", str(tail)])
    if p.returncode != 0 or not head.exists() or not tail.exists():
        raise RuntimeError("截取音乐的头尾失败：\n%s" % p.stderr.decode("utf-8", "replace").strip()[-400:])
    run_ffmpeg(ffmpeg, ["-i", str(tail), "-i", str(head), "-filter_complex",
                        "[0:a][1:a]acrossfade=d=%.3f:c1=tri:c2=tri,loudnorm=I=-18:TP=-3:LRA=14[out]" % xfade,
                        "-map", "[out]"] + codec_args(fmt, 2, "128k"), out, "做循环失败")


# ---------------------------------------------------------------- 清单
def read_json(path, what):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        bail("%s 读不了：%s" % (what, e), 1)


def relative(project, path):
    return path.relative_to(project).as_posix()


def keep_rejected(project, what, attempt, raw):
    folder = project / "build" / "rejected"
    folder.mkdir(parents=True, exist_ok=True)
    raw.replace(folder / ("%s-%d.wav" % (what, attempt)))


# ---------------------------------------------------------------- 检查：处理完还要合格的才算
def wav_seconds(raw):
    info = wav_info(raw)
    if not info:
        raise RuntimeError("下载到的不是 WAV。")
    return info[0]


def not_silent(ffmpeg, raw):
    """先看原始音频：全是静音的话，去了静音就什么都不剩，转码会失败，要在这里就说清楚。"""
    level = loudness(ffmpeg, raw)
    if not level:
        raise RuntimeError("读不出音频的电平。")
    if level["peakDb"] < -40:
        raise Unfit("几乎是静音（峰值 %s dB）" % level["peakDb"])


def seconds_of(ffprobe, path):
    seconds = probe_seconds(ffprobe, path)
    if not seconds:
        raise RuntimeError("处理后的音频读不出时长。")
    return seconds


def prepare_speech(ffmpeg, ffprobe, raw, workdir, text, fmt):
    seconds = wav_seconds(raw)
    if seconds > 30:
        raise Unfit("念出来 %.1f 秒，太长了" % seconds)
    not_silent(ffmpeg, raw)
    out = workdir / ("out." + fmt)
    normalize(ffmpeg, trim_silence(ffmpeg, raw, workdir), out, -16, 1, "96k", fmt)
    seconds = seconds_of(ffprobe, out)
    want = expected_seconds(text)
    if not 0.4 * want <= seconds <= 2.2 * want + 0.6:
        raise Unfit("念出来 %.1f 秒，和字数不相称（这句话大约 %.1f 秒）" % (seconds, want))
    return out, seconds, loudness(ffmpeg, out)


def prepare_sfx(ffmpeg, ffprobe, raw, workdir, fmt, max_seconds):
    not_silent(ffmpeg, raw)
    out = workdir / ("out." + fmt)
    normalize(ffmpeg, trim_silence(ffmpeg, raw, workdir), out, -14, 1, "96k", fmt)
    seconds = seconds_of(ffprobe, out)
    if seconds > 1.5 * max_seconds + 1.0:
        raise Unfit("音效 %.1f 秒，太长了（要在 %d 秒以内）" % (seconds, max_seconds))
    return out, seconds, loudness(ffmpeg, out)


def prepare_music(ffmpeg, ffprobe, raw, workdir, fmt, loop_seconds, xfade):
    total = wav_seconds(raw)
    if total < xfade * 2 + 3:
        raise Unfit("音乐只有 %.1f 秒，太短，做不成循环" % total)
    not_silent(ffmpeg, raw)
    loop = loop_length(total, loop_seconds, xfade)
    out = workdir / ("out." + fmt)
    build_loop(ffmpeg, raw, workdir, out, fmt, loop, xfade)
    return out, seconds_of(ffprobe, out), dict(loudness(ffmpeg, out), loopSeconds=round(loop, 2))


# ---------------------------------------------------------------- 一次生成的主线
def has_cjk(text):
    return any("\u3400" <= ch <= "\u9fff" for ch in text)


def format_speech_prompt(lang, lead, text, has_anchor=False, hint=""):
    quoted = text.strip()
    end = "" if quoted and quoted[-1] in "。！？!?.…" else ("。" if (lang or "").lower().startswith("zh") else ".")
    if (lang or "").lower().startswith("zh") or has_cjk(quoted):
        prefix = lead if has_anchor else (lead + "，" if lead else "")
        prompt = "%s说：“%s%s”只有人声，没有背景音乐，没有音效。" % (prefix, quoted, end)
    elif has_anchor:
        prompt = "%s says: \"%s%s\" Clean speech only, no background music, no sound effects." % (lead, quoted, end)
    else:
        prompt = "%s speaking: \"%s%s\" Clean speech only, no background music, no sound effects." % (lead, quoted, end)
    if hint:
        prompt += " " + hint.strip()
    return prompt


def format_sfx_prompt(desc, max_seconds, hint=""):
    text = desc.strip().rstrip("。.")
    if has_cjk(text):
        prompt = "%s。纯音效，没有人声，没有音乐，时长约 %d 秒。" % (text, max_seconds)
    else:
        prompt = "%s. Sound effect only, no speech, no music, about %d seconds." % (text, max_seconds)
    if hint:
        prompt += " " + hint.strip()
    return prompt


def format_music_prompt(desc, approx_seconds, hint=""):
    text = desc.strip().rstrip("。.")
    if has_cjk(text):
        prompt = "%s。纯音乐，没有人声，没有人声哼唱，节奏稳定，约 %d 秒。" % (text, approx_seconds)
    else:
        prompt = "%s. Instrumental music only, no vocals, no humming, steady tempo, about %d seconds." % (text, approx_seconds)
    if hint:
        prompt += " " + hint.strip()
    return prompt


def produce(ctx, what, prompt, bucket, extra, prepare, finish, ref_uri=None, note=""):
    """最多试 3 次。每次都先记账再调用，中途断了次数也不会归零。
    返回 1 成功，0 试完仍不合格，None 是 --dry-run。finish(处理好的文件, 秒数) 负责挪到最终位置并返回 (路径, 要记进清单的字段)。"""
    project, book, manifest, tools, headers, args = ctx
    record = bucket.get(what) or {}
    attempts, before, limit, fresh = starting_attempts(record, prompt, bool(args.force))
    if fresh:
        print("%s：上一轮 %d 次都不合格。这次描述或句子改了，重新给 %d 次。" % (what, before, MAX_ATTEMPTS))
    if attempts >= limit:
        raise Guard("%s 已经试过 %d 次，都用完了。改一改描述或 content.json 里的句子再出；"
                    "确实要再来加 --force，报告里写明。" % (what, attempts))
    base_seed = zlib.crc32(prompt.encode("utf-8"))                 # 同一段文字每次重试换一个种子，结果才会不同

    while attempts < limit:
        attempts += 1
        print("%s：第 %d/%d 次%s" % (what, attempts, limit, note))
        body = build_body(prompt, ref_uri, args.rate, base_seed + attempts, args.model)
        if args.dry_run:                                              # 只看请求：不调用，也不记账
            text = json.dumps(body, ensure_ascii=False, indent=2)
            print(text.replace(ref_uri, "<参照音频>") if ref_uri else text)
            return None
        bucket[what] = dict(record, source="api", attempts=attempts, attemptsBefore=before, prompt=prompt, **extra)
        book.save()                                                  # 先记账再调用，中途断了次数也不会归零
        data = request(ENDPOINT, encode_body(body), headers, TIMEOUT, what)
        audio = (data.get("output") or {}).get("audio") or {}
        if not audio.get("url"):
            raise ApiError("%s：接口没有返回音频地址。%s" % (what, json.dumps(data, ensure_ascii=False)[:300]))
        workdir = Path(tempfile.mkdtemp(prefix="v2p-aud-"))
        raw = workdir / "raw.wav"
        download(audio["url"], raw)
        try:
            out, seconds, info = prepare(tools[0], tools[1], raw, workdir)
        except Unfit as e:
            print("  不合格：%s" % e)
            keep_rejected(project, what, attempts, raw)
            shutil.rmtree(str(workdir), ignore_errors=True)
            if attempts >= limit:
                print("  被拒的音频留在 build/rejected/。")
                return 0
            continue
        except Exception:
            shutil.rmtree(str(workdir), ignore_errors=True)
            raise
        final, detail = finish(out, seconds)
        shutil.rmtree(str(workdir), ignore_errors=True)
        said = detail.pop("said", "")
        old = record.get("file")
        bucket[what].update(detail)
        book.save()
        if old and old != detail.get("file") and (project / old).is_file():
            (project / old).unlink()                                  # 换了格式或占位文件，别留下孤儿
        more = "  · 循环 %.1f 秒" % info["loopSeconds"] if "loopSeconds" in info else ""
        print("完成 %s → %s  %.1f 秒  峰值 %s dB  第 %d 次%s%s" % (
            what, detail["file"], seconds, info["peakDb"], attempts, more, said))
        return 1
    return 0


def run_batch(ctx, jobs):
    """jobs 是 (名称, 提示词, 记录所在的字典, 附加字段, 检查函数, 落位函数, 参照音频, 备注) 的序列，可以是生成器。"""
    ok = failed = guarded = count = 0
    for job in jobs:
        count += 1
        try:
            result = produce(ctx, *job)
            if result:
                ok += 1
        except Guard as e:
            print(str(e))
            failed += 1
            guarded += 1
        except (ApiError, ValueError, RuntimeError) as e:
            print(str(e))
            failed += 1
    if ctx[5].dry_run:
        return 0
    if count > 1:
        print("批量结束：%d 段成功，%d 段没成。" % (ok, failed))
    return 3 if guarded else (1 if failed else 0)


# ---------------------------------------------------------------- 台词
def speech_jobs(content, lang, only_id, redo, done):
    """要配音的句子：content.json 的 strings[lang] 里不在 silent 的键；默认只挑还没有音频文件的。"""
    if content.get("voice", "all") == "none":
        bail("content.json 里 voice 是 none：这个游戏不配音。要配音先把它改成 \"all\"。")
    table = (content.get("strings") or {}).get(lang)
    if table is None:
        bail("content.json 里没有 %s 的文案。" % lang)
    silent = set(content.get("silent") or [])
    speakers = content.get("speakers") or {}
    keys = [only_id] if only_id else [k for k in table if k not in silent]
    jobs = []
    for key in keys:
        if key not in table:
            bail("content.json 的 %s 文案里没有键 \"%s\"。" % (lang, key))
        if redo or only_id or key not in done:
            jobs.append((key, table[key], speakers.get(key, "narrator")))
    return jobs


def do_speech(ctx, args):
    project, book, manifest, tools, headers, _ = ctx
    content = read_json(project / "content.json", "content.json")
    lang = args.lang or content.get("defaultLanguage")
    lines = manifest["audio"].setdefault("lines", {}).setdefault(lang, {})
    voices = manifest["audio"].setdefault("voices", {})
    done = {k for k, v in lines.items() if v.get("file") and (project / v["file"]).is_file()}
    items = speech_jobs(content, lang, args.id, args.redo, done)
    if not items:
        print("%s 的台词都配好了，没有要生成的。" % lang)
        return 0

    for speaker in sorted({speaker for _, _, speaker in items}):
        voice = voices.setdefault(speaker, {})
        if args.style:
            voice["style"] = args.style.strip()
        if voice.get("anchor") and not (project / voice["anchor"]).is_file():
            voice.pop("anchor", None)                                 # 锚点文件没了就当没有
        if args.reset_anchor and voice.get("anchor"):
            (project / voice["anchor"]).unlink()
            voice.pop("anchor", None)
            print("已去掉音色「%s」的锚点，接下来最早配好的那句会成为新锚点。" % speaker)
        if not voice.get("anchor") and not voice.get("style"):
            bail("还没给音色 \"%s\" 定描述。第一次生成时带上，例如："
                 "--style \"温柔亲切的年轻女性，语速偏慢\"" % speaker)

    def build(key, text, speaker):
        voice = voices[speaker]
        anchor = None if args.no_anchor else voice.get("anchor")     # 现算：同一批里前一句存的锚点，后一句就能用
        if anchor:
            lead = "@voice1"
            ref = "data:audio/mpeg;base64," + base64.b64encode((project / anchor).read_bytes()).decode("ascii")
        else:
            lead, ref = voice["style"] + ("，" if lang.lower().startswith("zh") else ","), None
        prompt = format_speech_prompt(lang, lead.rstrip("，,"), text, bool(anchor), args.hint or "")
        final = project / "assets" / "audio" / "voice" / lang / (key + "." + args.format)
        final.parent.mkdir(parents=True, exist_ok=True)

        def finish(out, seconds, final=final, anchor=anchor, speaker=speaker, voice=voice):
            out.replace(final)
            said = ""
            if not anchor and not args.no_anchor:                    # 这个音色的第一句：存为锚点
                anchor_path = final.with_name(speaker + "-anchor." + args.format)
                shutil.copyfile(str(final), str(anchor_path))
                voice["anchor"] = relative(project, anchor_path)
                said = "  · 已存为音色 \"%s\" 的锚点" % speaker
            return final, {"file": relative(project, final), "seconds": round(seconds, 2), "said": said}

        return (key, prompt, lines, {"voice": speaker},
                lambda f, p, raw, wd, text=text: prepare_speech(f, p, raw, wd, text, args.format),
                finish, ref, "（以音色锚点为参照）" if ref else "")

    code = run_batch(ctx, (build(key, text, speaker) for key, text, speaker in items))
    print("  听感脚本判断不了：报告里列进要人亲耳听的清单。")
    return code


def do_sfx(ctx, args):
    project, book, manifest, tools, headers, _ = ctx
    bucket = manifest["audio"].setdefault("sfx", {})
    folder = project / "assets" / "audio" / "sfx"
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / (args.id + "." + args.format)
    prompt = format_sfx_prompt(args.desc, args.max_seconds, args.hint or "")

    def finish(out, seconds):
        out.replace(final)
        return final, {"file": relative(project, final), "seconds": round(seconds, 2)}

    return run_batch(ctx, [(args.id, prompt, bucket, {},
                            lambda f, p, raw, wd: prepare_sfx(f, p, raw, wd, args.format, args.max_seconds), finish)])


def do_music(ctx, args):
    project, book, manifest, tools, headers, _ = ctx
    bucket = manifest["audio"].setdefault("music", {})
    folder = project / "assets" / "audio" / "music"
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / (args.id + "." + args.format)
    want = max(args.loop_seconds + args.xfade, args.loop_seconds)
    prompt = format_music_prompt(args.desc, int(want) + 3, args.hint or "")

    def finish(out, seconds):
        out.replace(final)
        return final, {"file": relative(project, final), "loop": True, "seconds": round(seconds, 2)}

    return run_batch(ctx, [(args.id, prompt, bucket, {},
                            lambda f, p, raw, wd: prepare_music(f, p, raw, wd, args.format, args.loop_seconds, args.xfade),
                            finish)])


# ---------------------------------------------------------------- 入口
def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    def common(before_sub):
        """通用参数写在子命令前后都行。子命令这一份不带默认值（SUPPRESS），免得盖掉前面写好的。"""
        p = argparse.ArgumentParser(add_help=False)
        unset = argparse.SUPPRESS
        p.add_argument("--project", default=None if before_sub else unset,
                       help="游戏目录（里面有 content.json 和 assets.json）")
        p.add_argument("--format", choices=("mp3", "ogg"), default="mp3" if before_sub else unset, help="输出格式，默认 mp3")
        p.add_argument("--rate", type=float, default=None if before_sub else unset, help="语速 0.5–2.0，不写用接口默认")
        p.add_argument("--model", default=None if before_sub else unset, help="覆盖默认模型 ID（也可用环境变量 V2P_AUDIO_MODEL）")
        p.add_argument("--force", action="store_true", default=False if before_sub else unset,
                       help="次数用完了也要再试；报告里要写明")
        p.add_argument("--dry-run", action="store_true", default=False if before_sub else unset,
                       help="不调接口，只打印将要发送的请求")
        return p

    ap = argparse.ArgumentParser(description="生音：qwen-audio，带校验、音色锚点、转码和记账", parents=[common(True)])
    sub = ap.add_subparsers(dest="kind", required=True)

    s = sub.add_parser("speech", parents=[common(False)],
                       help="台词：文本来自 content.json，谁来说由 content.json 的 speakers 决定（默认 narrator）")
    s.add_argument("--lang", help="语言，不写用 content.json 的 defaultLanguage")
    s.add_argument("--id", help="只配这一句（台词键）")
    s.add_argument("--missing", action="store_true", help="配所有还没有音频的句子")
    s.add_argument("--redo", action="store_true", help="和 --missing 一起用：已有的也重配")
    s.add_argument("--style", help="音色描述，第一次用某个音色时给")
    s.add_argument("--hint", help="这次追加的要求")
    s.add_argument("--reset-anchor", action="store_true", help="去掉涉及到的音色的锚点，最早配好的那句成为新锚点")
    s.add_argument("--no-anchor", action="store_true", help="不用锚点参照，只按描述生成")

    s = sub.add_parser("sfx", parents=[common(False)], help="音效")
    s.add_argument("--id", required=True)
    s.add_argument("--desc", required=True, help="音效描述")
    s.add_argument("--max-seconds", type=int, default=3, help="时长的上限，默认 3 秒")
    s.add_argument("--hint", help="这次追加的要求")

    s = sub.add_parser("music", parents=[common(False)], help="背景音乐（做成无缝循环）")
    s.add_argument("--id", required=True)
    s.add_argument("--desc", required=True, help="风格、情绪、乐器")
    s.add_argument("--loop-seconds", type=float, default=16, help="循环长度，默认 16 秒")
    s.add_argument("--xfade", type=float, default=1.5, help="首尾交叉淡化的长度，默认 1.5 秒")
    s.add_argument("--hint", help="这次追加的要求")

    args = ap.parse_args()
    if not args.project:
        ap.exit(2, "要给 --project <游戏目录>。\n")
    if args.kind == "music" and args.loop_seconds < 4:
        ap.exit(2, "循环长度至少 4 秒。\n")

    project = Path(args.project).resolve()
    if not (project / "content.json").is_file():
        bail("%s 不像游戏目录：里面没有 content.json。先用 new_game.py 搭骨架。" % project)
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        bail("找不到 ffmpeg 或 ffprobe。转码和校验要用它们。")
    api_key = read_key("DASHSCOPE_API_KEY")
    if not api_key and not args.dry_run:
        bail("在 %s 里没有找到 DASHSCOPE_API_KEY（生音的 key）。\n"
             "两个 key 都放在这个文件里，一行一个：ARK_API_KEY=…  DASHSCOPE_API_KEY=…" % KEYS_FILE)

    try:
        book = store.Manifest.load(project / "assets.json")
    except (OSError, ValueError) as e:
        bail("assets.json 读不了：%s" % e, 1)
    manifest = book.data
    manifest.setdefault("audio", {})
    ctx = (project, book, manifest, (ffmpeg, ffprobe),
           {"Authorization": "Bearer " + (api_key or ""), "Content-Type": "application/json"}, args)
    return {"speech": do_speech, "sfx": do_sfx, "music": do_music}[args.kind](ctx, args)


if __name__ == "__main__":
    raise SystemExit(main())
