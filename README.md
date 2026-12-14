# 视频 → Phaser 游戏（复刻或改编）→ 更好 → 可送审

三个可安装到 AI 编程助手（WorkBuddy、Claude Code、ZCode 等）的 **Skill**，接力使用，要一起装。

```
一段游戏视频 ──┬─▶ video2phaser（复刻）        ─┐
               └─▶ video2phaser-remix（改编）  ─┴▶ 完整可玩的游戏 + 交付报告（末尾有待定点）
                                                        │
                                                 你玩一遍，一句话选方向
                                                        │
                              ┌─────────────────────────▼─────────────────────────┐
                              │ phaser-enhance：优化 → 体检 → 整改 → 送审        │
                              └───────────────────────────────────────────────────┘
```

> **给 AI Agent 的话**：本仓库里有三个文件夹，各是一个 skill。请把 `video2phaser/`、`video2phaser-remix/`、`phaser-enhance/` 三个文件夹分别复制到你所在工具的技能目录（见下方「安装」），不要复制仓库根目录本身。三个要并排放着：video2phaser-remix 用 video2phaser 的脚本和模板，phaser-enhance 接在两个生成 skill 后面。

## 它们合起来做什么

1. **video2phaser**（复刻）：把一段游戏视频变成完整、可玩、离线可用的 Phaser 网页游戏。用户没说的一律跟视频（语言、画幅、画风、出彩的动作和镜头），在这个基础上做得更好。两个 skill 都要求容易上手：易玩不是简单，是第一次玩的人不用人教、关着声音也知道该做什么，提示指的东西点下去就有反应——交付前由一个不知情的试玩员做"静音冷启动"。
2. **video2phaser-remix**（改编）：同一条流水线，只有一条原则不同。不模仿原作的画面、人物、界面和玩法，取它的精华（教孩子什么、怎么教、为什么好玩）重新设计成一个明显不一样的新游戏，并且比原作更好。做到"看得出是同一股劲儿，看不出是同一个游戏"。动手写代码之前，新游戏的全部逻辑、童趣和界面先写进方案。
3. **你玩一遍**：按报告末尾的待定点选方向，写下自己的感受。
4. **phaser-enhance**：按你的选择和感受一条一条优化（每条都有改前改后的对照），再按 67 条儿童游戏质量规则体检、整改、留证据，需要的话一直做到能送审。

做游戏用哪一个：要照着视频做同款，用 video2phaser；要借鉴、改编、做一个不一样的新游戏，用 video2phaser-remix。只丢一个视频、不说意图的，AI 默认按复刻。

三个 skill 都只给目标、验收标准、工具和经验，不绑做法：模型越强，越能把游戏做得越好；skill 里也写了让模型反过来改进 skill 的通道。

## 安装

### 方式 A：把仓库链接发给你的 AI 助手（推荐）

对 WorkBuddy / ZCode / Claude Code 说：

> 帮我安装这几个 skill：https://github.com/AMSnoopy/video2phaser

### 方式 B：手动安装

把 `video2phaser/`、`video2phaser-remix/`、`phaser-enhance/` 三个文件夹复制到技能目录，并排放着（每个文件夹里直接是 `SKILL.md`）：

| 工具 | 技能目录 |
|---|---|
| ZCode / 通用（用户级） | `~/.agents/skills/<skill 名>/` |
| ZCode（项目级） | `<项目>/.agents/skills/<skill 名>/` |
| Claude Code | `~/.claude/skills/<skill 名>/` |
| WorkBuddy | 在对话里发仓库链接，WorkBuddy 自行安装 |

命令行：

```bash
git clone https://github.com/AMSnoopy/video2phaser.git
mkdir -p ~/.agents/skills
cp -r video2phaser/video2phaser video2phaser/video2phaser-remix video2phaser/phaser-enhance ~/.agents/skills/
```

下载 ZIP 的话，解压后的文件夹叫 `video2phaser-main/`，里面就是这三个子文件夹。安装后新开会话即可触发。

