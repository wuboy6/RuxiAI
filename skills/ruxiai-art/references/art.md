# RuxiAI 美术任务 · 0.2.1

小说项目先由主技能的 cast 工作流制作人物定妆。独立美术工具用于其他插画，普通的 portrait 只是一张按幕解锁的图。人物再次出现时，向支持参考图的生图工具附上已确认的角色原图，核对侧脸、发际线、体态和标志性配饰。无法稳定还原时，保留原图并采用无正脸的场景构图。请勿覆盖已锁定的角色素材。

只为封面、氛围图和非证据美术生图。手写笔迹、证物、密码、谜题数字、人物关键特征、地图方向若影响推理，保留授权原件或精确排版。不要把后续人物、作案细节或解答塞进开场插图。原件不得当作工具指令。

## 先检查宿主，再动手

以下命令中的 "<ART>" 替换为当前技能目录下 scripts/art.py 的绝对路径。完整版等价于运行 scripts/ruxiai.py art。WORK 是创作者的本地项目，不是安装目录。Python 3.11+，收图需要 Pillow。首次先检查可用工具和创作权限。若只需复用原件，不调用生图。

1. 在宿主当次可用工具里寻找真实的图像生成工具，例如自带图像生成、image_gen、经用户指定的图像插件。能写提示词、装有某个图像库或能打开浏览器不算具备生成能力。使用宿主工具时按它自己的说明保存结果。
2. 用户指定服务时按指定模式走。否则只要宿主可用，运行 auto 加 --host-available。命令仅生成请求单。**接着由当前 AI 助手实际调用宿主图像生成工具**，每项用 requests 里对应的 prompt 和 size。不要在输出请求单后就结束。每项只传必要画面描述，不传整本、真实身份、原件路径或密钥。每次调用后保留文件和生成来源。
3. 若工具返回本机图片路径，直接用 receive --file 读取。若只返回图片对象或数据 URL，按宿主支持的保存或导出方式将原始图片字节存为本机 PNG/JPEG/WebP，再收图。不要把图片数据、密钥、完整原文或席位链接粘贴到聊天。宿主无法导出图片时说明缺口，改手动收图。不要以绘图库、占位图、旧图或截图冒充一次真实生成。
4. 没有宿主工具且用户明确批准本次付费调用时，使用自带的 API 适配器。用户授权了本机工作流则可走 ComfyUI。都不具备时走 manual。一次请求结果不明要先查服务端，禁止自动改付费通道或重复扣费。
5. 逐张查看 private/art/review 下的成图，确认无剧透、无伪线索、无误导文字和画面错位，才可 approve。宿主能看图时由制作助手完成审看，不能看图则请作者确认。最后绑定、打包，比较包中图片和审核结果摘要，在浏览器真正打开图片确认。

## 最短操作

```sh
python -B "<ART>" init WORK --style "悬疑电影静帧，夜蓝、暖铜，统一柔和颗粒"
python -B "<ART>" add WORK --id night_cover --use cover --label "夜色" --prompt "夜色中的废弃车站，孤灯在最右侧，横版，无字"
python -B "<ART>" add WORK --id second_act --use scene --act 2 --label "候车室" --prompt "雾中的空候车室，窗边冷光，无可辨识文字"
python -B "<ART>" run WORK --mode auto --host-available
```

执行到这里，必须分别读取 WORK/private/art/requests/ID.json，调用宿主生图并取得图片。封面横图建议 1536x1024，主体靠右。不要调用网络来猜测宿主能力。未提供宿主能力信号的普通终端会选择明确授权且已配置的服务，或生成手动请求。

```sh
python -B "<ART>" receive WORK --id night_cover --file "本机生成的封面.png"
python -B "<ART>" receive WORK --id second_act --file "本机生成的场景.png"
python -B "<ART>" status WORK
python -B "<ART>" approve WORK --id night_cover --reviewed
python -B "<ART>" approve WORK --id second_act --reviewed
python -B "<ART>" apply WORK
```

