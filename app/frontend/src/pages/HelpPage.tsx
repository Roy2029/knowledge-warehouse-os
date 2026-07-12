/**
 * 帮助页面 — 使用流程指南和功能说明。
 */

export default function HelpPage() {
  return (
    <div className="max-w-4xl mx-auto">
      <h1 className="text-2xl font-bold mb-2">使用帮助</h1>
      <p className="text-gray-500 mb-8">Research OS 是一个个人知识操作系统，帮助你收集、理解、组织信息，形成结构化的知识体系。</p>

      {/* 整体流程 */}
      <Section icon="🗺️" title="整体工作流">
        <FlowStep num={1} title="收集资料（Inbox / Library）">
          通过 URL 导入网页文章、视频、本地文件。系统自动完成抓取→解析→分块→向量化。
        </FlowStep>
        <FlowStep num={2} title="组织到 Collection">
          将资料归入不同的 Collection（收藏夹），按主题或项目组织。Collection 等同于一个「研究项目」的资料库。
        </FlowStep>
        <FlowStep num={3} title="发现主题（Topics）">
          在 Collection 中触发聚类分析（KMeans/HDBSCAN），系统自动将相似文档分组、以关键词命名。
        </FlowStep>
        <FlowStep num={4} title="创建 Study 学习项目">
          <strong>这是核心学习入口。</strong>基于 Collection 的文档（或 Topic、或单独 Source）创建 Study，在 Study 内进行深度阅读、问答、总结。
        </FlowStep>
        <FlowStep num={5} title="阅读地图（Reading Map）">
          Study 内生成阅读地图：LLM 分析文档列表，推荐阅读顺序、提取核心概念、预估学习时间。
        </FlowStep>
        <FlowStep num={6} title="知识问答（Q&A）">
          在 Study 资料范围内向 AI 提问。系统用向量检索找到相关 Chunk，由 LLM 基于资料原文回答，并标注引用来源。
        </FlowStep>
        <FlowStep num={7} title="记录知识笔记（Notes）">
          将学习过程中的关键洞察记录为 Knowledge Note（知识单元），包括标题、核心论点、详细说明、置信度。
        </FlowStep>
        <FlowStep num={8} title="阶段总结（Synthesis）">
          LLM 基于全部已确认的 Notes 和阅读地图生成结构化总结：主题概述 → 核心观点 → 资料对比 → 未解决问题 → 后续学习建议。
        </FlowStep>
        <FlowStep num={9} title="输出 Wiki">
          从 Study 的 Notes 和总结生成 Wiki Patch，审批后合并到个人 Wiki 中，形成可检索、可复用的知识体系。
        </FlowStep>
      </Section>

      {/* 核心概念 */}
      <Section icon="📚" title="核心概念">
        <ConceptCard title="Source（资料）" desc="一条 URL 或一个本地文件。是信息的最小导入单元。系统自动抓取、解析、分块、向量化。" />
        <ConceptCard title="Document（文档）" desc="Source 经过解析后生成的内容载体。一个 Source 可生成多个 Document（如视频转写文本、HTML 正文）。" />
        <ConceptCard title="Chunk（文本块）" desc="Document 被切分为 500-600 字的分块，每个 Chunk 有独立的向量 embedding，用于语义检索。" />
        <ConceptCard title="Collection（收藏夹）" desc="Source 的组织容器，等同于一个研究项目或专题。是聚类分析和 Study 创建的基础。" />
        <ConceptCard title="Topic（主题/聚类）" desc="对 Collection 内文档进行 KMeans/HDBSCAN 聚类后自动生成的主题分组，用于发现文档间的隐含关联。" />
        <ConceptCard title="Study Session（学习项目）" desc="核心学习交互场景。围绕一组文档进行阅读、问答、笔记记录、总结。" />
        <ConceptCard title="Knowledge Note（知识笔记）" desc="学习过程中提炼的原子知识单元：一个观点、一条规律、一个发现。可被拒绝、确认、合并到 Wiki。" />
        <ConceptCard title="Wiki（知识库）" desc="结构化的个人知识体系。由 Wiki Pages 组成，支持引文链接、别名、分类、关联页面。可同步到 Obsidian。" />
      </Section>

      {/* 功能指南 */}
      <Section icon="🎯" title="功能详解">
        <details className="mb-3 border rounded-lg">
          <summary className="px-4 py-3 font-medium cursor-pointer hover:bg-gray-50 select-none">
            如何创建第一个 Study？
          </summary>
          <div className="px-4 pb-4 text-sm text-gray-600 space-y-2">
            <p><strong>推荐路径：</strong></p>
            <ol className="list-decimal list-inside space-y-1">
              <li>从 <strong>Inbox</strong> 添加 3+ 条 URL（或导入本地文件）</li>
              <li>将这些 Source 归入一个 <strong>Collection</strong>（切换页面顶部 Collection 下拉或批量迁移）</li>
              <li>进入 <strong>Collections</strong> → 点击 Collection → 触发「发现主题」聚类</li>
              <li>进入 <strong>Study</strong> → 点击「+ 新学习项目」→ 选择 Collection 或 Topic → 创建</li>
              <li>打开新创建的 Study → 生成阅读地图 → 开始问答</li>
            </ol>
            <p><strong>快捷路径（直接基于 Source）：</strong></p>
            <ol className="list-decimal list-inside space-y-1">
              <li>创建 Study 时在「直接添加 Source」中勾选已有资料</li>
              <li>或在 Study 详情页中点击「管理文档」添加 Source</li>
            </ol>
            <p className="text-yellow-700 bg-yellow-50 rounded px-3 py-1.5">
              ⚠️ 注意：只有已完成处理（status=ready）的 Source 才能被添加进 Study，因为问答和总结依赖它们的向量化分块。
            </p>
          </div>
        </details>

        <details className="mb-3 border rounded-lg">
          <summary className="px-4 py-3 font-medium cursor-pointer hover:bg-gray-50 select-none">
            阅读地图（Reading Map）如何使用？
          </summary>
          <div className="px-4 pb-4 text-sm text-gray-600 space-y-2">
            <p>阅读地图是 LLM 基于你 Study 中所有资料生成的<strong>学习导航</strong>：</p>
            <ul className="list-disc list-inside space-y-1">
              <li><strong>推荐阅读顺序：</strong>按优先级从高到低排列所有文档，帮你从入门到深入</li>
              <li><strong>核心概念：</strong>提炼 3-8 个关键概念及其定义，了解这批资料的认知框架</li>
              <li><strong>学习建议：</strong>如何高效使用这批资料的建议</li>
            </ul>
            <p>建议在学习开始前先生成一次，作为导航参考。添加新资料后可重新生成。</p>
          </div>
        </details>

        <details className="mb-3 border rounded-lg">
          <summary className="px-4 py-3 font-medium cursor-pointer hover:bg-gray-50 select-none">
            问答（Q&A）的实现原理
          </summary>
          <div className="px-4 pb-4 text-sm text-gray-600 space-y-2">
            <p>问答遵循 <strong>RAG（检索增强生成）</strong> 模式：</p>
            <ol className="list-decimal list-inside space-y-1">
              <li><strong>语义检索：</strong>将你的问题转为向量，在 Study 范围内所有 Chunk 中计算余弦相似度，取 Top 5</li>
              <li><strong>上下文组装：</strong>将检索到的 5 个 Chunk 及其来源信息拼装为 LLM 上下文</li>
              <li><strong>LLM 生成：</strong>LLM 基于资料原文回答问题，并标注每个论断的引用来源</li>
              <li><strong>置信度：</strong>如果检索结果为空（无相关资料），回答为「资料中未找到相关信息」，置信度为 0</li>
            </ol>
            <p className="text-yellow-700 bg-yellow-50 rounded px-3 py-1.5">
              ⚠️ 当前仅使用向量检索（语义匹配），不包含 BM25 关键词检索。未来版本将支持混合检索。
            </p>
          </div>
        </details>

        <details className="mb-3 border rounded-lg">
          <summary className="px-4 py-3 font-medium cursor-pointer hover:bg-gray-50 select-none">
            阶段总结（Synthesis）的设计理念
          </summary>
          <div className="px-4 pb-4 text-sm text-gray-600 space-y-2">
            <p>阶段总结的目的是帮你<strong>定期回顾和整合学习成果</strong>，而非一次性输出最终结论。</p>
            <p><strong>核心理念：</strong></p>
            <ul className="list-disc list-inside space-y-1">
              <li><strong>催化反思：</strong>通过 AI 的总结，帮助发现自己可能忽略的关联和矛盾</li>
              <li><strong>知识结晶：</strong>将散落的 Notes 编织成结构化的认知框架</li>
              <li><strong>学习节奏：</strong>建议在学习一定量文档、积累一定量 Notes 后触发，作为里程碑回顾</li>
            </ul>
            <p><strong>提示词设计：</strong></p>
            <p>总结的 prompt 向 LLM 输入：</p>
            <ul className="list-disc list-inside space-y-1">
              <li>已确认的 Knowledge Notes（核心论点 + 详细说明）</li>
              <li>资料列表概览</li>
              <li>阅读地图中的核心概念</li>
            </ul>
            <p>LLM 被要求生成 5 个章节：主题概述、核心观点、资料对比、未解决问题、后续学习建议。</p>
            <p className="text-blue-700 bg-blue-50 rounded px-3 py-1.5">
              💡 <strong>最佳实践：</strong>先积累 5-10 条已确认的（accepted）Knowledge Note 再触发总结，效果最佳。
            </p>
          </div>
        </details>

        <details className="mb-3 border rounded-lg">
          <summary className="px-4 py-3 font-medium cursor-pointer hover:bg-gray-50 select-none">
            聚类（Clustering）和命名
          </summary>
          <div className="px-4 pb-4 text-sm text-gray-600 space-y-2">
            <p>聚类算法帮助你在大量文档中发现<strong>隐含的主题结构</strong>：</p>
            <ul className="list-disc list-inside space-y-1">
              <li><strong>KMeans：</strong>经典聚类，自动计算聚类数 = max(2, √n)，可手动指定 k</li>
              <li><strong>HDBSCAN：</strong>密度聚类，自动发现任意形状的 cluster，噪音文档不归属任何主题</li>
            </ul>
            <p><strong>命名方式：</strong>对每个 cluster 内的文档内容做 jieba 分词 + TF-IDF 关键词提取（自动过滤停用词），取 Top 3 关键词以顿号连接。</p>
            <p className="text-blue-700 bg-blue-50 rounded px-3 py-1.5">
              💡 聚类是纯本地无监督算法，不需要 LLM。即使 LLM 未配置也能使用。
            </p>
          </div>
        </details>

        <details className="mb-3 border rounded-lg">
          <summary className="px-4 py-3 font-medium cursor-pointer hover:bg-gray-50 select-none">
            搜索策略选择
          </summary>
          <div className="px-4 pb-4 text-sm text-gray-600 space-y-2">
            <ul className="list-disc list-inside space-y-1">
              <li><strong>混合检索（Hybrid）：</strong>默认，结合向量语义检索 + BM25 关键词检索，通过 RRF（Reciprocal Rank Fusion）融合排序。适合大多数场景。</li>
              <li><strong>向量检索（Vector）：</strong>仅使用 embedding 余弦相似度，适合语义模糊、概念相近的查询。</li>
              <li><strong>关键词检索（BM25）：</strong>仅使用 jieba 分词 + BM25 评分，适合精准的关键词匹配。</li>
            </ul>
          </div>
        </details>
      </Section>

      {/* 配置说明 */}
      <Section icon="⚙️" title="配置说明">
        <div className="space-y-3 text-sm">
          <ConfigItem env="RESEARCH_OS_LLM_API_KEY" desc="LLM API Key（DeepSeek / OpenAI 等），用于阅读地图、问答、总结、Wiki 生成" />
          <ConfigItem env="RESEARCH_OS_LLM_BASE_URL" desc="LLM API 地址（可选，默认 OpenAI 官方）" />
          <ConfigItem env="RESEARCH_OS_LLM_MODEL" desc="LLM 模型名称，默认 gpt-4o" />
          <ConfigItem env="RESEARCH_OS_COOKIES" desc='爬取 Cookie，JSON 格式: {"zhihu.com": "cookie_str"}' />
          <ConfigItem env="RESEARCH_OS_WHISPER_MODEL_DIR" desc="Whisper 本地模型路径（可选，用于视频语音转写）" />
          <ConfigItem env="RESEARCH_OS_WHISPER_HF_ENDPOINT" desc="HuggingFace 镜像，如 https://hf-mirror.com" />
        </div>
      </Section>

      {/* FAQ */}
      <Section icon="❓" title="常见问题">
        <details className="mb-2 border rounded-lg">
          <summary className="px-4 py-3 text-sm font-medium cursor-pointer hover:bg-gray-50 select-none">
            添加资料后为什么不能立即用于 Study？
          </summary>
          <div className="px-4 pb-4 text-xs text-gray-500">
            Source 需要经过完整的 pipeline 处理（抓取→解析→分块→向量化）后才能使用。在 Processing 页面查看进度，等待状态变为 "ready"。
          </div>
        </details>
        <details className="mb-2 border rounded-lg">
          <summary className="px-4 py-3 text-sm font-medium cursor-pointer hover:bg-gray-50 select-none">
            为什么问答返回「资料中未找到相关信息」？
          </summary>
          <div className="px-4 pb-4 text-xs text-gray-500">
            说明你 Study 中的资料与此问题不相关（语义检索得分过低），或 Study 中还没有已索引的文档。尝试换一种问法，或确保 Study 中有足够的 ready 状态的 Source。
          </div>
        </details>
        <details className="mb-2 border rounded-lg">
          <summary className="px-4 py-3 text-sm font-medium cursor-pointer hover:bg-gray-50 select-none">
            聚类后名称看起来很乱？
          </summary>
          <div className="px-4 pb-4 text-xs text-gray-500">
            聚类命名基于 TF-IDF 关键词提取（已过滤常见停用词）。如果命名不理想，可以手动在 Topics 页面重命名 Topic。
          </div>
        </details>
        <details className="mb-2 border rounded-lg">
          <summary className="px-4 py-3 text-sm font-medium cursor-pointer hover:bg-gray-50 select-none">
            视频转写失败怎么办？
          </summary>
          <div className="px-4 pb-4 text-xs text-gray-500">
            检查是否安装了 faster-whisper（pip install faster-whisper），以及网络是否能访问 HuggingFace Hub。在国内建议设置 RESEARCH_OS_WHISPER_HF_ENDPOINT=https://hf-mirror.com 或使用本地模型路径。
          </div>
        </details>
      </Section>

      <div className="text-center text-xs text-gray-300 mt-12 mb-8">
        Research OS — 让知识管理回归系统化
      </div>
    </div>
  );
}

