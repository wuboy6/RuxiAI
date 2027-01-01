# RuxiPack 0.2 创作流程

RuxiPack 是剧本格式名称。文件扩展名为 `.ruxipack`，清单中的 `format` 固定为 `ruxi.pack/0.2`。

## 角色立绘

按[定妆流程](cast.md)锁图。公开选角图会启用 `role-portraits/1`，在 story.art 中增加形如 `{"id":"face_gu","use":"portrait","label":"顾北","act":0,"scope":"table","subject":"gu"}` 的引用。subject 必须对应唯一的可玩角色 ID。不能给不同角色使用同一份图片，不能把秘密身份写进公开标签。预期表 art 保留 subject 并去掉 label。各席在 roster 中按角色 ID 读取 portrait，身份任务仍按席位保密。

普通 portrait 省略 subject，从第 1 幕或更晚的指定席位解锁。只该在某次调查或某个结局出现的图片，应追加到对应卡片的 pages，预期表也跟随该卡。旧包无需修改。没有此能力的旧播放器须升级后再开新包。

在用户项目里工作。下文的 "<CLI>" 指本技能目录内 scripts/ruxiai.py 的绝对路径。WORK 是新建的作品目录，INPUT 是独立的原件文件或目录。先运行 python -B "<CLI>" doctor。未安装 PDF 或图片组件时可先处理文字，按需为作者准备独立 Python 环境，不要静默修改系统。

## 从原件到可玩的工程

```sh
python -B "<CLI>" init WORK
python -B "<CLI>" import INPUT --into WORK
python -B "<CLI>" analyze WORK
python -B "<CLI>" sheets WORK
python -B "<CLI>" generate WORK --id author.dock --title 雾中来客 --roles "甲,乙,丙"
python -B "<CLI>" asset WORK --doc 文档ID --page 1 --id paper01 --edge 1800
python -B "<CLI>" ocr WORK --doc 文档ID --page 1
```

- 原件快照、原名、来源页、Word 正文与表格、PDF 的文字层和缺字页在 private 下，永远不要把它放进交付包。清点见 private/inventory.json、private/analysis.json。导入可重复，按内容去重，重名的新版本须让作者确认。检查 skipped.json、嵌入图片、表格、脚注、页眉和水印。DOCX 的 paragraphs 从 0 起，PDF 与素材命令页码从 1 起。
- analyze 只按名称和页数提出候选分类。先读主持流程，逐项建立“来源文件及页号 → 阶段 → 看到的人 → 触发方式 → 验收动作”表，写在 WORK/private/coverage.md。分清资料里给 DM 的指令、玩家可见正文、解答与引导。卡片正反面分开。个人玩家不足时优先按原版安排兼角，不能默认丢掉关键角色。
- asset 支持 PDF、图片和 Word 内嵌图片。可用 --rotate 90 和 --crop 0 0 0.5 1，先顺时针旋转再以左上角为原点按相对坐标裁切。缩略图先逐页看版式，再放大验证文字，重要数字与图案需对照原件。复杂卡组逐卡裁切，不要一次公开整张含后续线索的页面。OCR 可选，输出在 private/ocr，识别结果须核对。
- generate 只创建草稿，不调用模型。生成后编辑两份 JSON，全部替换 [待填]。如果需要 AI 美术，先阅读 [生图工作流](art.md)，运行 art init 和 art add 登记计划。证据文字、时间、方向不可凭空改写。封面和场景走 art 工作流，证据原件走 asset 工作流。
- 以原手册为准写主持引导、分幕材料、讨论题、可选提示和复盘。主动标注资料矛盾和简化的规则。正文不含工具指令、代码及真实凭据。未获发布许可时 rights 只允许私人试玩。

### 可直接核对的完整参考

遇到字段问题，查看 [内置样本清单](../assets/quickstart/manifest.json)、[剧情](../assets/quickstart/story.json)和[独立预期](../assets/quickstart/expect.json)。样本中的图片仅供该样本使用。纯文本项目手卡可以写非空 text 和空 pages。不要把用户没有授权的素材打入包。

## 文件与能力