装好后可以各跑一次自测，确认脚本能动、三个 skill 互相找得到：`video2phaser/scripts/selftest.py`、`video2phaser-remix/scripts/selftest.py`、`phaser-enhance/scripts/selftest.py`。

### 更新

对装了旧版本的 AI 助手说：

> 帮我更新这几个 skill 到最新版：https://github.com/AMSnoopy/video2phaser

更新就是用仓库里的新内容覆盖技能目录里的同名文件夹，目录名不变。更新后开一个新会话。版本号在各 skill 的 `SKILL.md` 开头。

## 怎么用

**第一步，做游戏**。把视频发给 AI，说明要复刻还是改编：

> 这是一个小游戏的录屏：`翻牌配对.mp4`。照着它做一个 Phaser 游戏，要比原来的更好。

> 这是一个小游戏的录屏：`count-fish.mp4`。借鉴它，做成一个不一样的新游戏，不要和原作太像。

**第二步，玩一遍，回一句话**（报告末尾附着这句话的模板）：

> 这是 video2phaser 做好的游戏：`match-pairs`。我的选择：1A 2B 3 保持。另外我玩下来觉得：…。剩下的交给 phaser-enhance。

改编来的游戏，开头换成"这是 video2phaser-remix 做好的游戏"，其余一样。

**第三步，等结果**。也可以只要其中一段，直接说："帮我体检这个游戏""把它改到达标""只优化，不送审"。

## 依赖

- AI 助手要能读写文件、执行命令、看图（拆视频的抽帧用 video2phaser 的 `frames.py`，拼好的图每一格是第几秒它打出来），并在浏览器里真实试玩（宿主做不到的，video2phaser 的 `play.py` 能用本机的 Chrome 或 Edge 起无头浏览器代劳：真实点击、截图、连拍、量反馈延迟）。
- 脚本只用 Python 3.8+ 标准库。video2phaser 转码、对账、按视频算画幅时会调用 `ffmpeg` 和 `ffprobe`。
- video2phaser-remix 需要 video2phaser（v1.7 或更高）并排安装。
- 生成图片、语音、音乐需要火山方舟和阿里云百炼的 key，放在主目录的 `~/.video2phaser.env` 里，一行一个；也可以直接发给 AI，由它写进去。skill 里不带任何 key，不要把 key 放进技能目录或提交进仓库。

## 三个 skill 各是什么

| 文件夹 | 管什么 | 标准 | 详细说明 |
|---|---|---|---|
| `video2phaser/` | 视频 → Phaser 游戏（复刻）：拆解、立意、骨架、素材、打磨、验收 | 先跟视频，再比视频好 | [video2phaser/README.md](video2phaser/README.md) |
| `video2phaser-remix/` | 视频 → 全新的 Phaser 游戏（改编）：拆解、取精华、改编、骨架、素材、打磨、验收 | 取精华，重新设计，比原作更好 | [video2phaser-remix/README.md](video2phaser-remix/README.md) |
| `phaser-enhance/` | 做完之后：优化、67 条规则的体检、整改、证据台账、送审 | 优化手册 + 67 条规则 + 证据 | [phaser-enhance/README.md](phaser-enhance/README.md) |

适用范围：2D、单屏的休闲、教育、益智小游戏。明显超出这个范围的视频（3D、多场景大世界、真人实拍、复杂物理、联网对战），video2phaser 会取最核心的一个机制做同主题的简化原型，并在报告里写明；video2phaser-remix 不受原作形式的限制，取它的精华做成 2D 单屏承载得了的玩法。做不了都会直说。

## 来源与许可

方法论来自"给 AI 目标、验收标准和工具，不限制做法"的一线实践。

三个 skill 的文档与脚本都是 [MIT License](LICENSE)。随 video2phaser 分发的 `phaser.min.js` 遵循 Phaser 的 MIT 许可。phaser-enhance 里的 67 条规则来自 Game Enhancement Prep（GEP-001）工具包的共用规则，版权归其所有方。
