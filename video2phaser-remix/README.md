# video2phaser-remix · 视频改编成全新的 Phaser 游戏

一个可安装到 AI 编程助手（WorkBuddy、Claude Code、ZCode 等）的 **Skill**：把一段游戏视频改编成一个**全新的**、完整可玩、离线可用的 Phaser 网页游戏，主要面向儿童和少年。

它不模仿原作的画面、人物、界面和玩法，而是提取原作的精华（教什么、怎么教、为什么好玩），重新设计成一个"看得出是同一股劲儿，看不出是同一个游戏"的新作品，并比原作更好。

> **给 AI Agent 的话**：本仓库里有三个并排安装的 skill：`video2phaser/`（复刻，共用脚本与模板）、`video2phaser-remix/`（改编，本文件夹）、`phaser-enhance/`（优化、体检、整改、送审）。请一并复制到技能目录，先读 [SKILL.md](SKILL.md)。

## 安装与更新

- **方式 A（推荐）**：把 `https://github.com/AMSnoopy/video2phaser` 发给 AI 助手，说"帮我安装（或更新到最新版）这几个 skill"。
- **方式 B（手动）**：将 `video2phaser/`、`video2phaser-remix/`、`phaser-enhance/` 并排复制到技能目录（如 `~/.agents/skills/` 或 `~/.claude/skills/`），覆盖即更新，之后新开会话。

安装后可运行 `python video2phaser-remix/scripts/selftest.py` 检查与 `video2phaser` 的引用是否完整。

## 使用

> 这是一个小游戏的录屏：`sample.mp4`。借鉴它，做成一个不一样的新游戏，不要和原作太像。

只丢视频、不说改编/原创意图时，AI 默认走 `video2phaser` 复刻。本 skill 会自主走完七个环节：

```text
接单 → 拆解（怎么运转 + 精华） → 改编（新方案 + 核心逻辑 + 趣味 + 界面） → 骨架 → 素材 → 打磨 → 验收
```

交付物与 `video2phaser` 同构，报告里多一张**精华对照表**和**像不像自评**，末尾保留只有人玩过才能判断的**待定点**。玩完后一句话交给 `phaser-enhance`：

> 这是 video2phaser-remix 做好的游戏：`<game-name>`。我的选择：1A 2B 3 保持。另外我玩下来觉得：…。剩下的交给 phaser-enhance。

## 核心原则

1. **取精华，换外壳**：精华是搬得走的机制与体验，外壳全部重新设计；既不做换皮，也不把精华改丢。
2. **每处改动说得出好在哪**："更好"不是"更多"，也不是"不一样"。
3. **面向儿童和少年，贴合受众**：好玩有趣、界面清晰好用是通用要求；3–8 岁低龄幼儿与平台送审的严格预算按需启用，不硬套到大童/少年或节奏挑战玩法上。
4. **不限制模型，不堆砌个案**：只定结果、标准和工具接口；不把某一次试玩事故或单一题材当成所有游戏的模板。
5. **素材全原创、离线可玩、诚实留证**：不用原作画面/声音或视频帧当参照；三档汇报，主观体验交给人判断。

## 目录结构

```text
video2phaser-remix/
├── SKILL.md               # 入口：原则、七环节总纲、失败条件、与 V2P 共用关系
├── references/
│   ├── remix.md           # 改编手册：什么是精华、怎么取、怎么改、像不像对照、改编常见坑
│   ├── workflow.md        # 七个环节：目的、产出格式骨架、跨题材短例、验收剧本与报告模板
│   ├── fun.md             # 趣味手册：让儿童和少年想玩、有正反馈、有新鲜感的设计标准
│   └── ui.md              # 界面手册：清晰、顺手、一致、适配年龄段的设计标准
├── scripts/
│   └── selftest.py        # 自测：检查引用完整性与 V2P 脚本协作
└── LICENSE
```

## 依赖

- 能读写文件、执行命令、看图并在浏览器试玩的 AI 助手。
- 默认与 `video2phaser` 并排安装以复用脚本和模板（也可使用宿主自有更强工具替代）。
- 使用内置生图/生音脚本时需在 `~/.video2phaser.env` 配置 `ARK_API_KEY`、`DASHSCOPE_API_KEY`（见 `video2phaser/SKILL.md`）。

## 许可

Skill 文档与脚本：[MIT License](LICENSE)。界面原则参考资料列于 `references/ui.md` 末尾。
