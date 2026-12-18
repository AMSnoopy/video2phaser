#!/usr/bin/env python3
# coding: utf-8
"""scripts/ 的自测：不联网，在临时目录里造素材、搭骨架，检查每个脚本的内部逻辑和退出码。

改过 scripts/ 里任何脚本之后运行：
  python scripts/selftest.py
exit 0 = 全部通过。会用系统里的 ffmpeg、ffprobe 做转码、对账和抽帧的用例；装了 Chrome 或 Edge 的话，还会起一次无头浏览器
把骨架真的点进对局（play.py 的用例，约 10 秒）。没有它们时相关用例会跳过并说明。
只依赖 Python 标准库，不读写任何真实的游戏目录。
"""
import ast
import contextlib
import copy
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from pathlib import Path

sys.dont_write_bytecode = True                               # 不在 skill 目录里留 __pycache__
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_build as check_mod   # noqa: E402
import frames as frames_mod       # noqa: E402
import gen_audio as audio         # noqa: E402
import gen_image as image         # noqa: E402
import new_game as new            # noqa: E402
import play as play_mod           # noqa: E402
import serve as serve_mod         # noqa: E402
import store as store_mod         # noqa: E402
import verify_assets as verify    # noqa: E402

FFMPEG, FFPROBE = shutil.which("ffmpeg"), shutil.which("ffprobe")
TOOLS = (FFMPEG, FFPROBE) if FFMPEG and FFPROBE else None
WORK = Path(tempfile.mkdtemp(prefix="video2phaser-selftest-"))
results, skipped = [], []


def expect(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "\n      " + str(detail)[:700]))


def skip(name, why):
    skipped.append(name)
    print("SKIP  %s（%s）" % (name, why))


def quiet(fn):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = fn()
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    return code, out.getvalue()


def raises(exception, fn):
    try:
        fn()
    except exception:
        return True
    except Exception as e:                                     # noqa: BLE001 - 别的异常说明用例本身有问题
        print("      非预期异常：%r" % (e,))
    return False


def guard_message(fn):
    try:
        fn()
    except image.Guard as e:
        return str(e)
    return None


# ---------------------------------------------------------------- 造素材的帮手
def tone_wav(path, seconds, rate=22050, pad=0.0, silent=False):
    """一段 WAV：pad 秒静音 + seconds 秒 440 Hz + pad 秒静音。silent 为真时全是静音。"""
    chunks = []
    for i in range(int(rate * (seconds + 2 * pad))):
        t = i / float(rate)
        inside = pad <= t < pad + seconds
        v = 0 if silent or not inside else int(8000 * math.sin(2 * math.pi * 440 * t))
        chunks.append(struct.pack("<h", v))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(chunks))
    return path


def alpha_map(width, height, blocks=(), stray=None):
    """一张"透明通道图"：底全透明，blocks 是 (x0, y0, x1, y1) 的不透明块；stray 是 (x, y, alpha) 的杂点。"""
    data = bytearray(width * height)
    for x0, y0, x1, y1 in blocks:
        for y in range(y0, y1):
            for x in range(x0, x1):
                data[y * width + x] = 255
    if stray:
        data[stray[1] * width + stray[0]] = stray[2]
    return bytes(data)


def manifest_with_images(count):
    return {"images": {"img%d" % i: {"source": "api", "file": "assets/images/img%d.png" % i} for i in range(count)}}


# ---------------------------------------------------------------- gen_image
raw = image.encode_body(image.build_body("一只橘色小猫，卡通风格", 960, 960, True, ["data:image/png;base64,AAAA"]))
body = json.loads(raw.decode("ascii"))
expect("gen_image：请求体是纯 ASCII，水印关闭，背景、尺寸、参照写死", raw.decode("ascii").isascii() and body["watermark"] is False
       and body["background"] == "transparent" and body["size"] == "960x960" and body["model"] == image.MODEL
       and body["image"] == ["data:image/png;base64,AAAA"], body)
tall = image.api_size(256, 512)
expect("gen_image：尺寸不足时等比放大到接口下限，比例不变", image.api_size(512, 512) == (960, 960, True)
       and tall[2] and tall[0] * tall[1] >= image.MIN_PIXELS and abs(tall[0] / tall[1] - 0.5) < 0.01, (image.api_size(512, 512), tall))
expect("gen_image：尺寸够时原样发送", image.api_size(1280, 720) == (1280, 720, False) and image.api_size(2048, 1080)[2] is False)
big = image.api_size(4000, 4000)
expect("gen_image：尺寸超上限时缩小", big[2] and big[0] * big[1] <= image.MAX_PIXELS and big[0] % 2 == 0 and big[1] % 2 == 0, big)
expect("gen_image：尺寸写法不对会被拒绝", raises(ValueError, lambda: image.parse_size("512"))
       and raises(ValueError, lambda: image.parse_size("512乘512")))
expect("gen_image：宽高比超范围会被拒绝", raises(ValueError, lambda: image.parse_size("64x4096"))
       and raises(ValueError, lambda: image.parse_size("0x100")))

sprite = alpha_map(200, 200, [(60, 60, 140, 140)])
expect("gen_image：居中的透明立绘合格", image.check_transparent(sprite, 200, 200) == [], image.check_transparent(sprite, 200, 200))
expect("gen_image：背景没去掉会被拒（四角不透明）", any("四角" in p for p, _ in image.check_transparent(alpha_map(200, 200, [(0, 0, 200, 200)]), 200, 200)))
expect("gen_image：主体贴边（被裁）会被拒", any("贴" in p for p, _ in image.check_transparent(alpha_map(200, 200, [(40, 40, 200, 160)]), 200, 200)))
expect("gen_image：整张透明会被拒", len(image.check_transparent(alpha_map(200, 200), 200, 200)) == 1)

cells = [(c * 100 + 30, r * 100 + 30, c * 100 + 70, r * 100 + 70) for r in range(2) for c in range(3)]
board = alpha_map(300, 200, cells, stray=(299, 199, 10))
expect("gen_image：网格板合格，右下角 alpha=10 的杂点不算内容", image.check_grid(board, 300, 200, 3, 2) == [],
       image.check_grid(board, 300, 200, 3, 2))
expect("gen_image：空格会被指出", "第 6 格是空的" in image.check_grid(alpha_map(300, 200, cells[:5]), 300, 200, 3, 2)[0][0])
crossing = image.check_grid(alpha_map(300, 200, cells + [(60, 130, 140, 170)]), 300, 200, 3, 2)
expect("gen_image：内容压到格线会被指出（相邻的两格）", len(crossing) == 1 and "第 4、5 格" in crossing[0][0] and "压到了格线" in crossing[0][0], crossing)

