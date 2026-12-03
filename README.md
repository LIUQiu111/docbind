# 合页 DocBind

一个 Windows 桌面端文档装订器：把多份 **Word (.docx)** 或 **PDF** 按你排好的顺序，合成一份新文件。

[![tests](https://github.com/LIUQiu111/docbind/actions/workflows/tests.yml/badge.svg)](https://github.com/LIUQiu111/docbind/actions/workflows/tests.yml)
[![license](https://img.shields.io/github/license/LIUQiu111/docbind)](LICENSE)

![DocBind 界面](docs/screenshot.png)

## 下载

- 官网：[liuqiu111.github.io/docbind-site](https://liuqiu111.github.io/docbind-site/)
- [最新 Release](https://github.com/LIUQiu111/docbind/releases/latest)
- 下载 `DocBind-1.0.1-win64.zip`，解压后双击 `DocBind.exe`。
- 支持 Windows 10 / 11 64 位，无需安装 Python 或 Office。
- 程序未签名，首次运行若遇到 SmartScreen，请点“更多信息 → 仍要运行”。

## 能做什么

- 拖入文件即可加入装订列表，支持一次添加多份。
- 用 ↑ ↓ 调整先后顺序，列表从上到下就是成品顺序。
- **Word 合集**：保留标题与正文样式、图片、表格；可选择每份之间另起一页。
- **PDF 合集**：保留原页面、链接和已有书签；按文件名生成一级书签，保留原目录层级。
- 原子写入：先写临时文件并校验，成功后才替换目标文件。
- 遇到加密 PDF、损坏文件、混合格式、同名输出，会给出明确提示。
- 所有处理都在本机完成，不上传文件。

## 直接使用

1. 解压 Release 压缩包，打开 `DocBind.exe`。
2. 把 `.docx` 或 `.pdf` 拖进窗口，或点“选择文件”。
3. 调整顺序、确认保存位置和选项。
4. 点“开始装订”。

Word 与 PDF 不能直接装订在一起，请分成两批处理。旧版 `.doc` 请先在 Word 中另存为 `.docx`。

## 从源码运行

需要 Python 3.11+，在 Windows 上执行：

```powershell
python -m pip install -r requirements.txt
python app.py
```

也可以带文件参数启动，直接载入列表：

```powershell
python app.py "报告1.pdf" "报告2.pdf"
```

源码方式直接双击 `启动DocBind.bat` 也可以启动。

## 打包 Windows 版

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

产物在 `dist\DocBind\DocBind.exe`。加 `-Zip` 会额外生成 `dist\DocBind-1.0.1-win64.zip`：

```powershell
.\build.ps1 -Zip
```

内嵌的 DPI manifest、图标和版本信息在 `build\` 目录；修改 `docbind/resources/` 后可用 `python tools\make_assets.py` 重新生成图标与插图。

## 测试

核心引擎的测试不依赖 GUI：

```powershell
python -m unittest discover -s tests -v
```

当前 14 项测试覆盖 PDF 页序/书签/元数据、Word 文本/图片/表格/分页、混合格式拒绝、Windows 大小写路径去重、加密与损坏文件、取消与分页进度、原子输出等。GitHub Actions 会在每次 push 时运行同一套测试。

## 已知边界

- 只支持 `.docx` 与 `.pdf`，不支持旧版 `.doc`、`.docm`。
- PDF 加密时需要先解除密码；目前会提示“需要密码”，不会弹出密码输入框。
- Word 合集以第一份文档的页面设置为主；后续文档的纸张大小、页眉页脚不会逐份保留。复杂的浮动对象可能由 Word/WPS 自行重排。
- Word 的“页数”取自文档上次保存时的统计，界面会标注“约”。
- 如果提示“无法在保存位置创建临时文件”，说明该文件夹对当前程序不可写，请用“浏览”换到桌面或文档文件夹再试。

## 结构

```
app.py                 启动入口
docbind/core.py        合并引擎（无 GUI 依赖）
docbind/ui.py          CustomTkinter 界面
docbind/theme.py       配色、字体、资源路径
docbind/settings.py    本机偏好设置
docbind/resources/     图标与插图
tests/test_core.py     核心测试
tools/make_assets.py   重新生成图标与插图
build.ps1              打包脚本
build/DocBind.manifest DPI 感知清单
```

## 许可证

[MIT](LICENSE)
