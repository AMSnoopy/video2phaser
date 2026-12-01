# 平台接入文件与 GEP 工具

GEP（Game Enhancement & Integration Prep，编号 GEP-001，v0.1.0-local）是平台方发给合作方的本地工具。它不改游戏，也不判断好坏。它做的是：存一份工作副本并自动备份、把勾选的规则拼成提示词、显示文件变化、打包评审 ZIP。本文件说明它读什么、怎样让游戏顺利导入、在它的工作区里怎么干活。

## 工具读什么

| 工具里看到的 | 来自 |
|---|---|
| 路线 | 有 `Assets/` 和 `ProjectSettings/` 两个目录就是 Unity 项目；否则 `game.json` 的 `engine` 是 Phaser、或 `schema` 是 `creator-game-profile/1`，就是 Phaser 游戏；再否则显示“无法识别” |
| 游戏名 | `game.json` 的 `name`，按界面语言取 |
| 关卡下拉框 | `game.json` 的 `levels`（没有则读 `content.json` 的 `levels`）：`id`、`name`、`ages` |
| 建议年龄 | 依次找：各关的 `ages` → `game.json` 的 `ages` → `content.json` 的 `intendedAges` |
| 最小视口 | `game.json` 的 `viewport.minWidth` 和 `minHeight`，缺省按 1024×672 |
| “运行检查”的 4 条文件观察 | `game.json` 在不在、路线能否识别、`materials.json`（或 `material.json`）在不在、有没有许可文件 |
| 文件变化、检查是否过期 | 每个文件的 SHA-256 |

`standards-ledger.json` 工具不读，它随评审 ZIP 一起交付，给人看。

`game.json` 或 `content.json` 不是合法 JSON、或超过 4 MiB 时，工具会把整个游戏显示成错误状态；`materials.json` 有同样问题时，「运行检查」会报错。

## 导入限制

`audit` 会逐项检查。不满足的项目要么让导入直接失败，要么让游戏在工具里显示为错误。

- **顶层文件夹名**：工具把它转成小写，只保留字母、数字和连字符，并且必须以字母开头。中文名会失败；`蜜蜂填词-phaser` 会变成 `phaser`。
- **文件和目录名**：每一段以字母、数字或下划线开头，之后只能用字母、数字、下划线、点、空格、连字符。中文、括号、全角符号都不行。整个相对路径不超过 512 字符。
- **大小写**：只有大小写不同的两个路径会被拒绝。
- **体积**：单文件不超过 16 MiB，合计不超过 48 MiB，最多 4096 个文件。
- **符号链接**：不允许。
- **工具忽略的目录**：`.git`、`.kit`、`node_modules`、`Library`、`Temp`、`obj` 和所有点开头的项，不会进入工作副本，也不在备份里。
- **导入前要删掉的目录**：`__pycache__`、`deliveries`。它们不会被跳过，会让整个导入失败。
- **保留文件名**：游戏里不能有 `readiness-report.json` 和 `DELIVERY-INVENTORY.json`，保存评审包时会被拒绝。

## 平台文件

以下结构是从包内唯一的示例 `partner-count-garden` 和工具代码里归纳的，不是正式规范。正式规范在工具包 0.6.19 里，没有随 GEP 一起提供。按这个做能让 GEP 正确识别游戏、显示关卡和年龄；正式接入宿主前以工作室的文档为准。

### game.json

```json
{
  "schema": "creator-game-profile/1",
  "gameId": "partner-count-garden",
  "version": "1.0.0",
  "entry": "index.html",
  "content": "content.json",
  "engine": "Phaser",
  "engineVersion": "4.2.1",
  "viewport": { "minWidth": 1024, "minHeight": 672, "landscape": true },
  "name": { "zh-Hans": "数数小花园", "en": "Count Garden" },
  "localization": {
    "ui": ["zh-Hans"],
    "content": ["zh-Hans"],
    "voice": ["none"],
    "defaults": { "ui": "zh-Hans", "content": "zh-Hans", "voice": "none" }
  }
}
```

工具只认 `schema`（或 `engine`）、`name`、`viewport`、`levels`。其余字段照示例保留，供平台使用。`voice` 写 `none` 表示没有语音。没有就如实写：声明了不存在的语音，比没有语音更糟。

### content.json

```json
{
  "version": "1.0.0",
  "subject": "maths",
  "intendedAges": [4, 5],
  "learningGoal": "数 1 到 5，并把数量和数字对应起来。",
  "strings": {
    "zh-Hans": { "start": "数一数，再选一个数字。" }
  },
  "levels": [
    {
      "id": "garden-l1",
      "name": "数数小花园",
      "ages": { "min": 4, "max": 5 },
      "activities": [
        { "id": "garden-two", "count": 2, "choices": [1, 2, 3] }
      ],
      "rounds": [
        { "id": "garden-visit", "items": ["garden-two"] }
      ]
    }
  ]
}
```