manifest.json 沿用 [0.1 字段](profile.md)，format 改为 ruxi.pack/0.2，kind 为 host，requires 使用下列完整六项。默认固定满员。当原作明确支持兼角时才可加 --min 1 --share-roles，requires 同时增加 multi-role/1。可修改人数列表以匹配非连续的人数配置。角色总数等于最大人数。人数不足时，按已选角色数最少的席位优先领取剩余角色，每个角色都要有人读。允许兼角的单人模式自动领取所有角色。明牌合作本可把所有人皆可读的剧本发给 table，角色选领只指定主读分工。额外的 DM 不计入玩家席位。选角前只显示角色名。需要提前公开的选角依据可以写入 summary，brief 留给领到角色的玩家。PowerShell 中请把逗号分隔的角色列表整体加引号，防止转发参数时被拆成数组。

```json
["reading/1","ready/1","role-pick/1","handouts/1","hints/1","review/1"]
```

story.json 示意如下，正式内容依据资料重写。

```json
{
 "roles":[{"id":"r1","name":"甲","brief":"任务说明"},{"id":"r2","name":"乙","brief":"任务说明"}],
 "acts":[
   {"title":"初读","text":"请阅读并交流。","minutes":10,"questions":["你们能核实什么？"],"hints":["先核对时间。"],
    "handouts":[{"id":"note","scope":"r1","title":"我的信","text":"第一条线索","pages":[]}]},
   {"title":"第二轮","text":"讨论到这里才发新卡。","minutes":0,"questions":[],"hints":[],
    "handouts":[{"id":"sheet","scope":"table","title":"航海图","text":"","pages":["paper01"]}]}
 ],
 "finale":{"title":"结案复盘","text":"给出完整推理链和各题答案。","handouts":[]}
}
```

每个 handout 的 id 全局唯一，scope 为 table 或一个角色 ID。pages 写素材 ID，对应 media/ID.webp。不带目录和扩展名。手卡从首次发放的幕开始可回看。明牌本可将角色原件作为 table 手卡，角色简介提示各人主要负责的资料。角色 brief 开局即见，不能藏后文。minutes 仅为建议时长。提示逐条向全桌公开，所有人确认后推进。按阶段解答可单独设幕，放在讨论之后。结局直接进入 finale。确有一致投票规则时，用 choices 和 endings 替换 finale，requires 追加 vote-unanimous/1，按 0.1 的选项规则，每个结局再加 handouts。绝不为适配引擎改变原本的表决方式。

## 分区搜证

仅在原作符合本规则时使用。format 仍为 ruxi.pack/0.2，requires 增加 search/1。给相应幕添加 search 数组，每项提供公开地点 label 和一份 paper。未搜到之前只能看到地点，label 和素材 ID 不得暗示谜底。示例片段如下。

```json
"search": [
  {"label":"窗口","paper":{"id":"stub","scope":"finder","title":"存根","text":"印泥未干。","pages":[]}},
  {"label":"值班室","paper":{"id":"note","scope":"table","title":"便条","text":"请核对收件记录。","pages":[]}}
]
```

同一地点全桌只搜一次。每人本幕上限为地点数除以玩家数向上取整，所有地点搜完才可确认。finder 仅发现者可读，由该玩家选择是否在阅读阶段公开。table 搜到即全桌可读。私密材料不要复用公开的图片 ID。原件预期表对应的 stages 项添加 search，按地点顺序逐项填写 paper 的 id、scope 和 pages。模拟会覆盖正序保密与逆序公开两种情况。存在按阵营、扣费选点、随机掉落或可跳过的地点时，先说明差异并征求改编意见。

独立 Skill 使用 play 本机试玩。跨设备游戏时将主持包交给可信主持人，使用独立网站包中的 serve 导入，勿把主持包分发给各玩家。

## 测试和交付

```sh
python -B "<CLI>" check WORK
python -B "<CLI>" pack WORK --out WORK/build/first.ruxipack
python -B "<CLI>" inspect WORK/build/first.ruxipack
python -B "<CLI>" test WORK/build/first.ruxipack
python -B "<CLI>" audit WORK/build/first.ruxipack --expect WORK/private/expect.json
python -B "<CLI>" preview WORK --players 2
python -B "<CLI>" play WORK/build/first.ruxipack --players 2
```

最后两条任选其一，按作品人数传参。它们会持续运行本机预览，给每席独立链接，按 Ctrl+C 结束。不得发布席位链接。打包失败保留旧版本，新版本换目标文件。验证每种人数的分角、第一幕、线索首发、提示、关键题、终局、刷新和复盘。检查越权及提前读图。test 是结构模拟，不证明作品内容与原件一致。交付一份无剧透验收摘要和单独的私有依据，不要向正式站提交。