expect("gen_image：到 30 张就拦", guard_message(lambda: image.check_cap(manifest_with_images(30), ["new"], False)) is not None)
expect("gen_image：--complex 时放宽到 50", guard_message(lambda: image.check_cap(manifest_with_images(49), ["new"], True)) is None
       and guard_message(lambda: image.check_cap(manifest_with_images(50), ["new"], True)) is not None)
expect("gen_image：--cap 可自定义图片上限", guard_message(lambda: image.check_cap(manifest_with_images(55), ["new"], False, cap_override=60)) is None
       and guard_message(lambda: image.check_cap(manifest_with_images(5), ["new"], False, cap_override=5)) is not None)
expect("gen_image：重出已有的图不占新名额", guard_message(lambda: image.check_cap(manifest_with_images(30), ["img3"], False)) is None)

failed_round = {"source": "api", "attempts": 3, "prompt": "旧提示词"}
kept = dict(failed_round, file="assets/images/a.png", attemptsBefore=3)
expect("gen_image：3 次没出合格时，改了提示词就重新给 3 次；没改还是拦",
       image.starting_attempts(failed_round, "新提示词") == (0, 3, 3, True)
       and image.starting_attempts(failed_round, "旧提示词") == (3, 0, 3, False), image.starting_attempts(failed_round, "新提示词"))
expect("gen_image：已出成功的图换一版仍占原次数，--force 再给 3 次；模板占位图不占次数",
       image.starting_attempts(kept, "新提示词") == (3, 3, 3, False) and image.starting_attempts(kept, "新提示词", True) == (3, 3, 6, False)
       and image.starting_attempts({}, "x") == (0, 0, 3, False) and image.starting_attempts({"source": "template"}, "x") == (0, 0, 3, False),
       (image.starting_attempts(kept, "新提示词"), image.starting_attempts(kept, "新提示词", True)))

# ---------------------------------------------------------------- gen_audio
wav = tone_wav(WORK / "a.wav", 1.0, pad=0.4)
info = audio.wav_info(wav)
expect("gen_audio：WAV 时长按字节算（0.4 秒静音 + 1 秒 + 0.4 秒静音）", info and abs(info[0] - 1.8) < 0.01 and info[1] == 1, info)
bloated = bytearray(wav.read_bytes())
bloated[4:8] = struct.pack("<I", 10 ** 8)                    # 把 RIFF 长度写大，模拟接口返回的头部
p = WORK / "bloated.wav"
p.write_bytes(bytes(bloated))
expect("gen_audio：头部长度字段不准时仍算对", abs(audio.wav_info(p)[0] - 1.8) < 0.01, audio.wav_info(p))
(WORK / "none.txt").write_text("x", encoding="utf-8")
expect("gen_audio：不是 WAV 就返回 None", audio.wav_info(WORK / "none.txt") is None)
expect("gen_audio：时长估计随字数增长，短句不少于 0.5 秒", audio.expected_seconds("太棒了！") < audio.expected_seconds("我们来玩找星星。")
       and audio.expected_seconds("12") == 0.5 and audio.expected_seconds("Find the star and tap it.") > 1.0)
raw = audio.encode_body(audio.build_body("温柔的女性说：“你好”。", "data:audio/mpeg;base64,AAAA", 0.9, 5))
body = json.loads(raw.decode("ascii"))
expect("gen_audio：请求体是纯 ASCII，带参照、语速和种子", raw.decode("ascii").isascii()
       and body["input"]["references"][0]["audio_data"].startswith("data:audio/mpeg") and body["input"]["rate"] == 0.9
       and body["input"]["seed"] == 5 and body["input"]["format"] == "wav" and body["model"] == audio.MODEL, body)
expect("gen_audio：循环长度随素材长度调整", audio.loop_length(20, 16, 1.5) == 16 and audio.loop_length(12, 16, 1.5) == 10.5,
       (audio.loop_length(20, 16, 1.5), audio.loop_length(12, 16, 1.5)))
expect("gen_audio：非中文台词/音效/音乐使用英文提示包裹，中文使用中文包裹",
       "Clean speech only" in audio.format_speech_prompt("en", "Warm narrator", "Great job!", False)
       and "只有人声" in audio.format_speech_prompt("zh-Hans", "温柔女声", "太棒了！", False)
       and "Sound effect only" in audio.format_sfx_prompt("Crisp bubble pop", 2)
       and "Instrumental music only" in audio.format_music_prompt("Light marimba loop", 18))
expect("gen_image/gen_audio：build_body 支持显式覆盖 model",
       image.build_body("cat", 1024, 1024, True, [], model="custom-img")["model"] == "custom-img"
       and audio.build_body("hi", None, None, None, model="custom-aud")["model"] == "custom-aud")

content = {"voice": "all", "strings": {"zh-Hans": {"a": "你好", "b": "再见", "hud": "分数"}, "en": {"a": "Hello"}},
           "silent": ["hud"], "speakers": {"b": "cat"}}
expect("gen_audio：要配音的句子 = 不静音、还没有音频的，谁来说看 speakers",
       audio.speech_jobs(content, "zh-Hans", None, False, {"a": 1}) == [("b", "再见", "cat")],
       audio.speech_jobs(content, "zh-Hans", None, False, {"a": 1}))
expect("gen_audio：voice 为 none 时拒绝配音", quiet(lambda: audio.speech_jobs(dict(content, voice="none"), "zh-Hans", None, False, {}))[0] == 2)
expect("gen_audio：--redo 把已有的也重配", [j[0] for j in audio.speech_jobs(content, "zh-Hans", None, True, {"a": 1})] == ["a", "b"])
expect("gen_audio：3 次不合格后，改了描述或句子就重新给 3 次；--force 再给 3 次",
       audio.starting_attempts(failed_round, "新提示词") == (0, 3, 3, True)
       and audio.starting_attempts(failed_round, "旧提示词") == (3, 0, 3, False)
       and audio.starting_attempts({"attempts": 2}, "x", True) == (2, 0, 5, False),
       (audio.starting_attempts(failed_round, "新提示词"), audio.starting_attempts({"attempts": 2}, "x", True)))

