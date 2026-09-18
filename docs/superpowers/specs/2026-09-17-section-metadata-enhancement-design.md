# 章节元数据自动提取与检索增强设计文档

**日期**: 2026-09-17
**作者**: Claude
**状态**: 设计完成，待实施

---

## 1. 概述

### 1.1 目标

在文档解析时，自动提取章节结构化元数据（层级、标题、关键词、摘要），绑定到 chunk 中，用于：
- 元数据过滤检索
- 提高检索相关性
- 增强导航式检索
- 优化结果展示

### 1.2 背景与动机

当前系统已有的章节信息：
- `section_path`（章节路径，如 "第一章 > 1.1 概述"）
- `clause_title`（条款标题）

但缺少：
- 章节层级信息
- 父子章节关系
- 章节关键词和摘要

这些信息对检索质量至关重要。

---

## 2. 数据库设计

### 2.1 新建 `section_metadata` 表

```sql
CREATE TABLE section_metadata (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tree_node_id UUID REFERENCES doc_tree_nodes(id) ON DELETE SET NULL,

    -- 章节信息
    level INT NOT NULL,                    -- 章节层级（1=章，2=节，3=条）
    title TEXT NOT NULL,                   -- 章节标题
    parent_section_id UUID REFERENCES section_metadata(id) ON DELETE SET NULL,

    -- 关键词和摘要
    keywords TEXT[] DEFAULT '{}',          -- 规则提取的关键词数组
    summary TEXT,                          -- LLM 生成的摘要（异步填充）
    summary_model TEXT,                    -- 生成摘要的模型名称

    -- 元数据
    metadata JSONB DEFAULT '{}',           -- 其他扩展字段（如章节类型、重要程度）

    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- 索引
CREATE INDEX idx_section_metadata_document ON section_metadata(document_id);
CREATE INDEX idx_section_metadata_tree_node ON section_metadata(tree_node_id);
CREATE INDEX idx_section_metadata_keywords ON section_metadata USING GIN(keywords);
CREATE INDEX idx_section_metadata_level ON section_metadata(level);
CREATE INDEX idx_section_metadata_doc_level ON section_metadata(document_id, level);
CREATE INDEX idx_section_metadata_title_fts ON section_metadata USING gin(to_tsvector('simple', title));
CREATE INDEX idx_section_metadata_summary_fts ON section_metadata USING gin(to_tsvector('simple', summary));
```

### 2.2 修改 `chunks` 表

```sql
-- 添加外键关联
ALTER TABLE chunks
ADD COLUMN section_metadata_id UUID REFERENCES section_metadata(id) ON DELETE SET NULL;

-- 索引
CREATE INDEX idx_chunks_section_metadata ON chunks(section_metadata_id);
```

### 2.3 数据关系

```
documents (1) ─── (N) section_metadata (1) ─── (N) chunks
                            │
                            └── (1) doc_tree_nodes (可选关联)
```

**优势**：
- 元数据独立存储，避免冗余
- 同一章节的多个 chunk 共享元数据
- 支持 JOIN 查询，性能高效
- 便于更新（更新摘要只需修改一条记录）

---

## 3. 解析流程设计

### 3.1 增强的解析管线流程

```
文档上传
    ↓
1. 解析文档（PDF/DOCX/MD Parser）
    ↓
2. 构建文档树（TreeBuilder）
    ↓
3. 创建章节元数据（SectionMetadataService）←─────┐
    ↓                    │ 异步执行
4. 分块（Chunker）      │
    ↓                    │
5. 向量化（Embedder）    LLM 生成摘要 ───┘
    ↓
完成
```

### 3.2 核心步骤详解

#### 步骤 3：创建章节元数据

**服务类**: `SectionMetadataService`

**职责**：
1. 为文档树的每个节点创建元数据记录
2. 提取章节关键词（规则提取）
3. 维护父子章节关系
4. 触发异步摘要生成