## 还原验收 · 动手前先读

1. 从原稿独立建立 private/expect.json。其角色 ID 顺序、人数、各幕发放计划、问题和提示数、各结局名称都应先于 story.json 确定。按此最小结构书写，不带标题或正文的 handouts 列表按发放顺序列出该幕新增项。固定复盘用 finale，投票用每个选项 ID 及 split。sources 是非空的原件依据描述列表。

```json
{"players":[2],"roles":["r1","r2"],"sources":["主持手册第 2 页及原件第 1 页"],"stages":[{"questions":1,"hints":1,"handouts":[{"id":"note","scope":"r1","pages":[]}]},{"questions":0,"hints":0,"handouts":[{"id":"sheet","scope":"table","pages":["paper01"]}]}],"endings":{"finale":{"title":"结案复盘","handouts":[]}}}
```

2. coverage.md 按最小操作拆解“来源 → 行动人 → 可见对象 → 进入与完成条件 → 成功、失败、计时后果 → 下一步”。检查角色互斥和剩余牌池是否足以完成后续搜证。写明投票人、票制、平局与结算。指定行动、盲抽、转移所有权、自定义计分、强制倒计时、条件分支不得用确认按钮冒充。口述还原允许真人讨论，分步揭示手册给出的自校信息，勿声称机器能裁定自由文本。
3. 核对所有 PDF 的 sheets 视图，含混合文字层的页面。逐页登记采用、空白、重复或排除原因。每张逻辑卡记录印刷编号、牌堆、正反面来源、旋转、裁切框及谁何时能看。留意镜像、倒序、跨页、共用卡背、混排和尾页空位。对照最终 WebP 放大看数字、错字、否定词、相邻卡泄露和水印。图片不能靠生成式补字。Word 正文按段落对照，包括独立图表和关键停止行。
4. 运行 inspect、test、audit，然后在只放播放器和最终包的干净目录运行 play。用 1366×720 与 390×844 分别实测全席位、选角、首发、揭提示、回读、复盘。用无提示和全部提示各一条路线。故意测错误席位、未来图、重复提交、版本冲突、刷新、不同人数和分歧。审核标题、资料正文与浏览器请求。记录包摘要、各终局、席位、原件复核范围和未覆盖项。浏览器刷新不等于服务重启后续玩。
5. 私密资料、职业接触记录、原图和作者判断依据留在私有目录。没有通过独立验收的成品最多称结构合格。未经授权不得申请公示，不调用正式平台。

## 真实原件复跑后的补充

- 人数例子。四份明牌人物本允许 1 至 4 人，另有一位不参与推理的带领者，可使用 `--roles "甲,乙,丙,丁" --min 1 --share-roles`，players 为 [1,2,3,4]。总参与人数可达五人，运行时仍只有四个玩家席。普通合作本的初读阶段也可能禁止互看，必须先查原件。若先私人阅读、交流后才公开，分两次发放，首幕 scope 指定角色，交流幕新增不同 handout ID，引用同一张图，scope 再设 table。
- 一张双面线索卡可能包含连续编号的多条信息。按逻辑卡号记录正面与背面的物理页、对应条目和首发幕，不可一个印刷编号一律当一张可抽卡。遮挡版的文字稿必须保留遮挡，不得用后文补全。缩略图和 OCR 也要检查是否泄露。遇到更清晰的后续版本需要新素材 ID，不能复用同名文件。
- 源稿对照。用 private/provenance 中的 sourceDigest、page、rotate、crop、edge 重渲染原件，与最终包中对应 WebP 比对。把题干和提示按原件段落拆开，只忽略排版空格与序号核对，差异逐项确认。为需要后发的线索挑选有辨识度的词句，分别搜索首发前每席的正文、标题、笔记以外的归档和网络响应。audit 核对结构、权限、提示数量和图片解码，不会替代逐句及同名错页检查。
- 干净复验。解压独立播放器，或复制本技能 scripts 下的 ruxiai.py、commands.py、pack02.py、author.py、evidence.py、preview.html、mechanics.py、cues.py 和 table 完整目录到同一目录，另带最终主持包。上述文件可离线玩含图副本，不需要制图模块和密钥。先执行 `python -B -S "<CLI>" test 文件.ruxipack`，再用 `python -B -S "<CLI>" play 文件.ruxipack --players 2 --open --quiet`，终端不打印席位链接。按实际人数调整 --players。多人并行若驱动退出，保留未完成记录，逐局或小批重跑，仅汇总完整证据。

