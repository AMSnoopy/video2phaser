# video2phaser + kids-game-standard：视频 → Phaser 游戏 → 更好 → 可送审

两个可安装到 AI 编程助手（WorkBuddy、Claude Code、ZCode 等）的 **Skill**，接力使用，要一起装。

```
一段游戏视频 ──▶ video2phaser ──▶ 完整可玩的游戏 + 交付报告（末尾有待定点）
                                          │
                                   你玩一遍，一句话选方向
                                          │
                   ┌──────────────────────▼──────────────────────┐
                   │ kids-game-standard：优化 → 体检 → 整改 → 送审 │
                   └─────────────────────────────────────────────┘
```

> **给 AI Agent 的话**：本仓库里有两个文件夹，各是一个 skill。请把 `video2phaser/` 和 `kids-game-standard/` 两个文件夹分别复制到你所在工具的技能目录（见下方「安装」），不要复制仓库根目录本身。

## 它们合起来做什么

1. **video2phaser**：把一段游戏视频变成完整、可玩、离线可用的 Phaser 网页游戏。用户没说的一律跟视频（语言、画幅、画风、出彩的动作和镜头），在这个基础上做得更好。交付报告末尾有"留给你的待定点"：最多 5 个只有人玩过才能判断的取舍，每个带 A/B/C 几个方向。
2. **你玩一遍**：按待定点选方向，写下自己的感受。
3. **kids-game-standard**：按你的选择和感受一条一条优化（每条都有改前改后的对照），再按 67 条儿童游戏质量规则体检、整改、留证据，需要的话一直做到能送审。

两个 skill 都只给目标、验收标准、工具和经验，不绑做法：模型越强，越能把游戏做得越好；skill 里也写了让模型反过来改进 skill 的通道。

## 安装

### 方式 A：把仓库链接发给你的 AI 助手（推荐）

对 WorkBuddy / ZCode / Claude Code 说：

> 帮我安装这两个 skill：https://github.com/AMSnoopy/video2phaser

### 方式 B：手动安装

把 `video2phaser/` 和 `kids-game-standard/` 两个文件夹复制到技能目录（每个文件夹里直接是 `SKILL.md`）：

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
cp -r video2phaser/video2phaser video2phaser/kids-game-standard ~/.agents/skills/
```

下载 ZIP 的话，解压后的文件夹叫 `video2phaser-main/`，里面就是这两个子文件夹。安装后新开会话即可触发。

### 更新

对装了旧版本的 AI 助手说：

> 帮我更新这两个 skill 到最新版：https://github.com/AMSnoopy/video2phaser

更新就是用仓库里的新内容覆盖技能目录里的同名文件夹，目录名不变。更新后开一个新会话。版本号在各 skill 的 `SKILL.md` 开头。

## 怎么用

**第一步，做游戏**。把视频发给 AI：

> 这是一个小游戏的录屏：`翻牌配对.mp4`。照着它做一个 Phaser 游戏，要比原来的更好。

**第二步，玩一遍，回一句话**（报告末尾附着这句话的模板）：

> 这是 video2phaser 做好的游戏：`match-pairs`。我的选择：1A 2B 3 保持。另外我玩下来觉得：…。剩下的交给 kids-game-standard。

**第三步，等结果**。也可以只要其中一段，直接说："帮我体检这个游戏""把它改到达标""只优化，不送审"。

## 依赖

- AI 助手要能读写文件、执行命令、看图，并在浏览器里真实试玩。
- 脚本只用 Python 3.8+ 标准库。video2phaser 转码、对账、按视频算画幅时会调用 `ffmpeg` 和 `ffprobe`。
- 生成图片、语音、音乐需要火山方舟和阿里云百炼的 key，放在主目录的 `~/.video2phaser.env` 里，一行一个；也可以直接发给 AI，由它写进去。skill 里不带任何 key，不要把 key 放进技能目录或提交进仓库。

## 两个 skill 各是什么

| 文件夹 | 管什么 | 详细说明 |
|---|---|---|
| `video2phaser/` | 视频 → Phaser 游戏：拆解、立意、骨架、素材、打磨、验收 | [video2phaser/README.md](video2phaser/README.md) |
| `kids-game-standard/` | 做完之后：优化、67 条规则的体检、整改、证据台账、送审 | [kids-game-standard/README.md](kids-game-standard/README.md) |

适用范围：2D、单屏的休闲、教育、益智小游戏。明显超出这个范围的视频（3D、多场景大世界、真人实拍、复杂物理、联网对战），video2phaser 会取最核心的一个机制做同主题的简化原型，并在报告里写明；做不了会直说。

## 来源与许可

方法论来自"给 AI 目标、验收标准和工具，不限制做法"的一线实践。

两个 skill 的文档与脚本都是 [MIT License](LICENSE)。随 video2phaser 分发的 `phaser.min.js` 遵循 Phaser 的 MIT 许可。kids-game-standard 里的 67 条规则来自 Game Enhancement Prep（GEP-001）工具包的共用规则，版权归其所有方。
