# 第二阶段的编排和验收

使用 [灯台教学方案](../assets/signal-room.json) 对照字段。该文件只配套原 Skill 的灯台练习包。请勿复制里面的台词、身份或绑定信息到别的本中。计划中的 base 来自 prepare。重新打包、换修订或换原件预期表后，应使用新工作目录重新制作。

## 逐幕判断

先只看原版如何通关。根据授权的原手册与已经解锁的资料列出确实需要判断的位置。若作者把 DM 描述为唯一的过关条件，先检查原版是否有可行的无模型替代。没有时指出缺口，停止输出增强文件。

- 优先选口述内容整理、判断依据是否充分、角色分别回忆、旧判断和新证据对照。计时、骰子、抽取、强制出示、投票、计分、发证与结案全部留给原版。
- 每处先写一行审稿记录，注明原作依据、此时能用的材料、接受者、获准公开的准确措辞、若玩家保持沉默如何继续。聊天中只发无剧透摘要。检查玩家能否从问题本身猜出未来情节。
- 每条主持任务只提一个目标。避免提前断言身份、凶手或答案。AI 可以从作者核对过的追问中选择。调用失败、未同意、预算不足和无匹配时直接放弃此次增强，原引导、原提示、原机关始终可用。

## plan.json

根对象仅含 base 与 nodes。每个节点是声明式数据。无代码、地址、凭据、工具名、任意文件路径、玩家真实对话或个人信息。所有 ID 使用小写字母开头的 1 到 32 个英文小写字母、数字、连字符或下划线。引用剧情时使用原作角色 ID。话术为 1 至 400 字的单行文本。

| 字段 | 约定 |
|---|---|
| id | 全局唯一 |
| act | 从 1 开始的原幕序号，按幕次排列，不允许提前调用 |
| trigger | enter 表示本幕开始，request 表示玩家主动请求，before_ready 表示确认前的可选机会。任何节点都不能拦截确认 |
| channel | table 全桌或 per_role 按角色并行询问 |
| task | 此次主持任务的目标。全桌任务本身也要符合公开范围 |
| recall | 默认空数组。最多列出 6 个已经在前面编排的 per_role 节点 ID。被跳过或尚未完成的引用可为空 |

**per_role** 增加 targets 对象。键为一个或多个目标角色 ID，值为 ask、followup、release 三项。ask 是本人看到的问题。followup 是一次可选的补问，或 null。release 是允许本人明确确认后署名公开的准确句子，或 null。写「我的猜测是……」时保留主观性。对保密角色、隐藏目的和自由回答默认使用 null。不要用公开某个身份来触发其他操作。

按房间和角色分开记录。即使一人兼角，私聊也只取这个角色自己的已完成记录。全员处理完或本次询问过期才允许汇总，未答、拒绝、缺席都不公开。公开一句和同意把资料发给外部模型是两件不同的事。

**table** 增加 options 对象，每项用 ID 命名。值仅含 line 和 needs。必须提供不依赖任何个人陈述的 default 选项，needs 为空数组。其他选项可以用 needs 列出必需的公开依据，写成「询问节点 ID.角色 ID」。只有 recall 中所有对应的已获批公开句均可用时，才把该选项交给模型。绝不把未公开的证词藏在 task、选项 ID、默认问题或提示里。发布内容为玩家说法，不等同于已裁定事实。

~~~json
{
  "id": "review", "act": 2, "channel": "table", "trigger": "request",
  "task": "请玩家找出尚缺依据的一步。", "recall": [],
  "options": {"default": {"line": "哪一步是亲眼所见，哪一步是推测？", "needs": []}}
}
~~~

## 工具和权限边界

- prepare、build、verify、brief 都先用原 Skill 的解包和通关模拟复测基础包，传入 --expect 时还会运行原验收器。需要解码图片的预期表沿用原技能的 Pillow 依赖。build 核对 baseline.json，再读方案，全部通过后独占创建 upgrade.ruxidm。原包不会新增 requires 或任何条目。
- verify 对每个人数运行两种分角顺序与全部公开、全部保留、部分公开、超时四种组合。检查公开依赖和同角色记忆，模拟模型不可用及越权回复。这些是代表性结构测试。人工另核验作者话术是否剧透、是否真正可跳过、多人真实行为与推理公平性。
- `brief BASE.ruxipack --addon WORK/upgrade.ruxidm --node 节点ID` 在作者设备上预览无历史记录时的任务。全桌追问可加多个 `--simulate-release 询问节点ID.角色ID`，观察只有部分人同意公开时的可用问题。私聊另加 `--role 角色ID`。仅供作者检查，不能把这个命令接成玩家接口。
- 私聊预览中的 brief 是任务，showOnlyToRole 仅交给该角色核准。真实适配端须用 disclosure 展示原句，玩家主动同意后才将该句传回 confirm。默认不公开。followup 每个节点每个角色至多尝试一次，拒绝模型请求不影响玩家继续原流程。

灯台练习可以这样对比不同授权。第三次应出现 compare_clocks。模拟参数不会建立真实房间、发送资料或更改存档。

~~~sh
python -I -B "DM" brief "BASE.ruxipack" --addon "WORK/upgrade.ruxidm" --node compare
python -I -B "DM" brief "BASE.ruxipack" --addon "WORK/upgrade.ruxidm" --node compare --simulate-release interview.watch
python -I -B "DM" brief "BASE.ruxipack" --addon "WORK/upgrade.ruxidm" --node compare --simulate-release interview.watch --simulate-release interview.dock
~~~

- [flow.py](../scripts/flow.py) 是离线参考实现。将来接播放器时，可信服务端按实际房间快照、幕次、触发动作、席位凭据和角色归属驱动 Session。缺包、未启用、摘要不符或方案失效时直接走原版。不可由客户端指定他人角色或通过任意路径载入方案。每次模型调用都须单独征得适当授权，先检查预算，设定超时，切幕丢弃迟到响应，只渲染允许的选项。真实的网络调用、计费、并发、身份鉴别与持久化不在本 Skill 内。