**关键词提取策略**：
- 使用 jieba 分词 + TF-IDF
- 从标题和章节内容中提取 Top-5 关键词
- 过滤停用词

**示例**：
```python
keywords = jieba.analyse.extract_tags(
    "财务报表分析 本章节介绍财务报表的基本概念...",
    topK=5
)
# 结果: ['财务', '报表', '分析', '概念', '介绍']
```

#### 步骤 5：异步 LLM 生成摘要

**任务**: `section_summary_task.py`（ARQ worker）

**流程**：
1. 查询所有 `summary` 为空的章节元数据
2. 获取该章节关联的所有 chunks
3. 批量调用 LLM 生成摘要（100 字以内）
4. 更新 `summary` 和 `summary_model` 字段

**优化策略**：
- 并发控制（Semaphore 限制最多 3 个并发）
- 失败重试（加入重试队列）
- 长度限制（章节内容截取前 2000 字）

### 3.3 分块器改造

**修改点**：
- 分块时绑定 `section_metadata_id`
- 维护 `section_path` 和 `element_id` 的映射关系

**示例**：
```python
chunk = {
    'doc_id': doc_id,
    'kb_id': kb_id,
    'content': elem.content,
    'section_metadata_id': metadata_id,  # 新增字段
    'metadata': {
        'element_id': elem.element_id,
        'section_path': elem.section_path,
    }
}
```

---

## 4. 检索增强设计

### 4.1 检索请求 Schema 扩展

```python
class RetrievalRequest(BaseModel):
    kb_id: str
    query: str
    top_k: int = 10
    method: str = "hybrid"

    # 章节元数据过滤（新增）
    section_filters: Optional[Dict[str, Any]] = None
    # 示例：
    # {
    #     "level": 2,              # 只检索二级章节
    #     "keywords": ["财务"],     # 关键词包含"财务"
    #     "title_contains": "报表"  # 标题包含"报表"
    # }

    rerank_enabled: bool = True
    navigation_enabled: bool = True
```

### 4.2 向量检索增强

**核心改进**：JOIN `section_metadata` 表

**SQL 示例**：
```sql
WITH filtered_chunks AS (
    SELECT
        c.id, c.content, c.page_number,
        sm.id as section_metadata_id,
        sm.level, sm.title, sm.keywords, sm.summary
    FROM chunks c
    JOIN section_metadata sm ON c.section_metadata_id = sm.id
    WHERE c.kb_id = :kb_id
      AND (:level IS NULL OR sm.level = :level)
      AND (:keywords IS NULL OR sm.keywords @> :keywords::text[])
      AND (:title_pattern IS NULL OR sm.title LIKE :title_pattern)
)
SELECT * FROM filtered_chunks
ORDER BY vector_score DESC
LIMIT :top_k
```

**优势**：
- 先通过章节元数据过滤，缩小检索范围
- 支持 GIN 索引加速关键词查询
- 一次性获取完整元数据，减少 N+1 查询

### 4.3 增强的重排序

**策略**：拼接章节摘要到 chunk 内容

**示例**：
```python
doc_text = f"[章节摘要] {section_summary}\n\n[内容] {chunk_content}"
```

**优势**：
- 摘要提供章节级语义信息
- 提高重排序准确性
- 特别适合短 chunk（摘要比 chunk 内容更丰富）

### 4.4 增强的导航式检索

**策略**：利用章节元数据智能识别范围

**流程**：
1. 统计 Top-5 结果所属的章节
2. 如果 60% 以上属于同一章节 → 限定检索范围
3. 包含该章节及其所有子章节

**示例**：
```python
# Top-5 中有 4 个属于 "财务报表" 章节
# confidence = 4/5 = 0.8 > 0.6
# → 后续检索限定在 "财务报表" 及其子章节
```

**优势**：
- 更精准的范围识别
- 支持层级导航（父章节包含子章节）
- 避免误识别

### 4.5 检索结果格式化

