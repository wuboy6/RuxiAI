# 第三方软件与服务

本发行物提供 RuxiAI 项目文件，不随包分发 Python 解释器、PDFium 二进制、下列第三方 Python 包、OCR 模型权重或外部模型服务。个人免费许可或单独取得的商业授权均不改变第三方条款。请以实际安装版本随附的许可和声明为准。

| 组件 | 使用场景 | 许可信息 |
| --- | --- | --- |
| Python 3.11 或更新版本 | 本机工具、播放器、站点 | [Python 许可与历史](https://docs.python.org/3/license.html) |
| SQLite | 由 Python 的 sqlite3 模块提供本地存档 | [SQLite 版权说明](https://sqlite.org/copyright.html) |
| Pillow | 作者工具中的图片转换和审核 | [Pillow 许可](https://pillow.readthedocs.io/en/stable/about.html#license) |
| pypdfium2 5.x | 可选的 PDF 文字提取与渲染 | [绑定库与 PDFium 许可说明](https://pypi.org/project/pypdfium2/#licensing)。绑定库可选 Apache-2.0 或 BSD-3-Clause。PDFium 和其第三方组件另有许可，重分发二进制时须保留所用构建随附的全部适用声明 |
| NumPy | 将图片转换为本地识别输入 | [NumPy 许可](https://numpy.org/doc/stable/license.html) |
| rapidocr-onnxruntime | 可选的扫描文字识别 | [软件包及许可](https://pypi.org/project/rapidocr-onnxruntime/)。请另查实际模型、字典、[ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) 等依赖的许可 |

普通文字剧本的试玩不需要安装 PDF、绘图和 OCR 依赖。需要自行制作带运行环境的安装包时，请重新清点其中的解释器、二进制库、字体、模型和其他资源，附上相应许可。仅附本文件不能代替第三方要求的许可文本。

## 自选服务和开发工具

图片和文本 API、编程助手、本地 ComfyUI 工作流及其模型由使用者自行选择。使用前核实费用、输入数据的处理方式、模型对商用和生成内容分发的限制。引用外部工具名称仅用于说明兼容方式。安装示例中的 npm 工具及开发测试用浏览器不随项目分发。

许可和来源问题请联系 Wuboy，邮箱 wuboyonly@outlook.com。
