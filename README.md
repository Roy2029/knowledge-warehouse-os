<div align="center">

# Research OS

**面向主题研究与长期记忆的个人知识操作系统**

将网页、B 站视频、小红书图文、知乎文章等碎片化信息导入系统，经过抓取、转写、OCR、摘要、分块、向量化等流水线处理，转化为结构化知识沉淀。支持语义检索、主题聚类、专题学习与 Obsidian 同步。

![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)
![Python](https://img.shields.io/badge/Python-3.11+-blue)
![Node](https://img.shields.io/badge/Node.js-18+-green)

</div>

---

## 目录

- [核心功能](#核心功能)
- [技术栈](#技术栈)
- [快速开始](#快速开始)
- [模型配置](#模型配置)
- [环境变量说明](#环境变量说明)
- [模型接口可插拔](#模型接口可插拔)
- [项目结构](#项目结构)
- [CLI 命令](#cli-命令)
- [运行测试](#运行测试)
- [常见问题](#常见问题)
- [License](#license)

## 核心功能

- **Inbox 导入** — 粘贴 URL 即可导入网页文章、B 站视频、小红书图文笔记，支持多行批量导入
- **Pipeline 处理** — 自动抓取、正文提取、字幕获取、音频转写、图片 OCR、LLM 摘要、文本分块、向量化
- **多平台支持** — B 站（扫码登录、收藏夹一键导入、CC/AI 字幕降级）、小红书（图文 + OCR + 反反爬治理）
- **语义检索** — Embedding 向量检索 + BM25 关键词检索的混合排序（RRF 融合）
- **主题聚类** — 基于 embedding 自动发现主题，接受 / 重命名 / 合并 / 忽略
- **学习模式** — 围绕主题创建专题研究：阅读地图、基于资料范围的问答（带证据引用）、知识笔记、阶段总结
- **Wiki 长期记忆** — LLM 自动生成补丁，经用户审核后沉淀为知识实体页面
- **Obsidian 同步** — 以 `[[wikilinks]]` 双链格式导出 Markdown
- **多 Worker 调度** — 资源感知调度：CPU / GPU 任务分队列，互不阻塞

## 技术栈

| 层 | 技术 |
|---|---|
| 后端框架 | FastAPI + SQLAlchemy 2.x + Alembic |
| 数据库 | SQLite（WAL 模式） |
| 前端 | React 18 + Vite + Tailwind CSS + TanStack Query |
| Pipeline | DB-backed 任务队列 + 多 Worker |
| 检索 | Sentence-Transformer + BM25 混合检索 |
| LLM | OpenAI 兼容 API（DeepSeek / 通义千问 / 自选） |
| Embedding | 本地 bge 模型 或 OpenAI 兼容 API（可插拔） |
| 语音转写 | faster-whisper（本地 CT2 模型） |
| OCR | EasyOCR（GPU 加速，自动下载权重） |
| 爬虫 | trafilatura + curl_cffi + xhs-cli |

## 快速开始

### 环境要求

| 依赖 | 版本 | 说明 |
|---|---|---|
| Python | 3.11+ | 后端运行环境 |
| Node.js | 18+ | 前端构建环境 |
| npm | 9+ | 随 Node.js 安装 |
| GPU（可选） | — | Whisper / EasyOCR 转写与 OCR 加速 |

> Windows 用户：直接双击运行 `start.bat` 即可完成环境检查、依赖安装、数据库初始化和服务启动全流程。这是最快的一键部署方式。

### Windows 一键启动

```bat
:: 在项目根目录双击，或执行：
start.bat
```

脚本会自动完成：环境检查 → 后端依赖安装（`pip install -e ".[dev,video]"`）→ 数据库初始化 → 前端依赖安装（`npm install`）→ 在三个独立窗口启动 API / Worker / 前端，最后打开浏览器。

```bat
:: 停止所有服务
stop.bat
```

> **首次使用前**请先参考下方 [模型配置](#模型配置) 下载模型、[环境变量说明](#环境变量说明) 配置 `.env`，否则语义检索与语音转写等功能无法工作。

### 手动启动（Mac / Linux / 自定义）

#### 1. 克隆与安装后端

```bash
git clone https://github.com/Roy2029/knowledge-warehouse-os.git
cd knowledge-warehouse-os

cd app/backend
# 基础依赖 + 视频转写依赖（faster-whisper 等）
pip install -e ".[video]"
```

#### 2. 配置 .env

```bash
cd ../..   # 回到项目根目录
cp .env.example .env
# 编辑 .env：填入 LLM API Key、模型路径等，见下方【环境变量说明】
```

#### 3. 下载模型

```bash
python scripts/download_models.py   # 国内网络：HF_ENDPOINT=https://hf-mirror.com python ...
```

#### 4. 初始化数据库

```bash
cd app/backend
python -m research_os.cli initdb
```

#### 5. 启动后端

```bash
# 终端 1：API 服务
uvicorn research_os.main:app --host 127.0.0.1 --port 8000

# 终端 2：Pipeline Worker
python -m research_os.cli worker --id 1
```

#### 6. 启动前端

```bash
cd app/frontend
npm install
npm run dev
```

浏览器打开 `http://localhost:5173`，在 Inbox 页面粘贴 URL 导入内容开始使用。

## 模型配置

系统涉及三类开源模型组件。推荐使用仓库提供的下载脚本 `scripts/download_models.py`，或按下面表格手动下载。

| 组件 | 默认模型 | 下载来源 | 用途 | 配置项 |
|---|---|---|---|---|
| Embedding | `BAAI/bge-small-zh-v1.5` | [HuggingFace](https://huggingface.co/BAAI/bge-small-zh-v1.5) | 中文文本向量化 | `RESEARCH_OS_EMBEDDING_LOCAL_MODEL_PATH` |
| Whisper | `Systran/faster-whisper-small` | [HuggingFace](https://huggingface.co/Systran/faster-whisper-small) | 视频 / 音频语音转写 | `RESEARCH_OS_WHISPER_MODEL_DIR` |
| OCR | EasyOCR `ch_sim + en` | 首次运行自动下载 | 小红书图片文字识别 | 无需手动配置 |

### 脚本一键下载

```bash
# 下载全部默认模型
python scripts/download_models.py

# 仅下载某个模型
python scripts/download_models.py --only embedding
python scripts/download_models.py --only whisper

# 自选模型仓库
python scripts/download_models.py --embedding-model BAAI/bge-large-zh-v1.5
python scripts/download_models.py --whisper-model Systran/faster-whisper-large-v3

# 国内网络使用 HuggingFace 镜像
HF_ENDPOINT=https://hf-mirror.com python scripts/download_models.py
```

### 手动下载（HF CLI 方式）

```bash
# Embedding 模型 → 项目根目录 bge-small-zh/
huggingface-cli download BAAI/bge-small-zh-v1.5 --local-dir bge-small-zh

# Whisper 模型 → 项目根目录 models/whisper-small/
huggingface-cli download Systran/faster-whisper-small --local-dir models/whisper-small
```

> Whisper 支持 `tiny / base / small / medium / large-v3`，按显存与精度需求自选，在 `.env` 中通过 `RESEARCH_OS_WHISPER_MODEL_SIZE` 指定，并通过 `RESEARCH_OS_WHISPER_MODEL_DIR` 指向对应本地目录。

## 环境变量说明

所有配置统一从项目根目录的 `.env` 读取（前缀 `RESEARCH_OS_`），复制 `.env.example` 后按需填写即可。

```bash
cp .env.example .env
```

| 变量 | 必填 | 默认值 | 说明 |
|---|---|---|---|
| `RESEARCH_OS_LLM_API_KEY` | 是* | — | LLM API 密钥（DeepSeek / 通义 / OpenAI 等） |
| `RESEARCH_OS_LLM_BASE_URL` | 否 | — | LLM API 地址，如 `https://api.deepseek.com` |
| `RESEARCH_OS_LLM_MODEL` | 否 | `gpt-4o` | LLM 模型名称，如 `deepseek-chat`、`qwen-plus` |
| `RESEARCH_OS_LLM_PROVIDER` | 否 | `openai` | LLM 提供方（OpenAI 兼容协议） |
| `RESEARCH_OS_EMBEDDING_PROVIDER` | 否 | `local` | Embedding 提供方：`local`（本地模型）/ `openai`（API） |
| `RESEARCH_OS_EMBEDDING_API_KEY` | 条件 | — | `openai` 模式下的 Embedding API 密钥 |
| `RESEARCH_OS_EMBEDDING_BASE_URL` | 条件 | — | `openai` 模式下的 Embedding API 地址 |
| `RESEARCH_OS_EMBEDDING_MODEL` | 否 | `bge-small-zh` | Embedding 模型名（本地目录名或 API 模型名） |
| `RESEARCH_OS_EMBEDDING_LOCAL_MODEL_PATH` | 条件 | `./bge-small-zh` | 本地 Embedding 模型目录 |
| `RESEARCH_OS_EMBEDDING_DEVICE` | 否 | 自动 | Embedding 推理设备：`cpu` / `cuda` / `cuda:0` |
| `RESEARCH_OS_COOKIES` | 否 | — | 平台爬取 Cookie（JSON，如 `{"zhihu.com": "..."}`） |
| `RESEARCH_OS_BILIBILI_COOKIE` | 否 | — | B 站登录 Cookie（扫码登录后自动写入） |
| `RESEARCH_OS_XHS_COOKIE` | 否 | — | 小红书 Cookie（管理页手动配置后写入） |
| `RESEARCH_OS_WHISPER_MODEL_DIR` | 条件 | — | Whisper 本地模型目录路径 |
| `RESEARCH_OS_WHISPER_MODEL_SIZE` | 否 | `small` | Whisper 模型规格 |
| `RESEARCH_OS_WHISPER_DEVICE` | 否 | `cuda` | 转写设备：`cuda` / `cpu` |
| `RESEARCH_OS_WHISPER_COMPUTE_TYPE` | 否 | `int8_float16` | 转写计算精度 |
| `RESEARCH_OS_GPU_PARALLEL_LIMIT` | 否 | `1` | GPU 任务最大并行数 |
| `RESEARCH_OS_VIDEO_SUMMARIZE_ENABLED` | 否 | `true` | 是否启用 LLM 视频总结 |
| `RESEARCH_OS_VIDEO_SUMMARIZE_MODEL` | 否 | 空 | 视频总结独立模型（空则用全局 LLM） |
| `RESEARCH_OS_VIDEO_SUMMARIZE_BASE_URL` | 否 | 空 | 视频总结独立 API 地址 |
| `RESEARCH_OS_VIDEO_SUMMARIZE_API_KEY` | 否 | 空 | 视频总结独立 API 密钥 |
| `RESEARCH_OS_EXPORT_DIR` | 否 | `~/Research OS Exports` | Markdown 导出目录 |
| `RESEARCH_OS_CHUNK_SIZE` | 否 | `500` | 文本分块大小 |
| `RESEARCH_OS_CHUNK_OVERLAP` | 否 | `100` | 分块重叠 |

> *标注"是*"的项：纯检索 / 本地运行不填 LLM Key 也能启动，但阅读地图、问答、总结等 LLM 功能不可用。Embedding 的 API Key 仅在 `RESEARCH_OS_EMBEDDING_PROVIDER=openai` 时需要。

## 模型接口可插拔

系统对三类模型接口均做了抽象，支持按需替换模型，无需改代码：

### 1. LLM（OpenAI 兼容协议）

所有 LLM 调用（阅读地图、问答、总结、Wiki 补丁）统一走 [services/llm.py](app/backend/research_os/services/llm.py)。凡是提供 OpenAI 兼容 `/chat/completions` 接口的服务均可接入，例如：

| 服务商 | `BASE_URL` | `MODEL` 示例 |
|---|---|---|
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat`、`deepseek-reasoner` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus`、`qwen-max` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o`、`gpt-4o-mini` |
| Moonshot | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` |
| 本地 Ollama | `http://localhost:11434/v1` | `qwen2.5:7b`、`llama3.1` |
| 本地 vLLM / LM Studio | 自设地址 | 任意已加载模型 |

```env
RESEARCH_OS_LLM_API_KEY=sk-xxxx
RESEARCH_OS_LLM_BASE_URL=https://api.deepseek.com
RESEARCH_OS_LLM_MODEL=deepseek-chat
```

### 2. Embedding（本地 ↔ API 双通道）

在 [services/embedding.py](app/backend/research_os/services/embedding.py) 中按 `RESEARCH_OS_EMBEDDING_PROVIDER` 调度：

- **`local`（默认）** — 加载本地 Sentence-Transformer 模型，推荐中文 `bge` 系列，模型替换只需改 `RESEARCH_OS_EMBEDDING_LOCAL_MODEL_PATH` 指向新目录
- **`openai`** — 调用 OpenAI 兼容 Embedding API，通过 `RESEARCH_OS_EMBEDDING_BASE_URL` / `RESEARCH_OS_EMBEDDING_MODEL` 自选模型（如 `text-embedding-3-small`、`bge-m3` 等）

```env
# 本地模式
RESEARCH_OS_EMBEDDING_PROVIDER=local
RESEARCH_OS_EMBEDDING_LOCAL_MODEL_PATH=./bge-small-zh

# 或 API 模式
RESEARCH_OS_EMBEDDING_PROVIDER=openai
RESEARCH_OS_EMBEDDING_BASE_URL=https://api.openai.com/v1
RESEARCH_OS_EMBEDDING_MODEL=text-embedding-3-small
```

> 更换 Embedding 模型后，已有向量与新模型维度不一致，建议重新导入资料（清空 `chunks` 表并重新 EMBED）。

### 3. 语音转写（faster-whisper）

基于 faster-whisper，模型在首次启动时从 `RESEARCH_OS_WHISPER_MODEL_DIR` 加载。切换规格只需：

```env
RESEARCH_OS_WHISPER_MODEL_SIZE=base        # 更快、更省显存
RESEARCH_OS_WHISPER_MODEL_DIR=./models/whisper-base
```

### 4. 图片 OCR（EasyOCR）

封装于 [services/ocr_service.py](app/backend/research_os/services/ocr_service.py)，首次调用自动下载 `ch_sim + en` 权重，无手动配置项。

## 项目结构

```
.
├── start.bat / stop.bat      # Windows 一键启停
├── scripts/
│   └── download_models.py    # Embedding / Whisper 模型下载引导
├── app/
│   ├── backend/
│   │   ├── research_os/
│   │   │   ├── api/          # REST API 路由（bilibili / xiaohongshu / search / wiki ...）
│   │   │   ├── models/       # SQLAlchemy 数据模型
│   │   │   ├── services/     # Pipeline Engine & 业务服务（llm / embedding / ocr / export ...）
│   │   │   ├── worker/       # Job Handler 实现（fetch / transcribe / summarize / ocr ...）
│   │   │   ├── config.py     # 配置管理（.env 读取）
│   │   │   ├── cli.py        # CLI 入口（initdb / worker）
│   │   │   └── main.py       # FastAPI 应用入口
│   │   └── tests/            # pytest 测试
│   └── frontend/
│       └── src/
│           ├── api/          # API 客户端 & hooks
│           ├── components/   # 通用组件
│           └── pages/        # 页面组件（Inbox / Search / Study / Wiki ...）
```

## CLI 命令

```bash
python -m research_os.cli initdb           # 初始化数据库表
python -m research_os.cli worker --id 1    # 启动 Pipeline Worker
```

## 运行测试

```bash
cd app/backend
pip install -e ".[dev]"
pytest
```

## 常见问题

**Q：语义搜索返回空结果 / 提示模型未找到？**
A：确认已下载 Embedding 模型并配置 `RESEARCH_OS_EMBEDDING_LOCAL_MODEL_PATH` 指向正确目录（见[模型配置](#模型配置)）。

**Q：视频转写一直卡住？**
A：确认 Whisper 模型目录存在、`RESEARCH_OS_WHISPER_DEVICE` 与机器匹配（无 GPU 请设为 `cpu`），并确认 B 站 Cookie 有效（字幕获取依赖登录态）。

**Q：小红书笔记爬取返回 404 / 被风控？**
A：进入 Inbox 页面的小红书区域配置有效 Cookie；系统内置访问治理（随机间隔 + 每日配额），大批量导入请放慢节奏。

**Q：如何更换 LLM 模型？**
A：修改 `.env` 中 `RESEARCH_OS_LLM_BASE_URL` 与 `RESEARCH_OS_LLM_MODEL`，重启 API 服务即可，无需改代码（见[模型接口可插拔](#模型接口可插拔)）。

## License

[MIT](LICENSE)
