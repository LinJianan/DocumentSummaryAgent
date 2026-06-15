# Document Summary Agent

一个本地运行的 Python 3.11 PDF 文档分析助手。它可以上传 PDF、解析并缓存文本和资源、向 OpenAI 兼容接口提问，并把回答导出为 `txt`、`md` 或 `html` 等文件。

## 功能

- 仅支持 PDF，后续可以扩展到其他文档类型。
- 上传 PDF 时自动解析，重复上传同一个文件会跳过解析。
- 解析结果保存在本地 `data/library/`，该目录已被 git 忽略。
- 对话记录保存在本地 `data/conversations/`，每个对话都有独立 ID。
- 使用 OpenAI API 兼容接口，可配置 `api_key`、`base_url` 和 `model`。
- 默认提供浏览器网页界面，也保留 Win11 可用的 Tkinter 图形界面。
- 内置简单 MCP 风格读写工具：`ls`、`cat`、`head`、`tail`、`write`，工具调用会记录名称、参数和输出。
- 代码位于 `src/`，文档位于 `docs/`。

## 环境准备

本项目按 Python `3.11.6` 设计。

```powershell
pip install -r requirements.txt
```

## 配置

复制示例配置：

```powershell
Copy-Item config\config.example.toml config\config.toml
```

然后编辑 `config/config.toml`：

```toml
[openai]
api_key = "你的 API Key"
base_url = "https://api.openai.com/v1"
model = "gpt-4.1-mini"

[app]
data_dir = "data/library"
export_dir = "exports"
conversation_dir = "data/conversations"
```

`config/config.toml` 已加入 `.gitignore`，不会提交到 git。`base_url` 可以换成任何 OpenAI API 兼容服务地址。

## 运行

默认启动网页界面：

```powershell
python -m src
```

程序会监听 `http://127.0.0.1:8765` 并自动打开浏览器。也可以手动指定地址和端口：

```powershell
python -m src --host 127.0.0.1 --port 8765
```

如果不想自动打开浏览器：

```powershell
python -m src --no-open
```

如果要启动传统 Tkinter 桌面界面：

```powershell
python -m src --gui
```

打开界面后：

1. 点击“上传 PDF”。
2. 等待状态栏显示解析完成。
3. 输入问题并点击“提问”。
4. 左侧“历史对话”可以加载已有会话继续提问。
5. 如需保存回答，填写文件名并点击“导出回答”。

导出的文件默认保存在 `exports/`，该目录也已被 git 忽略。

## 开发

VS Code / Pylance 可以直接读取 `pyrightconfig.json`。项目启用了严格类型检查：

```powershell
pyright
```

更多设计说明见 [docs/architecture.md](docs/architecture.md)。