## 桌面扩展

只在原著有对应规则时启用。格式仍为 ruxi.pack/0.2。任一幕带 table 时 requires 追加 tabletop/1。以下片段适合两席教学，更多席位须增加必抽所需的牌。

```json
{
  "points": 2,
  "minimum": 1,
  "exchange": true,
  "deck": [{"title":"纸条","text":"纸上只有半个戳。"},{"title":"票根","text":"票上留下另一半印章。"}],
  "die": {"sides":6,"target":4,"required":true,"hit":"可以读出字迹。","miss":"边缘留有水渍。"},
  "skills":[{"role":"r1","label":"验印","effect":"listen","text":"两枚印章并非同一个。"}],
  "triggers":[{"event":"draw","at":2,"title":"站务处","text":"值班员带回登记表。"}],
  "question":"哪个观察支持你的判断？"
}
```

- 每幕独立设置。points 为每席 1 至 12 点。minimum 为每席必抽 0 至 6 张。抽牌每次耗 1 点，从最多 60 张文本证物中无放回抽取。exchange 开启时持牌者可双方盲换。牌归属随交易变化，公开不可撤销。图片证物仍走原件 handouts，不能把随机图片卡承诺为已支持。
- die 可为 null 或上例完整对象，支持 4、6、8、10、12、20 面。target 为最小命中点数。技能效果 listen 获得私密信息、reroll 重掷，各消耗 1 点。bonus 增加 1 点。每角色每幕至多一项一次。triggers 在 draw、roll、hit、skill、trade、reveal 达到 at 次时向全桌首次解锁。hit 统计当前达到门槛的人数。无技能、事件时使用空数组，question 不需要时为空串。
- 在顶层设置 ballot 为 plurality，并用 vote-plurality/1 替代 vote-unanimous/1，即最高票唯一胜出。平票仅重投一次，再平走 split。不设置 ballot 且使用 choices 时保留旧版全员一致规则。独立预期表的 stages 项同步写入从原件提取的 table 供 audit 核对。
- 确保关键推理不依赖随机成功。试跑未抽关键牌、掷骰失败、拒绝交换、无 AI 主持时的流程，分别记录分歧、重投及终局。制作完成后复制整个播放器目录，不要只复制单个入口文件。

## 生图扩展

按 [四种生图模式](art.md) 规划非证据图片，先在 expect.json 定义 art 再出图。宿主自带生图的交接指令不能替代实际生成。只有审核后已绑定的媒体才进入主持包。请在最终包的真实播放器里检查当前横幅、未解锁图、角色专属图和放大阅读。


## 演出扩展

格式仍为 ruxi.pack/0.2，声明 stage-cues/1。成品 acts 项的 cue 使用 show、turns、accuse 三个字段。show 填需按台词公开的本幕私人 handouts 的实际材料 id 列表。turns 每项为 label、exclude 和 text。exclude 为角色 id 或 null，只有固定多人局可启用，查完即全部公开。accuse 为 null 或 {"question":"你要指认谁？","named":false}。填写 named 为 true 时收齐后按席位公布，否则只显示票数。请勿将一轮指认改成会多轮重投的分支投票。预期表中同幕的 cue 要与独立核对的规则一致。AI 方案里的数字序号和原件段落会由编排器转为上述成品字段。

## 分幕选择

为 0.2 主持包增加 scene-decision/1。在非末幕的 decision 写 question、options 和 split。每项需有独立 id、玩家此时可见的 label、下一幕才可见的 text；可选 echo 包含 act 和 text，在比本幕至少晚两幕时向该路线的全桌玩家开放。选项数 2 至 6，id 不能是 split。每席提交一次 decide，收齐才结算。唯一最高票生效，平票执行 split 的文字且不额外发放其他路径的线索。不可与本幕的指认同时启用，搜证、出示和其他必做行动先完成。

所有路线会回到下一幕，共同的必要依据要在各条路径都能获得。提前给出独家后果、借公开标题暗示未选路线或提前交付真相都需修正。结局票使用独立的 choices 与 endings。预期表中每个含选择的 stages 项增加完整 decision，以成品字段为准，去掉审稿用的 refs。模拟器检查每个可达的单处结果与结局，decisionOutcomes 是覆盖的幕次与结果组合数，不表示穷举了全剧的排列。