if TOOLS:
    ffmpeg, ffprobe = TOOLS
    wd = WORK / "aud"
    wd.mkdir()
    out, seconds, level = audio.prepare_speech(ffmpeg, ffprobe, wav, wd, "太棒了！", "mp3")
    expect("gen_audio：台词去掉首尾静音、转成 MP3（约 1 秒）", out.suffix == ".mp3" and 0.85 <= seconds <= 1.25 and level["peakDb"] > -20,
           (out.suffix, seconds, level))
    long_wav = tone_wav(WORK / "long.wav", 6.0)
    out, seconds, level = audio.prepare_speech(ffmpeg, ffprobe, long_wav, wd, "我们一起数一数，这里一共有多少朵漂亮的小花。", "mp3")
    expect("gen_audio：长台词（6 秒）也能处理——去静音和响度标准化要分两遍做", abs(seconds - 6.0) < 0.15 and level["peakDb"] > -20, (seconds, level))
    expect("gen_audio：念得比字数应有的时长长太多会被拒",
           raises(audio.Unfit, lambda: audio.prepare_speech(ffmpeg, ffprobe, long_wav, wd, "太棒了！", "mp3")))
    expect("gen_audio：静音的台词会被拒",
           raises(audio.Unfit, lambda: audio.prepare_speech(ffmpeg, ffprobe, tone_wav(WORK / "silent.wav", 1.0, silent=True), wd, "太棒了！", "mp3")))
    out, seconds, level = audio.prepare_sfx(ffmpeg, ffprobe, tone_wav(WORK / "sfx.wav", 0.3, pad=0.2), wd, "mp3", 3)
    expect("gen_audio：音效去掉首尾静音后约 0.3 秒", 0.2 <= seconds <= 0.6, seconds)
    expect("gen_audio：过长的音效会被拒", raises(audio.Unfit, lambda: audio.prepare_sfx(ffmpeg, ffprobe, long_wav, wd, "mp3", 3)))
    out, seconds, level = audio.prepare_music(ffmpeg, ffprobe, tone_wav(WORK / "music.wav", 20.0), wd, "mp3", 16, 1.5)
    expect("gen_audio：20 秒素材做成 16 秒无缝循环", abs(seconds - 16) < 0.15 and level["loopSeconds"] == 16, (seconds, level))
    out, seconds, level = audio.prepare_music(ffmpeg, ffprobe, tone_wav(WORK / "music12.wav", 12.0), wd, "mp3", 16, 1.5)
    expect("gen_audio：素材不够长时有几秒循环几秒", abs(seconds - 10.5) < 0.15, seconds)
    expect("gen_audio：太短的素材做不成循环",
           raises(audio.Unfit, lambda: audio.prepare_music(ffmpeg, ffprobe, tone_wav(WORK / "short.wav", 5.0), wd, "mp3", 16, 1.5)))
else:
    skip("gen_audio 的转码用例", "找不到 ffmpeg 或 ffprobe")

# ---------------------------------------------------------------- new_game + verify_assets
def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode


def scaffold(folder, *extra):
    """搭一个骨架，返回 (退出码, 输出, content.json 解析结果)。"""
    sys.argv = ["new_game.py", str(WORK / folder)] + list(extra)
    code, text = quiet(new.main)
    path = WORK / folder / "content.json"
    return code, text, (json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {})


code, text, content = scaffold("scaffold-remix", "--lang", "en", "--size", "1280x720", "--stages", "remix")
expect("new_game：--stages remix 生成含 2 改编 的 7 环节进度表",
       code == 0 and "| 2 改编 |" in (WORK / "scaffold-remix" / "build" / "progress.md").read_text(encoding="utf-8"), text)
game = WORK / "scaffold-game"
code, text, content = scaffold("scaffold-game", "--lang", "zh-Hans", "--also", "en", "--size", "1280x720")
config = (game / "src" / "config.js").read_text(encoding="utf-8") if code == 0 else ""
expect("new_game：搭出骨架（页面、Phaser、进度文件、写好的分辨率）", code == 0 and (game / "index.html").is_file()
       and (game / "lib" / "phaser.min.js").is_file() and (game / "build" / "progress.md").is_file() and "width: 1280" in config, text)
expect("new_game：给的主语言写成 defaultLanguage，排在 languages 第一位",
       content.get("defaultLanguage") == "zh-Hans" and content.get("languages") == ["zh-Hans", "en"]
           and "主语言 zh-Hans" in (game / "build" / "progress.md").read_text(encoding="utf-8"), content)
ui_src = (game / "src" / "core" / "ui.js").read_text(encoding="utf-8")
main_src = (game / "src" / "main.js").read_text(encoding="utf-8")
scene_src = {p.name: p.read_text(encoding="utf-8") for p in (game / "src" / "scenes").glob("*.js")}
expect("模板：按倍率出图——画布 = 设计分辨率 × 倍率，开了系统缩放的屏幕上才不糊",
       "export const RENDER_SCALE" in ui_src and "width: GAME.width * RENDER_SCALE" in main_src
       and "height: GAME.height * RENDER_SCALE" in main_src, (main_src[-500:], ui_src[:700]))
expect("模板：每个场景一开始就把镜头对准设计画面；布局不用放大后的画布尺寸",
       all("designCamera(this)" in text for name, text in scene_src.items() if name != "Boot.js")
       and not any("this.scale.width" in text or "this.scale.height" in text for text in scene_src.values()), sorted(scene_src))
texts = [part for part in ui_src.split(";") if "add.text(" in part]
expect("模板：文字都按倍率出图（setResolution），小字才不糊",
       len(texts) >= 3 and all("setResolution(RENDER_SCALE)" in t for t in texts), texts)
expect("模板：界面层里套了一层按倍率放大的容器，放进去的元素照旧按设计分辨率摆放",
       "setScale(RENDER_SCALE)" in ui_src and "scene.hudInner" in ui_src)
play_src = scene_src.get("Play.js", "")
first, gate = play_src.find("item.setInteractive()"), play_src.find("this.busy = false")
expect("模板：选项一摆出来就登记成可点的，登记在\"可以点了\"之前（最快的那一下不落空）",
       0 < first < gate and "item.on('pointerdown'" in play_src and "if (this.busy) return" in play_src, play_src[:900])
sys.argv = ["new_game.py", str(game), "--lang", "zh-Hans", "--size", "1280x720"]
code, text = quiet(new.main)
expect("new_game：已经有 index.html 就拒绝覆盖", code == 1 and "拒绝" in text, text)
code, text, _ = scaffold("bad", "--lang", "en", "--size", "12x")
expect("new_game：尺寸不对时退出码 2", code == 2)
code, text, _ = scaffold("nolang", "--size", "1280x720")
expect("new_game：不给主语言就退出码 2（模板不替你猜语言）", code == 2, text)
code, text, _ = scaffold("nosize", "--lang", "en")
expect("new_game：画幅没定就退出码 2，并说明怎么给", code == 2 and "画幅没定" in text and "--video" in text, text)
code, text, _ = scaffold("badlang", "--lang", "english!")
expect("new_game：语言代码写得不像语言代码时退出码 2", code == 2, text)
code, text, content = scaffold("ja-game", "--lang", "ja", "--size", "1280x720")
expect("new_game：模板没有的语言，示例文案先用英文占位，默认语言仍是给的那个",
       code == 0 and content.get("defaultLanguage") == "ja" and content.get("languages") == ["ja"]
       and (content.get("strings") or {}).get("ja", {}).get("start") == "Start"
       and (content.get("title") or {}).get("ja") == "Demo: Find the Star", (text, content))
