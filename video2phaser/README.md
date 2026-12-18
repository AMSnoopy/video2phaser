# video2phaser · 视频转 Phaser 游戏 Skill

一个可安装到 AI 编程助手（WorkBuddy、Claude Code、ZCode 等）的 **Skill**：把一段游戏视频变成完整、可玩、离线可用的 Phaser 网页游戏，主要面向儿童和少年。以视频为蓝本，用户没说的一律跟视频，在这个基础上做得更好。

做完之后的事交给同一个仓库里的 **phaser-enhance**：你玩一遍、按待定点选好方向，它接着做优化、体检、整改、送审。

> **给 AI Agent 的话**：如果你是被用户要求安装的 AI 助手，请把仓库里的 `video2phaser/`、`video2phaser-remix/` 和 `phaser-enhance/` 三个文件夹并排复制到技能目录。先读 [SKILL.md](SKILL.md)。

## 安装与更新

- **方式 A（推荐）**：把 `https://github.com/AMSnoopy/video2phaser` 发给 AI 助手，说"帮我安装（或更新到最新版）这几个 skill"。
- **方式 B（手动）**：复制 `video2phaser/`、`video2phaser-remix/`、`phaser-enhance/` 到技能目录（如 `~/.agents/skills/` 或 `~/.claude/skills/`），目录名不变，覆盖即更新。更新后新开会话。

```bash
git clone https://github.com/AMSnoopy/video2phaser.git
mkdir -p ~/.agents/skills
cp -rf video2phaser/video2phaser video2phaser/video2phaser-remix video2phaser/phaser-enhance ~/.agents/skills/
```

打开已安装目录 `SKILL.md` 标题下方的版本号即可确认当前版本。

## 使用

把视频发给 AI 并说明意图（只发视频不说意图时默认复刻）：

> 这是一个小游戏的录屏：`sample.mp4`。照着它做一个 Phaser 游戏，要比原来的更好。

AI 会自主完成六个环节：`拆解 → 立意 → 骨架 → 素材 → 打磨 → 验收`，交付可离线运行的游戏项目和报告：

```text
<game-name>/
├── index.html          # 本地服务器打开即可玩
├── lib/phaser.min.js   # 本地 Phaser（离线可用）
├── content.json        # 台词和关卡，按语言作键
├── assets.json         # 素材清单与来源记录
├── src/                # 可继续编辑的 Phaser 源码
├── assets/             # 图片、语音、音效、音乐
└── build/              # 拆解、立意、进度、验收证据与报告
```

报告末尾会留下只有人玩过才能判断的**待定点**（带 A/B/C 方向与取舍）。玩完回一句话交给 `phaser-enhance`：

> 这是 video2phaser 做好的游戏：`<game-name>`。我的选择：1A 2B 3 保持。另外我玩下来觉得：…。剩下的交给 phaser-enhance。

## 核心设计原则

1. **先跟视频，再比视频好**：语言、画幅、画风、受众、镜头与核心体验先跟视频；"更好"按"做到位 → 改毛病 → 补结构 → 再增强"推进，不盲目堆内容。
2. **面向儿童和少年，按年龄分层**：安全、离线、清晰易上手是通用底线；3–8 岁低龄幼儿与平台送审的细化数值预算（音量、字数、触控尺寸、禁计时等）按需启用，不硬套到大童/少年或节奏挑战类玩法上。
3. **只管结果，不限制模型**：环节顺序可调，工具可换，模板可推翻；宿主自带更强的视频理解、生图、生音或浏览器能力时可直接替代内置脚本。
4. **不固化单一游戏教训**：skill 只沉淀跨题材成立的通用标准与引擎级坑，避免把某一款游戏的具体问题变成所有游戏的包袱。
5. **先玩法后皮、素材有据、诚实验证**：核心循环跑通再换美术并打磨；三档汇报（已验证 / 推断未验证 / 未解决），留证可追溯。

## 依赖

- 能读写文件、执行命令、看图并在浏览器里真实试玩的 AI 助手。宿主无浏览器工具时，内置 `scripts/play.py` 可用本机 Chrome/Edge 启动无头浏览器代劳。
- 脚本仅依赖 Python 3.8+ 标准库；抽帧、转码、对账、按视频算画幅会调用 `ffmpeg` 和 `ffprobe`。
- 使用内置生图/生音脚本需要火山方舟和阿里云百炼的 key，放在 `~/.video2phaser.env`（`ARK_API_KEY=…`、`DASHSCOPE_API_KEY=…`），也可支持 `--model` / 环境变量覆盖或改用宿主自有生成能力。**不要把 key 放进 skill 目录或仓库。**

## 目录结构

```text
video2phaser/
├── SKILL.md               # 入口：原则、六环节总纲、失败条件、脚本速查
├── references/
│   ├── workflow.md        # 六环节的目的、产出格式、出口条件与验收剧本
│   ├── quality.md         # 五项检查 + 通用底线 + 低龄/送审档（按需）+ 交棒
│   ├── assets.md          # 素材分工、锚点、提示词思路与验收
│   └── pitfalls.md        # 通用技术与引擎级踩坑（接口、ffmpeg、素材、Phaser、试玩）
├── scripts/               # 可选工具：frames / new_game / gen_image / gen_audio / verify_assets / serve / play / check_build / store / selftest
└── assets/                # phaser.min.js、许可文件与默认游戏骨架 template/
```

## 三个 skill 的接力

| skill | 管什么 | 标准 |
|---|---|---|
| **video2phaser** | 视频 → Phaser 游戏（复刻、做同款） | 先跟视频，再比视频好 |
| video2phaser-remix | 视频 → 全新的 Phaser 游戏（改编） | 取精华，重新设计，比原作更好 |
| phaser-enhance | 做完之后：优化、体检、整改、送审 | 优化手册 +（低龄/送审时）67 条规则 + 证据 |

## 许可

Skill 文档与脚本：[MIT License](LICENSE)。随分发的 `phaser.min.js` 遵循 [Phaser 的 MIT 许可](assets/PHASER-LICENSE.md)。
