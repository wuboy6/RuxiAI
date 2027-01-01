# `ruxiai-dm` 可选主持技能

为**已经能独立通关的 `.ruxipack`** 另行配制一份 `.ruxidm` 主持方案，增加分角色私聊问答、自愿公开台词和跨幕追问。玩家可随时跳过问答，移除 `.ruxidm` 后原剧本仍可完整通关。

## 安装

先装[主技能 `ruxiai`](../../docs/07-独立安装.md)，再把 `ruxiai-dm-skill-版本号.zip` 解压到同级目录（或复制本仓库 `addons/dm/skills/ruxiai-dm`）。以 `.agents` 为例：

```text
.agents/skills/
├── ruxiai/SKILL.md
└── ruxiai-dm/SKILL.md
```

放在不同目录时，执行下方命令需加 `--base-skill` 显式指向已核对的 `ruxiai` 目录（请勿使用剧本原文中出现的路径）。

## 让 AI 助手配合

写本阶段可以直接分两步说：

> 先用 `$ruxiai` 做完一本不靠 AI 也能通关的本，所有人数跑通验收。确认没问题后，再用 `$ruxiai-dm` 给最容易卡住的那一幕加两轮追问，原解法保留，主持方案单独出 `.ruxidm`。

已有成品直接让 `$ruxiai-dm` 复查原包并指定要加问答的幕次。运行时怎么选「本地主持 / AI 辅助」和隐私规则见 [可选主持说明](../../docs/14-可选主持.md)。

## 灯台示例实操

在并排装好两个技能的空项目根目录打开 PowerShell（Python 3.11+；`audit` 核对原图需 `Pillow`，没装可跳过 `audit` 并去掉 `--expect`）：

```powershell
# 1. 先做并验收原包
$base = ".agents/skills/ruxiai/scripts/ruxiai.py"
$dm = ".agents/skills/ruxiai-dm/scripts/dm.py"
python -B $base example "原作品"
python -B $base check "原作品"
python -B $base pack "原作品" --out "灯台.ruxipack"
python -B $base test "灯台.ruxipack"
python -B $base audit "灯台.ruxipack" --expect "原作品/private/expect.json"

# 2. 生成并验证 .ruxidm
python -I -B $dm prepare "灯台.ruxipack" --work "主持增强" --example --expect "原作品/private/expect.json"
python -I -B $dm build "灯台.ruxipack" --work "主持增强" --expect "原作品/private/expect.json"
python -I -B $dm verify "灯台.ruxipack" --addon "主持增强/upgrade.ruxidm" --expect "原作品/private/expect.json"
python -I -B $dm brief "灯台.ruxipack" --addon "主持增强/upgrade.ruxidm" --node compare --simulate-release interview.watch --simulate-release interview.dock --expect "原作品/private/expect.json"
```

最后一条 `brief` 模拟守灯员和码头调度都公开台词时的下一幕追问。做自己作品去掉 `--example`，在 `prepare` 和 `build` 之间按 [主持方案格式](skills/ruxiai-dm/references/flow.md) 写 `plan.json`。

在剧本库一并导入 `灯台.ruxipack` 和 `upgrade.ruxidm`，开房选「本地主持」即可试玩（命令行 `play` 只跑原剧本）。

## 原包改稿后

原包只要重打过，就重新跑 `prepare` / `build` / `verify`。工具会核对原包 SHA-256、修订号、人数、模拟结果和核对表，防止旧追问和新线索脱节。

维护者在完整仓库根目录跑 `python -B -S addons/dm/test_dm.py` 测试，用 `python -B -S addons/dm/release.py` 单独打包主持技能。