expect("new_game：画幅跟视频的比例走，接近 16:9、9:16 的才取整到标准尺寸",
       new.suggest_size(1280, 592) == (1280, 592) and new.suggest_size(592, 1280) == (592, 1280)
       and new.suggest_size(1920, 1080) == (1280, 720) and new.suggest_size(1080, 1920) == (720, 1280)
       and new.suggest_size(2560, 1080) == (1280, 540) and new.suggest_size(1001, 749) == (1280, 958),
       [new.suggest_size(*s) for s in ((1280, 592), (592, 1280), (1920, 1080), (1080, 1920), (2560, 1080), (1001, 749))])

sizes = {}
for name in ("tap", "correct", "wrong", "win"):
    path = game / "assets" / "audio" / "sfx" / (name + ".wav")
    with wave.open(str(path)) as w:
        ok = w.getnframes() > 0 and w.getframerate() == 44100 and w.getnchannels() == 1
    sizes[name] = path.stat().st_size
    expect("new_game：占位音效 %s 是能读的单声道 WAV" % name, ok)
expect("new_game：占位音效都很小", max(sizes.values()) < 200000, sizes)

if TOOLS:
    ffmpeg, ffprobe = TOOLS
    clip = WORK / "ref.mp4"
    turned = WORK / "turned.mp4"
    if run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=green:s=1280x592:d=1", "-pix_fmt", "yuv420p", str(clip)]) == 0 \
            and run([ffmpeg, "-v", "error", "-y", "-display_rotation", "90", "-i", str(clip), "-c", "copy", str(turned)]) == 0:
        expect("new_game：读视频显示时的宽高，带旋转标记的以显示为准",
               new.video_size(ffprobe, clip) == (1280, 592) and new.video_size(ffprobe, turned) == (592, 1280),
               (new.video_size(ffprobe, clip), new.video_size(ffprobe, turned)))
        folder = WORK / "video-game"
        sys.argv = ["new_game.py", str(folder), "--lang", "en", "--video", str(turned)]
        code, text = quiet(new.main)
        config = (folder / "src" / "config.js").read_text(encoding="utf-8") if code == 0 else ""
        expect("new_game：--video 按视频的宽高定画幅，语言是给的那个",
               code == 0 and "width: 592" in config and "height: 1280" in config and "跟视频 592x1280" in text
               and '"defaultLanguage": "en"' in (folder / "content.json").read_text(encoding="utf-8"), (text, config))
    else:
        skip("new_game 的 --video 用例", "ffmpeg 造不出测试视频")

    report, total, spoken = verify.verify(game, (ffprobe, ffmpeg))
    expect("verify_assets：干净的骨架没有问题，有待办", report.problems == [] and len(report.todos) == 3,
           (report.problems, report.todos, report.notes))
    expect("verify_assets：动态传参的台词/音频调用会给出提醒",
           any("动态传参" in n and "Play.js" in n for n in report.notes), report.notes)
    broken = WORK / "broken"
    shutil.copytree(str(game), str(broken))
    (broken / "assets" / "audio" / "sfx" / "wrong.wav").unlink()
    (broken / "assets" / "images").mkdir()
    (broken / "assets" / "images" / "orphan.png").write_bytes(b"x")
    (broken / "src" / "extra.js").write_text('import { nope } from "./gone.js";\nexport const u = "https://example.com/x.js";\n'
                                             '// https://in-comment.example\n'
                                             'export function f() { return say("no_such_line") + undefined.sfx("boom"); }\n', encoding="utf-8")
    m = json.loads((broken / "assets.json").read_text(encoding="utf-8"))
    m["images"]["ghost"] = {"file": "assets/images/ghost.png", "source": "api", "size": [256, 256], "transparent": True}
    (broken / "assets.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    c = json.loads((broken / "content.json").read_text(encoding="utf-8"))
    c["strings"]["zh-Hans"]["only_zh"] = "只有中文有"
    c["voice"] = "all"
    c.pop("defaultLanguage")
    (broken / "content.json").write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    report, total, spoken = verify.verify(broken, (ffprobe, ffmpeg))
    text = "\n".join(report.problems)
    wanted = ["wrong.wav", "gone.js", "example.com", "ghost.png", "only_zh", "no_such_line", "boom", "orphan.png", "没有音频",
              "defaultLanguage"]
    expect("verify_assets：缺文件、断 import、外链、缺图、键不一致、引用了没有的键、孤儿、没写默认语言都被抓到", all(w in text for w in wanted), text)
    expect("verify_assets：第三方库里的网址、注释里的网址都不算外链", "phaser.min.js" not in text and "in-comment.example" not in text, text)
    sys.argv = ["verify_assets.py", "--project", str(game)]
    code, text = quiet(verify.main)
    expect("verify_assets：骨架默认通过，--strict 才因待办失败", code == 0 and "PASS" in text, text)
    sys.argv = ["verify_assets.py", "--project", str(game), "--strict"]
    code, text = quiet(verify.main)
    expect("verify_assets：--strict 下退出码 1", code == 1 and "FAIL" in text, text)

    server = serve_mod.make_server(game, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        resp = urllib.request.urlopen("http://127.0.0.1:%d/index.html" % server.server_address[1], timeout=5)
        served = resp.read()
        expect("serve：发出的文件带 Cache-Control: no-store，改了代码刷新就是新的",
               resp.status == 200 and resp.headers.get("Cache-Control") == "no-store" and b"<html" in served.lower(),
               (resp.status, resp.headers.get("Cache-Control"), served[:80]))
    except OSError as e:
        expect("serve：发出的文件带 Cache-Control: no-store，改了代码刷新就是新的", False, e)
    finally:
        server.shutdown()
        server.server_close()
else:
    skip("verify_assets 用例", "找不到 ffmpeg 或 ffprobe")

# ---------------------------------------------------------------- play
PLAY_MODULES = {"argparse", "base64", "json", "os", "re", "shutil", "socket", "struct", "subprocess", "sys", "tempfile",
                "threading", "time", "urllib", "pathlib", "serve"}
play_tree = ast.parse((HERE / "play.py").read_text(encoding="utf-8"))
imported = {a.name.split(".")[0] for node in ast.walk(play_tree) if isinstance(node, ast.Import) for a in node.names}
imported |= {node.module.split(".")[0] for node in ast.walk(play_tree) if isinstance(node, ast.ImportFrom) and node.module}
expect("play：只用标准库（外加同目录的 serve）", imported <= PLAY_MODULES, sorted(imported - PLAY_MODULES))
expect("play：文件名里的非法字符会被换掉，空名字有兜底", play_mod.safe_name('a/b:c*?"<>|') == "a_b_c_" and play_mod.safe_name("  . ") == "shot",
       (play_mod.safe_name('a/b:c*?"<>|'), play_mod.safe_name("  . ")))
for name in ("find_browser", "safe_name", "make_sheet", "free_port"):
    expect("play：有 %s" % name, callable(getattr(play_mod, name, None)))

class FakeSession(object):
    """给 do_step 用的假会话：记下调用，条件按 result 回。"""

    def __init__(self, result=True):
        self.calls, self.n, self.stopped, self.result = [], 0, False, result

    def wait_until(self, js, timeout):
        self.calls.append(("wait", js, timeout))
        return True

    def run(self, js):
        self.calls.append(("run", js))
        return self.result

    def say(self, text):
        self.calls.append(("say", text))

    def shot(self, name, quarter=False):
        self.calls.append(("shot", name, quarter))
        return name

    def fail_and_stop(self, text):
        self.calls.append(("fail", text))
        self.stopped = True
        return ""


flat, nested = FakeSession(), FakeSession()
play_mod.do_step(flat, "", "until", {"until": "a()", "timeout": 123, "optional": True})
play_mod.do_step(nested, "", "until", {"until": {"js": "b()", "timeout": 456}})
expect("play：until 的两种写法都认（平铺写的 timeout 不会被丢掉）", ("wait", "a()", 123) in flat.calls and ("wait", "b()", 456) in nested.calls,
       (flat.calls, nested.calls))
expect("play：until、loop 的条件给错了会被拦下，不会当成\"条件成立\"悄悄放过",
       raises(play_mod.CDPError, lambda: play_mod.do_step(FakeSession(), "", "until", {"until": {"timeout": 5}}))
       and raises(play_mod.CDPError, lambda: play_mod.do_step(FakeSession(), "", "until", {"until": 7}))
       and raises(play_mod.CDPError, lambda: play_mod.do_step(FakeSession(), "", "loop", {"loop": {"until": {"timeout": 5}, "do": []}})))
looping = FakeSession(result=False)
play_mod.do_step(looping, "", "loop", {"loop": {"until": {"js": "x()"}, "do": [{"log": "再来"}], "max": 2}})
expect("play：loop 的条件写成对象也行；做满 max 轮会停下",
       looping.stopped and [c for c in looping.calls if c == ("run", "x()")] == [("run", "x()")] * 2
       and sum(1 for c in looping.calls if c[0] == "say" and c[1].endswith("再来")) == 2, looping.calls)
shoty = FakeSession()
play_mod.do_step(shoty, "", "shot", {"shot": "开始画面", "quarter": True})
expect("play：shot 的平铺写法认 quarter；写错的选项、并在一起的两步都直接报错，不被悄悄忽略",
       ("shot", "开始画面", True) in shoty.calls
       and raises(play_mod.CDPError, lambda: play_mod.run_steps(FakeSession(), [{"shot": "x", "quater": True}]))
       and raises(play_mod.CDPError, lambda: play_mod.run_steps(FakeSession(), [{"wait": 5, "until": "x()"}])), shoty.calls)


class TapSession(FakeSession):
    def tap_obj(self, spec, label=""):
        self.calls.append(("tap_obj", dict(spec)))
        return "点了"


tappy = TapSession()
play_mod.run_steps(tappy, [{"tapObj": {"scene": "Play", "find": "s.x"}, "hold": 1100}])
play_mod.run_steps(tappy, [{"tapObj": {"scene": "Play", "find": "s.y", "hold": 900}}])
expect("play：tapObj 的长按（hold）写在这一步的上层、写在对象里都认；别的没实现的选项照旧报错",
       [c[1].get("hold") for c in tappy.calls if c[0] == "tap_obj"] == [1100, 900]
       and raises(play_mod.CDPError, lambda: play_mod.run_steps(FakeSession(), [{"tapObj": {"scene": "Play", "find": "s.x"}, "holdd": 1100}])),
       tappy.calls[-3:])
title = {"type": "Text", "design": [620, 86, 661, 128], "interactive": False, "full": False}
expect("play：list 标得出伸出画面的、贴边的文字；装饰用的不标",
       play_mod.edge_flag(title, 1280, 586) == "  ⚠ 伸出了画面"
       and play_mod.edge_flag(dict(title, design=[10, 300, 100, 40]), 1280, 586) == "  ⚠ 离边不到 24 像素"
       and play_mod.edge_flag(dict(title, type="Container", design=[121, 10, 543, 195], interactive=True), 1280, 586) == ""
       and play_mod.edge_flag(dict(title, design=[200, 200, 100, 40]), 1280, 586) == "",
       [play_mod.edge_flag(d, 1280, 586) for d in (title, dict(title, design=[10, 300, 100, 40]),
                                                    dict(title, type="Container", design=[121, 10, 543, 195], interactive=True))])
(WORK / "names").mkdir()
(WORK / "names" / "a.png").write_bytes(b"x")
expect("play：证据重名时往后加号，不覆盖", play_mod.fresh_name(WORK / "names", "a", ".png") == "a-2.png"
       and play_mod.fresh_name(WORK / "names", "b", ".png") == "b.png")

browser = play_mod.find_browser(None)
if browser:
    first = [{"shot": "开始画面", "quarter": True}, {"list": "Start"}, {"tapObj": {"scene": "Start", "find": "s.hudInner.list[0]"}}]
    second = [{"until": "__play.active('Play')", "timeout": 20000}, {"check": "进了对局", "is": "__play.active('Play')"}]
    out = WORK / "play-shots"
    tmp_root = Path(tempfile.gettempdir())
    before = set(tmp_root.glob("v2p-play-*"))             # 别的 play.py 可能正在跑：只管这次新产生的

    def run_play(step_texts):
        cmd = [sys.executable, str(HERE / "play.py"), "--project", str(game), "--out", str(out), "--size", "800x450", "--max-run", "120"]
        for item in step_texts:
            cmd += ["--steps", item]
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)

    try:
        proc = run_play([json.dumps(first + second)])
        text = proc.stdout.decode("utf-8", "replace")
        result = json.loads((out / "play-result.json").read_text(encoding="utf-8")) if (out / "play-result.json").is_file() else {}
        expect("play：起无头浏览器把骨架点进对局——点得中、游戏收下、检查通过、退出码 0",
               proc.returncode == 0 and "游戏收下了" in text and result.get("ok") is True and "PASS" in text and "1/1 通过" in text, text[-1200:])
        expect("play：证据留下了（截图和结果文件）", bool(result.get("shots")) and any(str(p).endswith(".png") for p in result.get("shots", [])),
               result.get("shots"))
        expect("play：报告里没有报错、没有加载失败、没有外部地址",
               not result.get("errors") and not result.get("failedRequests") and not result.get("externalHosts"), result)
        again = run_play([json.dumps(first), json.dumps(second)])
        text2 = again.stdout.decode("utf-8", "replace")
        latest = json.loads((out / "play-result.json").read_text(encoding="utf-8")) if (out / "play-result.json").is_file() else {}
        older = out / "play-result-1.json"
        expect("play：--steps 可以给几个、按顺序接起来；证据不覆盖——截图加 -2，上一次的结果留成 play-result-1.json",
               again.returncode == 0 and latest.get("ok") is True and "1/1 通过" in text2 and (out / "开始画面.png").is_file()
               and (out / "开始画面-2.png").is_file() and (out / "开始画面-2@四分之一.png").is_file() and older.is_file()
               and json.loads(older.read_text(encoding="utf-8")).get("shots") != latest.get("shots"),
               (text2[-900:], sorted(p.name for p in out.glob("*"))))
        bad = run_play([json.dumps([
            {"eval": "var s = __play.scene('Start'); s.add.image(200, 200, 'no-such-texture'); '加了'"},   # 明确加在开始画面上：别看当时哪个场景在前台
            {"shot": "有黑块"}])])
        text3 = bad.stdout.decode("utf-8", "replace")
        latest3 = json.loads((out / "play-result.json").read_text(encoding="utf-8")) if (out / "play-result.json").is_file() else {}
        expect("play：画面上有东西用了不存在的贴图（黑块）——截图时报 ⚠、记进结果、这一次算没通过",
               bad.returncode == 1 and "用了不存在的贴图" in text3 and any("Image" in k for k in latest3.get("missingTextures") or {}),
               (text3[-700:], latest3.get("missingTextures")))
        # 点击区和画面对不上：一张 400 的贴图缩到 0.5，点击区却按贴图像素的左上角 100×100 写（换过贴图的游戏里就是这么个样子）
        off = run_play([json.dumps([
            {"eval": "var s = __play.scene('Start'); var t = s.textures.createCanvas('selftest-wide', 400, 400); t.context.fillStyle = '#ff8800';"
                     " t.context.fillRect(0, 0, 400, 400); t.refresh(); var img = s.add.image(500, 300, 'selftest-wide').setScale(0.5);"
                     " img.setInteractive(new Phaser.Geom.Rectangle(0, 0, 100, 100), Phaser.Geom.Rectangle.Contains); window.__selftestImg = img; '加了'"},
            {"list": "Start"},
            {"tapObj": {"scene": "Start", "find": "window.__selftestImg"}},
            {"shot": "点击区对不上"}])])
        text4 = off.stdout.decode("utf-8", "replace")
        latest4 = json.loads((out / "play-result.json").read_text(encoding="utf-8")) if (out / "play-result.json").is_file() else {}
        expect("play：点击区和画面对不上（正中间点不中、只点得中一小块）——list 标 ⚠、tapObj 报 ⚠、记进结果的 hitMismatches",
               off.returncode == 0 and text4.count("正中间点不中") >= 2 and any("Image" in k for k in latest4.get("hitMismatches") or {}),
               (text4[-1200:], latest4.get("hitMismatches")))
        sess = WORK / "session"

        def run_session(*extra):
            cmd = [sys.executable, str(HERE / "play.py"), "--session", str(sess)] + list(extra)
            return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)

        one = run_session("--project", str(game), "--size", "800x450", "--muted", "--steps",
                          json.dumps([{"shot": "会话开始"}, {"tapObj": {"scene": "Start", "find": "s.hudInner.list[0]"}}]))
        two = run_session("--steps", json.dumps([{"until": "__play.active('Play')", "timeout": 20000},
                                                 {"check": "会话接着上一回往下走", "is": "__play.active('Play')"}]))
        end = run_session("--end")
        for _ in range(100):                                   # 后台收摊、清临时目录、写结果文件要一两秒
            if ((sess / "closed").is_file() and (sess / "shots" / "play-result.json").is_file()
                    and not (set(tmp_root.glob("v2p-play-*")) - before)):
                break
            time.sleep(0.1)
        t1, t2 = one.stdout.decode("utf-8", "replace"), two.stdout.decode("utf-8", "replace")
        r4 = json.loads((sess / "shots" / "play-result.json").read_text(encoding="utf-8")) if (sess / "shots" / "play-result.json").is_file() else {}
        expect("play：会话模式（边看边点）——第一次调用起后台并点进对局，第二次不刷新、接着上一回；--end 收摊、写结果、不留临时目录",
               one.returncode == 0 and "游戏收下了" in t1 and two.returncode == 0 and "PASS" in t2 and "1/1 通过" in t2
               and end.returncode == 0 and (sess / "closed").is_file() and r4.get("ok") is True and (sess / "shots" / "会话开始.png").is_file(),
               (t1[-500:], t2[-500:], end.stdout.decode("utf-8", "replace")[-300:], sorted(p.name for p in sess.glob("*"))))
    except subprocess.TimeoutExpired as e:
        expect("play：起无头浏览器把骨架点进对局——点得中、游戏收下、检查通过、退出码 0", False, "超过 240 秒没结束：%r" % (e,))
    left = sorted(str(p) for p in set(tmp_root.glob("v2p-play-*")) - before)
    expect("play：用完把浏览器的临时目录清掉了", not left, left[:3])