```python
class RetrievalCandidate(BaseModel):
    rank: int
    chunk_id: str
    document_id: str
    content: str

    # 章节元数据（新增）
    section_metadata: Optional[SectionMetadataInfo] = None

class SectionMetadataInfo(BaseModel):
    section_id: str
    level: int
    title: str
    keywords: List[str]
    summary: Optional[str] = None
    parent_section: Optional[str] = None  # 父章节标题
```

---

## 5. 实现细节

### 5.1 文件结构

```text
backend/app/
├── models/
│   └── section_metadata.py          # 新增
├── schemas/
│   └── section_metadata.py          # 新增
├── services/
│   └── section_metadata_service.py  # 新增
├── core/parser/
│   ├── chunker.py                   # 修改
│   └── tree_builder.py              # 修改
├── worker/tasks/
│   └── section_summary_task.py      # 新增
├── core/retrieval/
│   ├── hybrid_search.py             # 修改
│   └── navigation.py                # 修改
└── alembic/versions/
    └── xxx_add_section_metadata.py  # 新增
```

### 5.2 ORM 模型

**文件**: `backend/app/models/section_metadata.py`

**关键字段**：
- `document_id`: 所属文档（级联删除）
- `tree_node_id`: 关联的文档树节点
- `parent_section_id`: 父章节 ID
- `level`: 章节层级
- `title`: 章节标题
- `keywords`: 关键词数组
- `summary`: LLM 生成的摘要
- `summary_model`: 生成摘要的模型

**关系映射**：
- `document`: 多对一（Document）
- `tree_node`: 多对一（TreeNode）
- `parent_section`: 自引用（SectionMetadata）
- `chunks`: 一对多（Chunk）

### 5.3 服务层

**文件**: `backend/app/services/section_metadata_service.py`

**核心方法**：
- `create_section_metadata()`: 创建章节元数据
- `_extract_keywords()`: 提取关键词
- `_fill_parent_relations()`: 填充父子关系
- `update_summary()`: 更新摘要

### 5.4 ARQ 任务

**文件**: `backend/app/worker/tasks/section_summary_task.py`

**任务**: `generate_section_summaries(document_id: str)`

**职责**：
- 异步生成摘要
- 并发控制（最多 3 个并发）
- 失败重试

### 5.5 性能优化

#### 索引策略

```sql
-- GIN 索引支持关键词包含查询
CREATE INDEX idx_section_metadata_keywords
ON section_metadata USING GIN(keywords);

-- 复合索引支持多条件过滤
CREATE INDEX idx_section_metadata_doc_level
ON section_metadata(document_id, level);

-- 全文检索索引
CREATE INDEX idx_section_metadata_title_fts
ON section_metadata USING gin(to_tsvector('simple', title));
```

#### LLM 调用优化

- **并发控制**: Semaphore 限制最多 3 个并发
- **批量处理**: 使用 `asyncio.gather` 批量调用
- **失败重试**: 异常捕获后加入重试队列
- **长度限制**: 章节内容截取前 2000 字

---

## 6. 测试策略

### 6.1 单元测试

**测试文件**: `backend/tests/test_section_metadata_service.py`

**测试用例**：
- `test_create_section_metadata`: 测试创建章节元数据
- `test_extract_keywords`: 测试关键词提取
- `test_parent_relation`: 测试父子章节关系

### 6.2 集成测试

**测试文件**: `backend/tests/test_retrieval_with_section_metadata.py`

**测试用例**：
- `test_retrieval_with_section_filter`: 测试章节元数据过滤检索
- `test_navigation_with_section_metadata`: 测试导航式检索
- `test_rerank_with_summary`: 测试重排序

### 6.3 性能测试

**测试场景**：
- 1000 个章节的文档解析性能
- 10 万个 chunk 的检索性能
- LLM 调用的并发性能

---

## 7. 实施计划

### 7.1 实施步骤

