# Research OS

面向主题研究和长期记忆的个人知识操作系统。

将网页、B 站视频、知乎文章等碎片化信息导入系统，经过提取、转写、摘要、分块、向量化等一系列 Pipeline 处理，转化为结构化的知识沉淀。支持主题聚类、语义搜索、阅读学习与 Obsidian 同步。

## 功能

- **Inbox 导入** — 粘贴 URL 即可导入网页、B 站视频、知乎内容
- **Pipeline 处理** — 自动抓取、正文提取、字幕获取、音频转写、摘要生成、文本分块、向量化
- **语义搜索** — 基于 Embedding + BM25 混合检索，支持全文搜索与向量搜索
- **主题聚类** — 对已处理文档自动聚类，发现主题
- **学习模式** — 在 Collection 内进行阅读学习，创建知识笔记
- **Wiki 知识库** — 标记、管理关键概念，建立知识网络
- **Obsidian 同步** — 将笔记与文档导出到 Obsidian 知识库
- **B 站集成** — 收藏夹导入、视频摘要、字幕提取
- **多 Worker** — 支持并行任务处理，资源调度

## 快速开始

### 环境要求

- Python 3.11+
- Node.js 18+
- npm 9+

### 一键启动

```bash
# Windows 双击运行
start.bat
```

脚本自动检查环境、安装依赖、初始化数据库，并在三个独立窗口中启动 API、Worker 和前端，最后打开浏览器。

停止：运行 `stop.bat` 或关闭三个服务窗口。

### 手动启动

#### 1. 后端

```bash
cd app/backend

# 安装依赖
pip install -e ".[dev]"

# 初始化数据库
research-os initdb

# 启动 API 服务
uvicorn research_os.main:app --host 127.0.0.1 --port 8000 --reload

# 启动 Worker（另开终端）
research-os worker --id 1
```

#### 2. 前端

```bash
cd app/frontend

npm install
npm run dev
```

#### 3. 使用

浏览器打开 `http://localhost:5173`，在 Inbox 页面粘贴 URL 导入内容。

### CLI 命令

```bash
research-os initdb             # 初始化数据库
research-os worker --id 1      # 启动 Pipeline Worker
```

## 技术栈

| 层 | 技术 |
|---|---|
| 后端框架 | FastAPI + SQLAlchemy 2.x + Alembic |
| 数据库 | SQLite |
| 前端 | Vite + React + React Router + TanStack Query + Tailwind CSS |
| Pipeline | DB-backed 任务队列 + 多 Worker |
| 检索 | Sentence-Transformer + BM25 混合检索 |
| 摘要/LLM | 支持 DeepSeek、通义千问等多种 API |
| 音频转写 | faster-whisper（本地） |
| 正文提取 | trafilatura |

## 项目结构

```
app/
├── backend/
│   └── research_os/
│       ├── api/          # REST API 路由
│       ├── models/       # SQLAlchemy 数据模型
│       ├── services/     # Pipeline Engine & 业务服务
│       ├── worker/       # Job Handler 实现
│       ├── main.py       # FastAPI 应用入口
│       ├── config.py     # 配置管理
│       └── cli.py        # CLI 入口
├── frontend/
│   └── src/
│       ├── api/          # API 客户端 & hooks
│       ├── components/   # 通用组件
│       └── pages/        # 页面组件
└── ...
```

## 环境变量

复制 `.env.example` 并配置以下项：

关键配置（参见 `.env`）：

| 变量 | 说明 |
|---|---|
| `RESEARCH_OS_LLM_API_KEY` | LLM API 密钥 |
| `RESEARCH_OS_LLM_MODEL` | 模型名称 |
| `RESEARCH_OS_BILIBILI_COOKIE` | B 站登录 Cookie |
| `RESEARCH_OS_WHISPER_MODEL_DIR` | Whisper 本地模型路径 |

## License

MIT