else:
    skip("play 的实机用例", "找不到 Chrome 或 Edge")

# ---------------------------------------------------------------- store
base = {"images": {"a": {"attempts": 1}}, "audio": {"lines": {"en": {"x": {"attempts": 1}}}}}
mine, disk = copy.deepcopy(base), copy.deepcopy(base)
mine["audio"]["lines"]["en"]["y"] = {"file": "y.mp3"}                       # 自己这一批新加的
disk["images"]["a"] = {"attempts": 2, "file": "a.png"}                      # 别的批次改的
disk["audio"]["lines"]["en"]["x"] = {"attempts": 2, "file": "x.mp3"}
merged = store_mod.merge(base, mine, disk)
expect("store：三方合并——自己改过的用自己的，没改过的用盘上的（别的批次写的）",
       merged["audio"]["lines"]["en"] == {"x": {"attempts": 2, "file": "x.mp3"}, "y": {"file": "y.mp3"}}
       and merged["images"]["a"] == {"attempts": 2, "file": "a.png"}, merged)
mine["images"]["a"] = {"attempts": 3}                                        # 两边都动了同一个条目：按字段合
same = store_mod.merge(base, mine, disk)["images"]["a"]
expect("store：两边动了同一个条目，自己改的字段用自己的，别人加的字段留着", same == {"attempts": 3, "file": "a.png"}, same)

