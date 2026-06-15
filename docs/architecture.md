# 架构说明

这是一个本地优先的小型 PDF 文档分析 Agent。PDF 会先在本地解析并缓存，之后再把解析后的文本交给 OpenAI 兼容接口回答问题。

## 模块

- `src/web_app.py`：默认启动的网页界面和本地 HTTP API，用来上传 PDF、提问、加载历史对话和导出回答。
- `src/gui.py`：可选的 Tkinter 桌面界面，通过 `python -m src --gui` 启动。
- `src/conversation.py`：用 JSON 文件保存对话消息和工具调用记录。
- `src/pdf_parser.py`：解析 PDF 文本，并在 `pypdf` 能识别时提取内嵌图片资源。
- `src/library.py`：把解析后的文档存到 `data/library/<sha256>/`。该目录已被 git 忽略。
- `src/agent.py`：构造包含文档内容的提示词，并调用 OpenAI 兼容模型客户端。
- `src/tools.py`：MCP 风格的本地读写工具，包含 `ls`、`cat`、`head`、`tail` 和 `write`。
- `src/llm.py`：对官方 OpenAI Python 客户端做了一层很薄的封装。

## 存储格式

每个 PDF 使用源文件的 SHA-256 作为唯一 ID：

- `metadata.json`：标题、源文件名、页数和哈希值。
- `pages.json`：按页保存的解析文本。
- `resources.json`：解析出的非文本资源。
- `full_text.txt`：方便检索和调试的完整纯文本副本。
- 原始 PDF 副本：和解析结果放在同一个目录下。

如果再次上传同一个 PDF，对应的 SHA-256 目录已经存在，程序会跳过解析，直接使用已有缓存。

对话记录保存在 `data/conversations/<conversation_id>.json`：

- `conversation_id`：对话唯一 ID，使用随机 UUID。
- `messages`：用户和助手消息，按时间追加。
- `tool_calls`：本地工具调用记录，包含 `tool_name`、`arguments`、`output` 和时间。
- `document_id`：该对话绑定的 PDF 哈希 ID。

## Agent 行为

PDF 解析发生在调用模型之前。模型收到的是已经解析好的文本，以及一段简短的指令：尽量基于文档内容回答，如果文档证据不足就明确说明。

应用内部也暴露了一组简单的本地文件工具，所以回答可以导出为 `txt`、`md` 或 `html` 等文件。

当前版本的工具调用主要发生在导出回答时，`write` 调用会被记录到对应会话中。后续如果让模型自动选择工具，也可以复用同一套记录结构。

## 启动模式

默认命令 `python -m src` 会启动本地网页界面，监听 `127.0.0.1:8765` 并自动打开浏览器。网页服务使用 Python 标准库的 `ThreadingHTTPServer`，不需要额外 Web 框架。

如果需要桌面界面，可以使用 `python -m src --gui` 启动 Tkinter 版本。