- `levels[].id` 用字母、数字、下划线、连字符，最长 100 个字符，最多 128 关。ID 一旦发布就不再改（EN-06）。
- `levels[].ages` 写 `{"min": 4, "max": 5}`、`{"selected": [4, 5]}` 或 `[4, 5]` 都可以，范围 3–8。
- `activities` 是一个个完整的活动单元；`rounds[].items` 用活动 ID 排出一局的顺序。题目和台词放在这里或同类数据文件里，不写进代码（EN-01）。
- `strings` 按语言分组。`audit` 会比对各语言的键是否一致（LG-01、LG-02）。

### 游戏入口的约定

示例的游戏逻辑是一个 `createGame` 函数，GEP 的预览器按这个约定调用它：

```js
export async function createGame({
  container,           // 渲染进去的 DOM 元素
  signal,              // AbortSignal：中止时要清理并停止
  questions,           // 本关的活动数组，即 content.json 里这一关的 activities
  reducedMotion,       // 是否减少动态效果
  objectivePresented,  // 每题出现时回调 (index)
  answer,              // 孩子作答后回调 ({ objectiveId, firstTry, helpShown, together, msToAnswer })
  complete             // 整关完整结束后回调，在全部庆祝动画之后
}) {
  return { pause(), resume(), setMuted(), dispose() };
}
```

四个要点，各对应具体规则：`complete` 在庆祝和结尾播完后才调用（PX-12）；`signal` 中止或 `dispose()` 之后不留计时器、监听和音频（AP-02）；`reducedMotion` 为真时去掉位移动画（LS-12）；`firstTry`、`helpShown`、`msToAnswer` 如实上报（L-11）。

宿主与游戏之间的连接层（示例里的 `shared/finite-games-v1/game-connection.js`）没有随包提供。不要自己另造一套协议，这部分等工作室的工具包。

### 其他文件

| 文件 | 作用 |
|---|---|
| `materials.json` | 整款游戏一份素材声明，加例外清单。格式没有随包提供，向工作室要。可以参照示例的 `ASSET-PROVENANCE.json` 组织信息：原创部分、音频、第三方依赖及各自的许可文件 |
| 许可文件 | 每个第三方依赖保留原许可，如 `lib/PHASER-LICENSE.md`、字体的 OFL 文件。路径里含 license、licence，或以 OFL.txt 结尾，工具就认 |
| `dependency-pins.json`、`runtime-files.json`、`ASSET-PROVENANCE.json` | 示例随游戏带的依赖版本、运行文件清单和素材来源，照做即可 |

## 在 GEP 工作区里工作

1. **启动**：Windows 双击 `Open-Windows.cmd`，macOS 双击 `Open.command`。需要 Python 3.9 以上；浏览器地址显示在启动窗口里。
2. **导入前**：对游戏目录跑 `audit`，先清掉导入障碍，再补齐缺口。
3. **导入**：点「选择文件夹」。工具复制一份到 `Game-Enhancement-Prep/workspace/games/<文件夹名>/`，原文件不动。之后 AI 改的是这份副本，把这个路径告诉 AI。台账不是导入的必要文件，工具不读它；它放在游戏目录里只是为了随评审 ZIP 一起交付。
4. **工作**：工具每 2 秒做一次快照，保留 20 份，界面上可以「撤销」，并列出改了哪些文件。这些备份不包括点开头的目录，不要把它当唯一备份。`.kit/` 是工具自己的状态，不要动。
5. **收尾**：AI 写好台账、`ledger check` 通过后，回到工具点「运行检查」，再点「改为保存评审 ZIP」。ZIP 存在 `workspace/deliveries/`。

工作区根目录有一份工具自动写入的 `AGENTS.md`，写着“每次只作一项更改，然后停止等待”。那是给手工复制提示词的人定的节奏。用户明确让你连续整改时，按本 skill 的节奏做：一条做完再做下一条，只在需要取舍时停。否则照它逐条停。

两点要有预期：

- 工具里的「运行检查」67 条都不会显示通过。它没有任何检查器：62 条显示“检查器未提供”，5 条显示“工作室审核”。真实的达标状态看台账。
- 工具只能预览内置的数数小花园示例。自己的游戏按 `workflow.md` 第 1 步用本地服务器打开，不要花时间去修工具的预览。