1. **创建数据库迁移**（`alembic revision`）
2. **实现 ORM 模型**（`SectionMetadata`）
3. **实现服务层**（`SectionMetadataService`）
4. **修改 TreeBuilder**（提取关键词）
5. **修改 Chunker**（绑定元数据）
6. **实现 ARQ 任务**（异步生成摘要）
7. **修改检索服务**（JOIN 元数据、增强检索）
8. **编写测试**（单元测试 + 集成测试）
9. **验证端到端流程**
10. **提交代码**

### 7.2 预估工作量

| 步骤 | 预估时间 | 备注 |
|------|---------|------|
| 数据库迁移 | 0.5 天 | 包含索引创建 |
| ORM 模型 | 0.5 天 | 包含关系映射 |
| 服务层 | 1 天 | 包含关键词提取 |
| Parser 改造 | 1 天 | TreeBuilder + Chunker |
| ARQ 任务 | 0.5 天 | 异步摘要生成 |
| 检索增强 | 1.5 天 | JOIN + 导航 + 重排序 |
| 测试编写 | 1 天 | 单元 + 集成 |
| 端到端验证 | 0.5 天 | 全流程测试 |
| **总计** | **6.5 天** | |

---

## 8. 风险与缓解

### 8.1 技术风险

| 风险 | 影响 | 缓解措施 |
|------|------|---------|
| LLM API 限流 | 摘要生成延迟 | 并发控制 + 重试机制 |
| 关键词提取质量低 | 检索准确性下降 | 优化分词策略 + 停用词过滤 |
| 大文档解析慢 | 用户体验差 | 异步处理 + 进度通知 |

### 8.2 数据风险

| 风险 | 影响 | 缓解措施 |
|------|------|---------|
| 迁移失败 | 数据不一致 | 备份数据库 + 回滚脚本 |
| 元数据缺失 | 检索结果不完整 | 默认值 + 空值处理 |

---

## 9. 未来扩展

### 9.1 短期（Phase 2）

- 支持章节类型识别（章/节/条/款）
- 支持章节重要程度标记
- 支持用户自定义元数据字段

### 9.2 中期（Phase 3）

- 支持多语言关键词提取
- 支持章节语义向量化
- 支持跨文档章节关联

### 9.3 长期（Phase 4）

- 支持章节级别的权限控制
- 支持章节版本管理
- 支持章节级别的协同编辑

---

## 10. 参考资料

- [jieba 中文分词](https://github.com/fxsjy/jieba)
- [PostgreSQL GIN 索引](https://www.postgresql.org/docs/current/gin.html)
- [LangChain Chat Models](https://python.langchain.com/docs/modules/model_io/chat/)
- [ARQ 异步任务](https://arq-docs.helpmanual.io/)

---

## 附录 A：关键词提取算法

### A.1 TF-IDF 算法

```python
import jieba.analyse

def extract_keywords_tfidf(text: str, top_k: int = 5) -> List[str]:
    """使用 TF-IDF 提取关键词"""
    keywords = jieba.analyse.extract_tags(
        text,
        topK=top_k,
        withWeight=False
    )
    return keywords
```

### A.2 TextRank 算法

```python
import jieba.analyse

def extract_keywords_textrank(text: str, top_k: int = 5) -> List[str]:
    """使用 TextRank 提取关键词"""
    keywords = jieba.analyse.textrank(
        text,
        topK=top_k,
        withWeight=False
    )
    return keywords
```

---

## 附录 B：LLM 摘要生成 Prompt

### B.1 章节摘要 Prompt

```
请为以下章节生成一段简短摘要（100字以内）：

章节标题：{title}

章节内容：
{content}

摘要：
```

### B.2 多章节摘要 Prompt

```
请为以下多个章节生成一段综合摘要（200字以内）：

章节1：{title1}
内容：{content1}

章节2：{title2}
内容：{content2}

...

综合摘要：
```

---

**文档结束**