folder = WORK / "store-game"
folder.mkdir()
path = folder / "assets.json"
book = store_mod.Manifest.load(path)
book.data["audio"] = {"lines": {"en": {"a": {"attempts": 1}}}}
held = book.data["audio"]["lines"]
book.save()
other = store_mod.Manifest.load(path)                                        # 另一批：开工时读到的是同一份
held["en"]["b"] = {"file": "b.mp3"}                                          # 攥着子字典改
other.data["audio"]["lines"]["en"]["a"] = {"attempts": 2, "file": "a.mp3"}
other.save()
book.save()
final = json.loads(path.read_text(encoding="utf-8"))
expect("store：两批前后写盘，谁的记录都没丢；攥着的子字典里也看得到别人写的",
       final["audio"]["lines"]["en"] == {"a": {"attempts": 2, "file": "a.mp3"}, "b": {"file": "b.mp3"}}
       and held["en"]["a"] == {"attempts": 2, "file": "a.mp3"} and book.data["audio"]["lines"] is held, final)
expect("store：写完不留临时文件和锁", sorted(p.name for p in folder.iterdir()) == ["assets.json"], sorted(p.name for p in folder.iterdir()))
path.write_text("{", encoding="utf-8")                                       # 写到一半被掐断留下的半个文件
expect("store：半个文件读不了会报出来；手里有全份的照常写回去",
       raises(ValueError, lambda: store_mod.Manifest.load(path)) and book.save()["audio"]["lines"]["en"]["b"] == {"file": "b.mp3"}
       and json.loads(path.read_text(encoding="utf-8"))["audio"]["lines"]["en"]["a"]["attempts"] == 2)

