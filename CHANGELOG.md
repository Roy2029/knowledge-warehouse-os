# Changelog

本项目依据 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 维护，版本号遵循语义化版本。历史阶段依据 openspec 归档整理，同类型变更已合并，日期为各阶段最后一次变更日期。

## [0.9.0] - 2026-08-14

### 新增
- 小红书笔记 LLM 总结：`MERGE_XHS` 后级联 `SUMMARIZE`，将图文笔记提炼为结构化摘要，与 B 站视频渠道能力对齐
- 小红书反反爬访问治理（Governor）：主站 / CDN 双通道限流、随机间隔节奏、每日与时段配额、风控信号识别与整批暂停、Cookie 失效通知
- 传输层伪装：`curl_cffi` Chrome 指纹 + UA 轮换池，替代 httpx 直连

### 改进
- OCR 引擎由 PaddleOCR 切换为 EasyOCR（GPU 加速中文 + 英文识别，首次运行自动下载权重）
- `transformers` 5.x 与 torchaudio CUDA 版本不匹配的兼容补丁

### 修复
- B 站多 P 视频字幕 / 标题错乱：`FETCH_SUBTITLE` 复用 FETCH 阶段已解析的 CID，消除冗余 API 调用的不稳定因素
- 小红书爬取被反爬检测导致批量失败的问题

## [0.8.0] - 2026-07-26

### 新增
- 小红书图文笔记流水线：`FETCH_XHS`（爬取正文与图片）→ `OCR_XHS`（图片文字识别）→ `MERGE_XHS`（合并为可检索文档）
- 小红书 Cookie 管理 API：手动配置、验证、清除
- xhs-cli 集成：以子进程方式抓取笔记，作为最高优先级策略，大幅提升稳定性与速度
- URL 自动识别 `xiaohongshu.com/explore/` 链接

### 修复
- Asset ID 收集顺序导致 OCR 收到 None 的问题

## [0.7.0] - 2026-06-24

### 新增
- B 站扫码登录（Passport API，Cookie 持久化）与收藏夹一键导入
- 视频转写后 LLM 总结：结构化 Markdown 笔记（标题、章节、关键观点、AI 总结）
- 超长视频 token 预算分段 + 迭代合并 + 断点恢复
- 字幕三阶段降级：CC 字幕 → AI 字幕 → Whisper 转写，成功即停止
- Worker 资源感知调度：CPU / GPU 任务分队列，GPU 按显存限制并行度

### 改进
- Whisper 本地模型优先，不再实时从 HF Hub 下载；支持 small / base 切换
- SQLite 并发优化：WAL 日志模式、30s 连接超时、Search 操作重试

### 修复
- B 站批量转写卡死：Cookie 跨进程同步、TRANSCRIBE 锁超时缩短、GPU 任务被 CPU 饿死的公平调度
- 去除转写文本中的 `[秒s - 秒s]` 时间轴标记

## [0.6.0] - 2026-06-20

### 新增
- Source / Collection Markdown 导出（YAML frontmatter、单个与批量、按 Collection 扁平目录）
- 导出目录前端设置入口与"打开文件夹"入口

### 修复
- 阅读地图对 40 篇文档返回空结果：Schema 子模型重构、空输出校验、LLM 输出示例注入

## [0.4.0] - 2026-06-18

### 新增
- BM25 关键词检索与向量检索混合排序（RRF 融合）
- 本地文件夹批量导入为 Collection 资料
- Library 批量管理：改名、批量删除 / 迁移、排序、筛选
- Q&A 混合检索策略（vector / bm25 / hybrid）与帮助页面
- 聚类命名中文停用词过滤（159 词）

### 改进
- Whisper 转写 GPU 加速（cuda + int8_float16）
- 视频模型支持本地路径与 HF 镜像

## [0.2.0] - 2026-06-16

### 新增
- Collection 详情页与完整 CRUD（增删 Source、删除 Collection）
- 多行批量 URL 导入
- 视频音频提取与 faster-whisper 语音转写

### 修复
- 204 响应解析崩溃导致删除静默失败；Source 无删除能力；Study 删除按钮被状态锁死
- 视频 URL 自动类型检测（B 站 BV 号识别）
- SourceDetailPage 智能返回、Topic 聚类簇展开

## [0.1.0] - 2026-06-15

### 新增
- URL → Document 摄入流水线（trafilatura 正文提取、失败重试、Processing Monitor UI）
- DB-backed Pipeline Engine：`pipeline_jobs` 任务队列 + 多 Worker，级联自动触发
- 文本分块（Chunk）与 Embedding 生成（本地模型或 OpenAI 兼容 API）
- 语义搜索 API 与前端页面（余弦相似度）
- 主题聚类：基于已有 embedding 自动发现主题，支持接受 / 重命名 / 合并 / 忽略
- 专题学习工作台：阅读地图、基于资料范围的问答（带证据引用）、Knowledge Note 管理、阶段总结
- Wiki 长期记忆：LLM 生成补丁 + 用户审核机制
- Obsidian 同步：`[[wikilinks]]` Markdown 双链导出
- 通用 LLM 服务层：OpenAI 兼容 API 抽象，结构化 JSON 输出
