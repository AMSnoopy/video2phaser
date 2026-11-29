#!/usr/bin/env python3
# coding: utf-8
"""scripts/ 的自测：不联网，在临时目录里造素材、搭骨架，检查每个脚本的内部逻辑和退出码。

改过 scripts/ 里任何脚本之后运行：
  python scripts/selftest.py
exit 0 = 全部通过。会用系统里的 ffmpeg、ffprobe 做转码和对账的用例；没有它们时相关用例会跳过并说明。
只依赖 Python 标准库，不读写任何真实的游戏目录。
"""
import contextlib
import io
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path

sys.dont_write_bytecode = True                               # 不在 skill 目录里留 __pycache__
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gen_audio as audio         # noqa: E402
import gen_image as image         # noqa: E402
import new_game as new            # noqa: E402
import serve as serve_mod         # noqa: E402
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


game = WORK / "scaffold-game"
code, text, content = scaffold("scaffold-game", "--lang", "zh-Hans", "--also", "en", "--size", "1280x720")
config = (game / "src" / "config.js").read_text(encoding="utf-8") if code == 0 else ""
expect("new_game：搭出骨架（页面、Phaser、进度文件、写好的分辨率）", code == 0 and (game / "index.html").is_file()
       and (game / "lib" / "phaser.min.js").is_file() and (game / "build" / "progress.md").is_file() and "width: 1280" in config, text)
expect("new_game：给的主语言写成 defaultLanguage，排在 languages 第一位",
       content.get("defaultLanguage") == "zh-Hans" and content.get("languages") == ["zh-Hans", "en"]
       and "主语言 zh-Hans" in (game / "build" / "progress.md").read_text(encoding="utf-8"), content)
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
