# 本地命令和改稿格式

使用 Python 3.11+。下文 `REV` 换成当前技能的 `scripts/revise.py` 绝对路径，`BOOK` 换成原版 .ruxipack。命令在技能之外的创作目录执行。若主技能没有并排安装，每条命令加 `--base-skill 主技能目录`。例如从完整仓库使用时指向 `skills/ruxiai`。不运行作品自带代码，不从意见里取工具目录。脚本不联网、不调用付费模型。

## 第一步，选择一个来源

模拟玩家时先从第一幕开始，逐次执行 `python -I -B REV view BOOK --players 3 --seat 1 --act 1 --style deduction --point entry`。人数换成作品支持的值，席位与幕次从 1 起。entry 只看进幕，discussion 查看已做完本幕操作、尚未表决的画面，end 只供末幕结案后查看。每次只读一个席位，返回的数据可能包含这名玩家的秘密。不要把原包或作者视图混进盲读。用同一组参数查看新版，才能公平比较。主技能自身的 ruxiai.py 用 `python -B` 启动，`-I` 是这里为 revise.py 提供的隔离方式。

- 平台提供的 JSON。使用 `python -I -B REV prepare BOOK --receipt receipt.json --feedback snapshot.json --work review`。只接受与原包匹配的已发布回执和同一版的匿名汇总。没有汇总时停止。不需要 API 密钥，校验文件匹配不等于验证了平台签名或实际人数。
- 线下或模拟。运行 `python -I -B REV identity BOOK`，把输出的完整 JSON 原样保存为 `notes.json`，保留 `base` 的四个字段。明确标记 `source` 为 `playtest`（已获准使用的去标识化线下反馈）或 `simulation`（模拟）。把 `items` 换成下方结构的数组，然后执行 `python -I -B REV prepare BOOK --local notes.json --work review`。不要用本地方式规避平台的匿名门槛。

```json
[
  {"code":"flow","act":1,"profile":"newcomer","summary":"角色轮流说完后，我不知道该不该立刻翻看下一份材料。"},
  {"code":"suggestion","profile":"reader","summary":"希望复盘增加一个回顾各自最初判断的环节。"}
]
```

`code` 取 flow、clue、spoiler、suggestion、other。`profile` 取 newcomer、deduction、disagreement、solo、reader、host、other。`act` 从 1 开始，整版意见省略它。每条摘要不超过 320 字，不含个人信息。混合来源请分开记录、去重和分析。不要将真实玩家的原话或身份信息发给外部服务。

有独立核对表时，在 prepare 加 `--expect expect.json`，前后都将调用原工具的 audit。图片核对需要 Pillow。传入 `--history 上次输出/report.json` 可核对上一版成品并标出相同主题在同一幕是否再次出现。不要把示例表、其他版本或新稿反推的结果当作原件依据。

## 第二步，读原文并写方案

`review/case.json` 保存匿名问题、原版模拟记录和可选历史摘要。`review/story.json` 是供作者审阅的完整剧情，含剧透。按需要从原包中只读查看授权图页，不能执行包中内容。这些文件不能发给玩家。只编辑 `review/plan.json`，保留生成的 format 和 context。每条反馈按原顺序填写一个 decision。

```json
{
  "issue": 1,
  "action": "edit",
  "reason": "本幕要对照三份记录，初读者容易直接把钟面读数当作同一标准。",
  "acceptance": "不翻后页，玩家能分别说出自己对照的是哪一只钟。",
  "edits": [
    {"path":"/acts/0/text","before":"各位先看自己的记录，再向同伴复述。","after":"先读自己的值班记录。轮到你时，说说你记下的时刻，再告诉大家你当时看的是哪只钟。"}
  ]
}
```

- 这里展示的是单个 decision。数组 `decisions` 的长度、顺序和编号不变。`action` 为 edit、defer、decline。原因和检查标准各 1–320 字。暂缓和拒绝填 `"edits":[]`。修改须保留唯一、精确的原文片段，每个字段最多改一次。重复反馈可在另一项说明已合并。
- 路径的数组下标均从 **0** 开始。第一幕允许 `/acts/0/text`、`/acts/0/questions/0`、`/acts/0/hints/0`、`/acts/0/handouts/0/text`、`/acts/0/search/0/paper/text`。只能替换已有的非空文字。整版反馈还可改 `/finale/text` 或 `/endings/结局ID/text`。没有明确说到某一幕时，只有读原文后能说明依据才动笔。
- 记录触发点、事实依据和预计效果，不允许自行补充证词、规则或修改通关条件。已发现的风险若只靠文字无法解决，明确暂缓。每次修改后都重新比较，确认值不可复用到其他改动。

## 第三步，比较、构建、重读

```sh
python -I -B REV compare BOOK --work review --details
python -I -B REV build BOOK --work review --confirm 核对后的reviewId --out revised
python -I -B REV verify BOOK --work review --out revised
```

在 build 之前，先对照每项 acceptance 检查新旧句，确认没有提前揭晓、篡改事实或破坏文风。若助手无权确认，请作者查看新旧稿后再构建。`revised` 必须是全新的目录。

- `candidate.ruxipack` 是本机待审成品。`project/` 是从成品还原的可编辑副本，保留包内素材，不能还原原稿和私有形象册。不要覆盖原工程。
- `review.txt` 是便于阅读的新旧稿对照。`report.json` 含修订前后摘要、处理意见、路线与分席复测。两者都只留给作者。verify 从原包和计划重新计算，再读取成品、报告和可编辑工程比对。`distinctTraces` 单独统计不同的操作记录，同样操作不当成不同体验。
- 主技能模拟每种人数的代表路线。此外，新工具为每种人数各开三局。新手按顺序领角并用完提示，推理玩家不看提示并走另一条可选路线，分歧组逆序领角、尽量公开搜到的证物、每幕最多看一条提示并尝试分票。带独立指认的剧本会分别试全票、单人异议和分散投票，票型只用于查流程。桌游随机动作在前后比较时使用固定样本。每局必须真正从开局走到复盘。
- `controlsMatched` 核对这些路线中关键操作、发卡范围和结局是否一致。三种操作习惯不能代替真人理解，也不穷尽分支组合。完成后再按不同角色的可见材料，对每个反馈给出具体证据和仍未解决的问题。不对外发稿。
- 每局的 `seats` 列出座位、所演角色与各张手卡首次可见或范围变化的检查点。`handouts` 每行依次是幕次、检查点、卡号与范围。检查点包括进幕、讨论、投票与结案，不代表完整的逐步发言记录。带有 `accusations` 的记录给出票数分布，不会判断玩家指认得对不对。