/* ---- Mini components ---- */

function Section({ icon, title, children }: { icon: string; title: string; children: React.ReactNode }) {
  return (
    <section className="mb-8">
      <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">
        <span>{icon}</span> {title}
      </h2>
      <div className="space-y-3">{children}</div>
    </section>
  );
}

function FlowStep({ num, title, children }: { num: number; title: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3 border rounded-lg px-4 py-3 hover:bg-gray-50 transition-colors">
      <span className="text-lg font-bold text-blue-500 shrink-0 w-8 text-center">{num}</span>
      <div>
        <h4 className="text-sm font-medium">{title}</h4>
        <p className="text-xs text-gray-500 mt-0.5">{children}</p>
      </div>
    </div>
  );
}

function ConceptCard({ title, desc }: { title: string; desc: string }) {
  return (
    <div className="border rounded-lg px-4 py-3 hover:bg-gray-50 transition-colors">
      <h4 className="text-sm font-medium">{title}</h4>
      <p className="text-xs text-gray-500 mt-0.5">{desc}</p>
    </div>
  );
}

function ConfigItem({ env, desc }: { env: string; desc: string }) {
  return (
    <div className="border rounded-lg px-4 py-2">
      <code className="text-xs bg-gray-100 px-1.5 py-0.5 rounded text-blue-700">{env}</code>
      <p className="text-xs text-gray-500 mt-1">{desc}</p>
    </div>
  );
}
