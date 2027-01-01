# RuxiPack 0.1 纯文本配置

这个版本只处理固定幕序、分席阅读、全员确认和一致表决，适合改编一个短场景来验证方法。独立技能可以产出下列两个 UTF-8 JSON 文件。写入新作品目录，默认不要覆盖已有作品。

## manifest.json

```json
{
  "format": "ruxi.pack/0.1",
  "kind": "host",
  "id": "author.story-name",
  "revision": 1,
  "title": "作品标题",
  "summary": "不含谜底的公开简介。",
  "players": [2],
  "requires": ["reading/1", "ready/1", "vote-unanimous/1"],
  "rights": {"credit":"作者署名","play":"personal","redistribute":"ask","adapt":"ask","commercial":"ask"}
}
```

ID 用小写拉丁字母开头，后续可用小写字母、数字、下划线、点和短横线，共 3 至 64 字符。修订号为正整数。人数是 1 到 10 之间不重复的递增列表。未经授权的材料不得借填表获得授权，权利不确定时先保留为草稿。后三项各自允许 yes、no、ask，表示明确允许、明确禁止、需要询问。

## story.json

```json
{
  "roles": [
    {"id":"a","name":"甲","brief":"甲的私人背景"},
    {"id":"b","name":"乙","brief":"乙的私人背景"}
  ],
  "acts": [
    {"title":"第一幕","text":"这一幕全体可见的内容。","private":{"a":"甲的线索","b":"乙的线索"}}
  ],
  "choices": [{"id":"east","label":"向东"},{"id":"west","label":"向西"}],
  "endings": {
    "east":{"title":"东行","text":"东行结果和复盘。"},
    "west":{"title":"西行","text":"西行结果和复盘。"},
    "split":{"title":"分歧","text":"再议仍未达成一致时的结果和复盘。"}
  }
}
```

每局取前 N 个角色，角色数量等于最大人数。角色 ID、名称分别唯一。每一幕的 private 必须完整列出所有角色 ID。至少一幕，最多 16 幕。选项数量在 2 至 6 之间，每个 ID 对应一个结局，另保留 split。角色和选项 ID 使用小写字母开头，可含数字、短横线、下划线，最多 32 字符。所有正文均为纯文本。两次未达成一致进入分歧结局。单人配置没有分歧路线。

## 有 CLI 时

在用户工作目录运行，"<CLI>" 为当前 Skill 内 scripts/ruxiai.py 的绝对路径。上述结构仅为字段示例，正式草稿应写成完整剧情。

```sh
python -B "<CLI>" check my-story
python -B "<CLI>" pack my-story --out build/story-r1.ruxipack
python -B "<CLI>" inspect build/story-r1.ruxipack
python -B "<CLI>" test build/story-r1.ruxipack
python -B "<CLI>" play build/story-r1.ruxipack --players 2
```

只打包两个约定文件。自动测试覆盖各支持人数下的直接一致、二轮一致及持续分歧。不能证明剧情合理、跨端兼容或文本没有提前剧透。

`play` 会持续运行仅监听本机的 HTTP 预览服务。把终端里的不同席位链接分别放到本机的不同浏览器标签页，也可追加 `--open` 自动打开。不要把包含席位凭据的链接写入共享文档或测试记录。按 Ctrl+C 停止，未保存的对局随之结束。