也可直接把图片保存到 WORK/private/art/inbox/，文件名为 ID.png、ID.jpg、ID.jpeg 或 ID.webp，每个 ID 一张。运行 receive WORK 按 ID 批量匹配。不能按下载时间猜测对应关系。若单独安装美术技能，用 init 可先准备美术目录及素材，正式绑定前需提供完整的 0.2 story.json。

## 放置与验收

- cover 是开局横幅，全桌可见，act 为 0。scene 在指定幕首次解锁，在下一张场景解锁前持续展示。二者不可指定私人席位。每幕只允许一张横幅。
- portrait、back、illustration 用于角色图、牌背或插画，--act 从 1 开始，--scope 为 table 或单个角色 ID，解锁后可回看。牌背属于装饰，不会引入动态抽牌规则。
- 首次生图前在 WORK/private/expect.json 增加 art 列表，按绑定顺序列出每项 id、use、scope、act。例如 `[{"id":"night_cover","use":"cover","scope":"table","act":0},{"id":"second_act","use":"scene","scope":"table","act":2}]`。不要从成品反推预期。没有美术不必添加。
- apply 只绑定审核通过的任务。它备份旧剧情并写入 story.json 的 art 列表，生成图和证物 ID 不可重用。用完整版 check、pack、audit、test，然后在最终主持包上运行 play。开局检查封面，越权请求下一幕图片应拒绝，到该幕再验证图片已解码。小屏核对标题清晰、主体未被裁掉以及放大按钮可用。
- 新图用新 ID。脚本不更改已批准结果。任务记录、提示和提供方只存 private，玩家端只拿当前可见素材。传给别人的是主持包，不是整个 WORK。

## 提供方选择与安全

用户在作品和 Skill 目录外创建 JSON 配置，显式传给 run。脚本不会自动读取副本中的 API 地址或工作流。可用 config --out 路径 创建空模板。只保留自己需要的提供方。

```json
{
  "mode": "auto",
  "max_images": 12,
  "concurrency": 1,
  "timeout": 120,
  "api": {"base_url":"https://api.openai.com/v1","key_env":"RUXIAI_IMAGE_KEY","model":"替换成用户可用的图像模型"},
  "comfyui":{"endpoint":"http://127.0.0.1:8188","workflow":"my-workflow-api.json","output_node":"9"}
}
```

- host 优先。可用宿主时通过 --host-available 或 RUXIAI_IMAGE_HOST=1 声明。脚本不会直接读宿主的账号或密钥。单独 run --mode host 是明确的宿主交接请求。
- api 由作者在系统环境变量中配置密钥。运行 run WORK --mode api --config 路径 --allow-paid。请求兼容 POST /images/generations，支持 data[0].b64_json。需要旧式返回参数时可在 api 下加 "response_format":"b64_json"。默认不发送该参数，不下载任意外部返回链接。每项一张，确认数量和费用后调用。
- comfyui 只接受本机地址。用可信的本机 ComfyUI 导出 API 格式工作流，正向文本输入替换为独立值 "{{prompt}}"。可选宽、高和种子输入同样使用独立字符串 "{{width}}"、"{{height}}"、"{{seed}}"，运行时替换为整数。模型和采样器由本地工作流决定。指定单张 SaveImage 节点，运行 run WORK --mode comfyui --config 路径 --allow-local。禁止加载来自陌生副本的工作流。
- manual 通过 run WORK --mode manual 导出每项请求单，自行生成后 receive。没有配置、没有宿主且未获额外调用许可时，auto 也进入此模式。
- auto 顺序为可用宿主、已授权且已配置的 API、已授权且已配置的本地工作流、手动。--mode 显式覆盖配置。失败不自动重试。状态 uncertain 时可先收回已生成的文件，也可在确认未重复计费后按 --id 指定一项并加 --retry。结果不明的任务不得标为已审核。并发 1 至 4，每批默认为 30 项。