# ---------------------------------------------------------------- check_build
table = "| 环节 | 状态 | 要点 |\n|---|---|---|\n| 0 接单 | 完成 | x |\n| 3 骨架 | 进行中 | y |\n| 4 素材 | 未完成 | z |\n状态只有：未开始 / 进行中 / 完成\n"
expect("check_build：认得出进度表的环节状态（状态在哪一列都行，\"未完成\"不认成\"完成\"）",
       check_mod.parse_progress(table) == [("0 接单", "完成"), ("3 骨架", "进行中"), ("4 素材", "未完成")], check_mod.parse_progress(table))
mentioned = "见 `build/progress.md`、`build/play-result-{A,B1}.json`、`build/*-rec-*/`、`src/nope.js`、`assets.json`"
expect("check_build：表里点名的路径，磁盘上没有的才报；写成样式的（{A,B1}、*）不算",
       check_mod.missing_paths(mentioned, game) == ["src/nope.js"], check_mod.missing_paths(mentioned, game))
stale = game / "build" / "old.png"
stale.write_bytes(b"x")
os.utime(str(stale), (time.time() - 7200, time.time() - 7200))
report = "\n".join(check_mod.build_report(game))
expect("check_build：骨架的进度表读得出来（完成 1、进行中 1、未开始 5）",
       "完成 1" in report and "进行中 1（3 骨架）" in report and "未开始 5" in report, report)
expect("check_build：早于最后一次改动的证据单独数出来", "之前的 1 份" in report and "old.png" in report, report)
stale.unlink()
code, text = quiet(lambda: check_mod.main(["--project", str(WORK / "no-such-game")]))
expect("check_build：不是游戏目录时退出码 2", code == 2, text)

# ---------------------------------------------------------------- frames
FRAMES_MODULES = {"argparse", "json", "math", "operator", "os", "re", "shutil", "subprocess", "sys", "tempfile", "threading",
                  "pathlib"}
frames_tree = ast.parse((HERE / "frames.py").read_text(encoding="utf-8"))
imported = {a.name.split(".")[0] for node in ast.walk(frames_tree) if isinstance(node, ast.Import) for a in node.names}
imported |= {node.module.split(".")[0] for node in ast.walk(frames_tree) if isinstance(node, ast.ImportFrom) and node.module}
expect("frames：只用标准库", imported <= FRAMES_MODULES, sorted(imported - FRAMES_MODULES))
names = [frames_mod.time_name(t) for t in (25.6, 7.5, 125.04, 59.96, 0)]
expect("frames：秒数写成文件名里的时间，逢十进一", names == ["00m25s6", "00m07s5", "02m05s0", "01m00s0", "00m00s0"], names)
expect("frames：带旋转标记的视频以显示为准",
       frames_mod.display_size({"width": 220, "height": 480, "side_data_list": [{"rotation": -90}]}) == (480, 220, True)
       and frames_mod.display_size({"width": 1280, "height": 720}) == (1280, 720, False))
crop = frames_mod.parse_crop("230:150:400:101", 480, 220)
frac = frames_mod.parse_crop("0.5:0.5:0.25:0.25", 480, 220, frac=True)
expect("frames：裁剪框超出画面会被收回来，坐标取偶数；按比例写的换算成像素", crop == (230, 150, 250, 70) and frac == (240, 110, 120, 54),
       (crop, frac))
expect("frames：裁剪框写错了会被拒", raises(frames_mod.Usage, lambda: frames_mod.parse_crop("230:150", 480, 220))
       and raises(frames_mod.Usage, lambda: frames_mod.parse_crop("0:150:0:0", 480, 220)))
wide, tall, small = frames_mod.grid(1280, 720, (500, 300)), frames_mod.grid(720, 1280, (500, 300)), frames_mod.grid(480, 220, (500, 300))
expect("frames：横屏 3 列 5 行、竖屏 9 列 5 行，小视频不放大，整张图不超过 1560",
       wide == (3, 5, 500, 282) and tall == (9, 5, 168, 300) and small == (3, 6, 480, 220), (wide, tall, small))
box, tiny = frames_mod.grid(40, 40, (360, 220), fill=True), frames_mod.grid(2, 2, (360, 220), fill=True)
expect("frames：裁出来的小块放大，但最多 8 倍", box == (6, 6, 220, 220) and tiny[2:] == (16, 16), (box, tiny))

