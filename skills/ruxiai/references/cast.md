# 角色定妆与跨卷复用

同一个角色从选角到复盘，使用同一张经过审核的 WebP。制作续卷或新版本时先复用上一册，再为新人物制作定妆。只介绍生成流程或写出提示词不能算作已经生成了角色图片。

## 建立私有形象册

`novel build` 在生成小说作者工程时会自动建立私有形象册和待收图任务。先运行 `cast status` 检查角色名单、设定和缺图情况。既有工程或需要按原文重新整理未锁定人物时，再运行 `cast prepare`。

沿用本技能 `scripts/ruxiai.py` 的绝对路径作为 `<CLI>`。`PROJECT` 为当前作者工程，`JOB` 为对应的小说分析目录。定妆脚本处理本机材料，默认不联网、不调用模型、不产生费用。

```sh
python -B "<CLI>" cast prepare PROJECT --job JOB
python -B "<CLI>" cast status PROJECT
```

- 已有形象册时先检查 `status` 和上一卷。普通工程、没有保留原分析目录的作品可省略 `--job`。工具从 `story.roles` 读取可玩人物，从 `private/novel/report.json` 补充别名、NPC 和证据。提供 `JOB` 时会先比对原文摘要，只有来源吻合才会检索选段中的外貌描写。
- 看 `characters` 中固定的 `id`、`name`、`kind`、`aliases`、`appearance`、`refs` 和 `origin`。`role` 是玩家，`npc` 不占席。`source` 代表从原文匹配到的候选词，`design` 代表暂无可核实描写，`manual` 是作者或助手补写的设定，`reused` 表示沿用旧图和设定。别把自动匹配当成身份结论。遇到多个人物、变装、回忆、伪装、回合差异或身份反转，要按原段复核。
- `private/cast/album.json` 及状态输出含私密身份和段号，只供作者审核。`private/cast/requests/<id>.json` 中的待收图任务只含角色编号、尺寸、画面描述和状态。不要把原稿、身份秘密、引句、地址或密钥交给生图工具。
- `planned` 等待角色图，`review` 已收图待核，`locked` 表示形象与设定已锁定。`bound` 是实际绑定的立绘记录，`boundToCard` 是实际绑定的手卡记录。`missing` 列出未配齐公开定妆的玩家 ID。正式交付前要逐个核对，直到 `missing` 为空、全部玩家图已锁定，并通过最终打包和分席试玩。

## 先找上一卷的同一个人

核对人物 ID、姓名、别名、原图和设定。只有确认是同一个人才复用。`PRIOR` 需为保留私有形象册的另一份作者工程。下例把上一卷已锁定的顾北复用于当前工程，直接复制 WebP 字节和外貌设定，无须重新生成。

```sh
python -B "<CLI>" cast reuse PROJECT --from PRIOR --id gu --same-person
python -B "<CLI>" cast apply PROJECT --id gu
```

省略 `--id` 会对全部同 ID 的锁定人物逐一核对，请先确认每一位。姓名冲突会阻止复用。如果确认为同一个人但历史 ID 不同，显式加 `--source-id 旧编号` 并用 `--id 当前编号`。姓名仍需一致。不会自动沿用另一卷的发放范围。若只有一个导入的主持包，`prepare` 保留原有公开定妆的字节，先重新目视审核再锁定。普通旧式插图不会被当成选角图。

## 为新人物实际制图

按原著明确的年龄段、体态、发型、面部特征、眼镜和代表性穿着整理一段简洁描述。没有依据的部分标作美术设计，避开谜底和隐藏关系。可通过 `--style` 指定全组统一风格，或在首次准备时用 `--profiles` 指定 UTF-8 的 JSON 数组，例如 `[{"id":"gu","appearance":"灰白短发，银框眼镜，深蓝外套"}]`。改变单人设定用以下命令。

```sh
python -B "<CLI>" cast describe PROJECT --id gu --appearance "灰白短发，银框眼镜，深蓝外套"
```

逐项读 `planned` 请求。默认建议 1024×1536、2:3 竖幅、平视半身、面部清晰、素色背景。制作完整小说副本默认包含人物定妆。除非用户只要文字草稿或另有要求，宿主提供生图能力时，用宿主生图工具为每位尚无图的角色各生成一张，保存实际结果再收图。没有宿主能力时，可收作者提供的本机原创或获授权图片，明确说明尚未生成的部分。不得自行接入外部模型或沿用历史凭据。已锁定的人物用于后续场景时，用它的原图作视觉参考，演员脸型、发型和衣着要一致。场景插画不能替换定妆主图。

```sh
python -B "<CLI>" cast receive PROJECT --id gu --file "顾北.png"
```

收图需要 Pillow。支持单帧 PNG、JPEG 和 WebP，每张不超过 24 MiB，短边至少 96 像素。导入会去除附带信息，规范化成静态 WebP。查看 `private/cast/review/gu.webp` 的实际画面，检查是否为单人、脸部可辨、与设定一致、未引入线索或文字。审核前可重新收图；不同人物不能使用同一张定妆图。确认图片后，填入当前候选图的 `sha256` 再锁定。

```sh
python -B "<CLI>" cast approve PROJECT --id gu --reviewed --sha256 "刚核对的完整摘要"
python -B "<CLI>" cast apply PROJECT
```

锁定图保存在 `private/cast/locked/gu.webp`。`apply` 默认只绑定已锁定的玩家，开场公开。每个玩家只有一个 `story.art` 项，`use` 为 `portrait`，`act` 为 0，`scope` 为 `table`，`subject` 为固定角色 ID。工程声明 `role-portraits/1`。先锁定再绑定，重复操作不会替换原图。锁定后不得用常规美术工具重画或直接换文件。如果作者确实要重新选角，请明确建立独立的新定妆版本，保留旧册与已发布作品。

## NPC 按剧情解锁

NPC 默认只留在私册。仅在原作和作者允许时，选择下列一种发放方式。

- **固定幕次。** `cast apply PROJECT --id su --act 2 --scope gu` 只发给第二幕开始扮演顾北的席位。全桌可见用 `--scope table`。这种立绘不带 `subject`。
- **依附已有手卡。** `cast apply PROJECT --id su --card card2_1` 把图片追加为原有手卡的最后一页，保留原页、幕次和权限。也可指定某一搜证点的 `paper.id` 或某个结局的手卡 ID。此时不再指定 `--act` 和 `--scope`。搜证卡必须实际发现后才见图，`finder` 可由发现者按既有规则分享；结局卡只在相应结局出现。不会同时生成通用立绘。已绑定的 NPC 不能移动到另一张卡或扩大可见范围。

最后用 `check`、`pack`、`test` 和独立的 `audit` 核对图片。独立预期表在玩家定妆项中写入 `subject`，卡内画像则按实际顺序写入该手卡的 `pages`。逐一检验选角、后续各幕、搜证前后、其他席位和不同结局。私册、原始引句、画面提示、别名和审批记录不得随主持包分发。