if TOOLS:
    ffmpeg, ffprobe = TOOLS
    clip = WORK / "frames-src.mp4"
    turned = WORK / "frames-turned.mp4"
    if run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=3:size=160x90:rate=10", "-pix_fmt", "yuv420p",
            str(clip)]) == 0 \
            and run([ffmpeg, "-v", "error", "-y", "-display_rotation", "90", "-i", str(clip), "-c", "copy", str(turned)]) == 0:
        out = WORK / "frames-out"
        code, text = quiet(lambda: frames_mod.main(["probe", str(turned)]))
        expect("frames：probe 读出时长和显示时的宽高（带旋转标记的以显示为准）",
               code == 0 and "3.00 秒" in text and "90×160" in text and "没有音轨" in text, text)
        code, text = quiet(lambda: frames_mod.main(["overview", str(clip), "--out", str(out)]))
        files = sorted(p.name for p in out.glob("sheet_*.jpg")) if out.is_dir() else []
        expect("frames：overview 拼出总览，文件名是时间范围，每一格是第几秒打出来",
               code == 0 and files == ["sheet_00m00s0-00m02s5_2fps.jpg"] and "0.0" in text and "2.5" in text, (text, files))
        code, text = quiet(lambda: frames_mod.main(["strip", str(clip), "--at", "1", "--dur", "1.5", "--fps", "10", "--crop",
                                                    "60:40:20:10", "--out", str(out)]))
        expect("frames：strip 裁出一块、每秒 10 帧，15 格拼成一张，名字带起止时间",
               code == 0 and (out / "strip_00m01s0-00m02s4_10fps.jpg").is_file() and "2.4" in text, text)
        code, text = quiet(lambda: frames_mod.main(["zoom", str(clip), "--at", "2.5", "0.5", "--crop", "40:40:10:10", "--tag", "icon",
                                                    "--out", str(out)]))
        names = sorted(p.name for p in out.glob("*.png")) if out.is_dir() else []
        expect("frames：zoom 每个时刻各出一张，另拼一张对比图",
               code == 0 and names == ["compare_00m00s5-00m02s5_10x10_icon.png", "zoom_00m00s5_10x10_icon.png", "zoom_00m02s5_10x10_icon.png"],
               (text, names))
        code, text = quiet(lambda: frames_mod.main(["zoom", str(clip), "--at", "2.5", "--grid", "--out", str(out)]))
        expect("frames：zoom --grid 画格子", code == 0 and (out / "zoom_00m02s5.png").is_file() and "细线每 20 像素" in text, text)
        code, text = quiet(lambda: frames_mod.main(["zoom", str(clip), "--at", "9"]))
        expect("frames：时刻超过视频时长时退出码 2，并说明", code == 2 and "用法" in text, text)
        code, text = quiet(lambda: frames_mod.main(["strip", str(clip), "--at", "1", "--cell", "5x5", "--out", str(out)]))
        expect("frames：格子大小写错了是用法错误（退出码 2），不是堆栈", code == 2 and "Traceback" not in text, text)
        loud = WORK / "frames-av.mp4"
        if run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=green:s=160x90:d=3:r=10", "-f", "lavfi",
                "-i", "sine=frequency=440:duration=1", "-filter_complex", "[1:a]apad=whole_dur=3[a]", "-map", "0:v", "-map", "[a]",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(loud)]) == 0:
            code, text = quiet(lambda: frames_mod.main(["volume", str(loud), "--win", "1"]))
            peaks = [float(p) for p in re.findall(r"峰值\s*(-?[\d.]+)", text)]
            expect("frames：volume 一段一段量响度，有声音的一段高出静音 20 dB 以上",
                   code == 0 and len(peaks) == 3 and peaks[0] - peaks[1] > 20, (text, peaks))
        else:
            skip("frames 的 volume 用例", "ffmpeg 造不出带音轨的测试视频")
        runs = frames_mod.motion_runs([(1.0, 10, 1, 1, False), (1.1, 50, 2, 2, False), (3.0, 20, 3, 3, True)], 0.15, 30.0)
        expect("frames：隔得近的两次变化并成一段，强度和位置取最大的那一下；隔得远的各算各的",
               len(runs) == 2 and runs[0]["start"] == 1.0 and runs[0]["end"] == 1.1 and runs[0]["peak"] == 50 and (runs[0]["x"], runs[0]["y"]) == (2, 2)
               and runs[1]["whole"] is True, runs)
        if loud.is_file():
            code, text = quiet(lambda: frames_mod.main(["motion", str(loud)]))
            expect("frames：motion 对静止的画面说没有变化，并且逐帧比过（30 帧）",
                   code == 0 and "没有变化" in text and "共 30 帧" in text, text)
        else:
            skip("frames 的 motion 静止画面用例", "ffmpeg 造不出测试视频")
        box = WORK / "frames-box.mp4"
        if run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=green:s=160x90:d=2:r=10", "-vf",
                "drawbox=x=20:y=20:w=20:h=20:color=red:t=fill:enable='between(t,1,1.3)'", "-pix_fmt", "yuv420p", str(box)]) == 0:
            code, text = quiet(lambda: frames_mod.main(["motion", str(box)]))
            times = re.findall(r"^\s+(\d+\.\d+)–", text, re.M)
            place = re.search(r"约 \((\d+),(\d+)\)", text)
            expect("frames：motion 找出一小块在第 1.0 秒出现、第 1.4 秒消失，位置报在那一块里",
                   code == 0 and times == ["1.000", "1.400"] and place and 20 <= int(place.group(1)) <= 40 and 20 <= int(place.group(2)) <= 40,
                   (text, times, place.group(0) if place else None))
            code, text = quiet(lambda: frames_mod.main(["motion", str(box), "--crop", "60:60:100:30"]))
            expect("frames：motion 盯着没变化的那一块，就说没有变化", code == 0 and "没有变化" in text, text)
            code, text = quiet(lambda: frames_mod.main(["motion", str(box), "--out", str(out)]))
            expect("frames：motion 给了 --out 会把表存成文字",
                   code == 0 and "存了一份文字" in text and (out / "motion_00m00s0-00m02s0.txt").is_file(), text)
        else:
            skip("frames 的 motion 定位用例", "ffmpeg 造不出测试视频")
    else:
        skip("frames 的抽帧用例", "ffmpeg 造不出测试视频")
else:
    skip("frames 的抽帧用例", "找不到 ffmpeg 或 ffprobe")

# ---------------------------------------------------------------- key
saved_home = (image.KEYS_FILE, audio.KEYS_FILE)
try:
    image.KEYS_FILE = audio.KEYS_FILE = WORK / "no-such-file.env"     # 用例不受本机真实 key 的影响
    expect("key：文件不存在时读不到", image.read_key("ARK_API_KEY") is None)
    (WORK / "home.env").write_text(
        "# 注释\nexport ARK_API_KEY=\"ark-test\"\n\nDASHSCOPE_API_KEY='sk-test'  # 行尾注释\n没有等号的行\n", encoding="utf-8")
    image.KEYS_FILE = audio.KEYS_FILE = WORK / "home.env"
    expect("key：从 ~/.video2phaser.env 读，认得注释、export、引号、行尾注释",
           image.read_key("ARK_API_KEY") == "ark-test" and audio.read_key("DASHSCOPE_API_KEY") == "sk-test")
    expect("key：文件里没有的名字读不到", image.read_key("NOPE") is None)
    if TOOLS:
        image.KEYS_FILE = WORK / "no-such-file.env"
        sys.argv = ["gen_image.py", "--project", str(game), "--id", "fox", "--prompt", "x", "--transparent"]
        code, text = quiet(image.main)
        expect("gen_image：文件里没有 key 时退出 2，并说明文件在哪、怎么写",
               code == 2 and "没有找到 ARK_API_KEY" in text and "ARK_API_KEY=" in text and "DASHSCOPE_API_KEY=" in text, text)
finally:
    image.KEYS_FILE, audio.KEYS_FILE = saved_home

shutil.rmtree(str(WORK), ignore_errors=True)
print("\n%d/%d 项通过，跳过 %d 项" % (sum(results), len(results), len(skipped)))
sys.exit(0 if all(results) else 1)
