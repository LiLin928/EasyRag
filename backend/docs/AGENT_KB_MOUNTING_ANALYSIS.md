# 智能体挂载知识库问题分析与解决方案

## 📊 当前问题分析

### 问题1：数据模型设计不合理

**当前实现**:
```python
class Agent:
    docs: Mapped[Optional[list]]  # 文档ID列表
```

**问题**:
- 智能体挂载的是具体文档ID（如 `["doc-1", "doc-2"]`）
- 用户需要手动选择每个文档
- 新文档不会自动被智能体包含
- 管理成本高

**应该的设计**:
```python
class Agent:
    kb_ids: Mapped[Optional[list]]  # 知识库ID列表
    # 或者
    kbs: Mapped[Optional[list]]  # 知识库ID列表（更清晰）
```

### 问题2：前端用户体验差

**当前实现**:
- "文档" Tab 显示的是所有文档的列表
- 用户需要逐个选择文档
- 显示格式：`文档名 (知识库ID)` - 不直观
- 需要先加载所有文档列表（性能问题）

**应该的设计**:
- "知识库" Tab 显示知识库列表
- 用户选择知识库，自动包含所有文档
- 更直观、更易管理

### 问题3：检索逻辑冗余

**当前实现**:
```python
# _rag_tool 中需要查询文档所属的知识库
async with async_session() as session:
    docs = await session.execute(select(Document).where(Document.id.in_(doc_ids)))
    kb_ids = [doc.kb_id for doc in docs]
```

**问题**:
- 每次检索都要查询文档的知识库ID
- 增加数据库查询
- 逻辑冗余

**应该的设计**:
```python
# 直接使用知识库ID检索
retriever = HybridRetriever(
    kb_ids=agent.kb_ids,  # 直接使用
    settings=settings,
    top_k=5
)
```

### 问题4：语义不清晰

**当前**: "智能体挂载文档"
**应该**: "智能体挂载知识库"

知识库是一个完整的知识集合，包含多个相关文档。挂载知识库更符合业务逻辑。

## 🎯 解决方案对比

### 方案一：完全改为知识库挂载（推荐）

**优点**:
- 符合业务逻辑（知识库是知识单元）
- 自动包含新文档
- 管理简单
- 性能更好

**缺点**:
- 需要数据库迁移
- 前端需要修改
- 现有智能体需要更新

**实施步骤**:
1. 修改 Agent 模型：`docs` → `kb_ids`
2. 数据库迁移
3. 修改前端：文档Tab → 知识库Tab
4. 修改检索工具：使用 `kb_ids` 而不是 `doc_ids`

### 方案二：同时支持知识库和文档（兼容方案）

**优点**:
- 向后兼容
- 更灵活（可以精确控制）
- 迁移成本低

**缺点**:
- 字段冗余
- 逻辑复杂
- 用户可能困惑

**数据模型**:
```python
class Agent:
    kb_ids: Mapped[Optional[list]]  # 知识库ID列表（主要）
    doc_ids: Mapped[Optional[list]]  # 特定文档ID（可选，优先级更高）
```

**检索逻辑**:
```python
if agent.doc_ids:
    # 使用特定文档
    retriever = HybridRetriever(doc_ids=agent.doc_ids, ...)
else:
    # 使用知识库中的所有文档
    retriever = HybridRetriever(kb_ids=agent.kb_ids, ...)
```

### 方案三：保持文档挂载，但优化前端（折中方案）

**优点**:
- 不需要数据库迁移
- 改动最小

**缺点**:
- 核心问题未解决
- 新文档仍需手动添加
- 管理成本高

**不推荐**：治标不治本

## 📋 推荐方案详细设计

### 采用方案一：完全改为知识库挂载

#### 1. 数据模型修改

**Agent 模型**:
```python
# backend/app/models/agent.py
class Agent(Base, UUIDPk, TimestampMixin):
    __tablename__ = "agents"
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model: Mapped[str] = mapped_column(String(128), default="gpt-4o")
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    temp: Mapped[float] = mapped_column(Float, default=0.7)
    maxtok: Mapped[str] = mapped_column(String(16), default="2048")
    tools: Mapped[Optional[list]] = mapped_column(JSONB, default=list)
    kbs: Mapped[Optional[list]] = mapped_column(JSONB, default=list)  # 改为知识库列表
    wfs: Mapped[Optional[list]] = mapped_column(JSONB, default=list)
    mcps: Mapped[Optional[list]] = mapped_column(JSONB, default=list)
    skills: Mapped[Optional[list]] = mapped_column(JSONB, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_active: Mapped[Optional[datetime]] = mapped_column(nullable=True)
```

**数据库迁移**:
```python
# alembic/versions/xxx_change_agent_docs_to_kbs.py
def upgrade():
    op.alter_column('agents', 'docs', new_column_name='kbs')

def downgrade():
    op.alter_column('agents', 'kbs', new_column_name='docs')
```

#### 2. API 修改

**Schemas**:
```python
# backend/app/schemas/agent.py
class AgentCreate(BaseModel):
    name: str
    desc: str = ""
    model: str = "gpt-4o"
    prompt: str = ""
    temp: float = 0.7
    maxtok: str = "2048"
    tools: list[str] = []
    kbs: list[str] = []  # 改为知识库列表
    wfs: list[str] = []
    mcps: list[str] = []
    skills: list[str] = []
    enabled: bool = True

class AgentUpdate(BaseModel):
    name: str | None = None
    desc: str | None = None
    model: str | None = None
    prompt: str | None = None
    temp: float | None = None
    maxtok: str | None = None
    tools: list[str] | None = None
    kbs: list[str] | None = None  # 改为知识库列表
    wfs: list[str] | None = None
    mcps: list[str] | None = None
    skills: list[str] | None = None
    enabled: bool | None = None
```

**API 响应**:
```python
# backend/app/api/v2/agents.py
def _out(a: Agent) -> dict:
    return {
        "id": str(a.id),
        "name": a.name,
        "desc": a.description or "",
        "model": a.model,
        "prompt": a.prompt or "",
        "temp": a.temp,
        "maxtok": a.maxtok,
        "tools": a.tools or [],
        "kbs": a.kbs or [],  # 改为知识库列表
        "wfs": a.wfs or [],
        "mcps": a.mcps or [],
        "skills": a.skills or [],
        "enabled": a.enabled,
        "lastActive": a.last_active.isoformat() if a.last_active else "",
        "createdAt": a.created_at.isoformat() if a.created_at else None,
    }
```

#### 3. 检索工具修改

**tool_registry_lazy.py**:
```python
def _rag_tool(kb_ids: list):
    """构建 RAG 检索工具。

    Args:
        kb_ids: 知识库 ID 列表
    """
    from langchain_core.tools import tool

    # 确保 kb_ids 是字符串列表
    kb_ids_str = [str(kb_id) for kb_id in kb_ids]

    @tool("search_documents", description="在挂载知识库中检索相关信息")
    async def _s(query: str) -> str:
        try:
            from app.core.retrieval.hybrid_retriever import HybridRetriever
            from app.services.retrieval_settings_service import SYSTEM_DEFAULTS
            from app.exceptions import BizException

            # 构造 settings 字典
            settings = {
                "values": {
                    key: {"value": value, "source": "system_default"}
                    for key, value in SYSTEM_DEFAULTS.items()
                },
                "resolved": dict(SYSTEM_DEFAULTS)
            }

            # 创建检索器 - 直接使用知识库ID
            retriever = HybridRetriever(
                kb_ids=kb_ids_str,  # 直接使用知识库ID
                settings=settings,
                top_k=5,
                enable_nav=False
            )

            # 注入 tracing callbacks
            from app.providers.trace.factory import get_tracing_callbacks
            callbacks = get_tracing_callbacks()
            config = {"callbacks": callbacks} if callbacks else {}

            # 执行检索
            docs = await retriever.ainvoke(query, config=config)
            return "\n\n".join(d.page_content for d in docs) or "未找到相关信息"

        except BizException as e:
            if "未配置默认 Embedding 模型" in str(e):
                return "检索失败：系统未配置默认 Embedding 模型。\n\n请在系统设置中配置默认 Embedding 模型。"
            return f"检索失败：{str(e)}"
        except Exception as e:
            import traceback
            return f"检索失败：{str(e)}\n\n详细错误：\n{traceback.format_exc()}"

    return _s

# build_tools 中的调用
async def build_tools(agent: Agent, lazy_mcp: bool = True) -> list:
    tools: list = []
    async with async_session() as s:
        # ...

        # 2. kbs → RAG 工具（立即创建，按需执行）
        if agent.kbs:
            tools.append(_rag_tool(agent.kbs))

        # ...
    return tools
```

#### 4. 前端修改

**AgentCapabilityPicker.vue**:
```vue
<script setup lang="ts">
interface Props {
  tools: string[]
  kbs: string[]  // 改为知识库
  wfs: string[]
  mcps: string[]
  skills: string[]
  readonly?: boolean
}

const selectedKbs = ref<string[]>([])  // 改为知识库选择

// 获取知识库候选列表
const kbOptions = computed(() => {
  return knowledgeStore.kbList.map(kb => ({
    label: `${kb.name} (${kb.docCount || 0}个文档)`,
    value: kb.id
  }))
})
</script>

<template>
  <el-tabs v-model="activeTab">
    <!-- 知识库 Tab -->
    <el-tab-pane label="知识库" name="kbs">
      <div class="tab-content">
        <el-select
          v-model="selectedKbs"
          multiple
          placeholder="选择要挂载的知识库"
          :disabled="readonly"
          :loading="loading.kbs"
          style="width: 100%"
        >
          <el-option
            v-for="option in kbOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
        <div class="selection-hint">
          <span>已选择 {{ selectedKbs.length }} 个知识库</span>
        </div>
      </div>
    </el-tab-pane>

    <!-- 其他 Tab... -->
  </el-tabs>
</template>
```

**AgentConfigDrawer.vue**:
```vue
<script setup lang="ts">
const formData = ref({
  name: '',
  desc: '',
  model: '',
  prompt: '',
  temp: 0.7,
  maxtok: '2048',
  tools: [] as string[],
  kbs: [] as string[],  // 改为知识库
  wfs: [] as string[],
  mcps: [] as string[],
  skills: [] as string[],
  enabled: true
})

function handleCapabilityUpdate(capabilities: {
  tools: string[]
  kbs: string[]  // 改为知识库
  wfs: string[]
  mcps: string[]
  skills: string[]
}) {
  formData.value.tools = capabilities.tools
  formData.value.kbs = capabilities.kbs
  formData.value.wfs = capabilities.wfs
  formData.value.mcps = capabilities.mcps
  formData.value.skills = capabilities.skills
}
</script>

<template>
  <AgentCapabilityPicker
    :tools="formData.tools"
    :kbs="formData.kbs"  // 改为知识库
    :wfs="formData.wfs"
    :mcps="formData.mcps"
    :skills="formData.skills"
    @update="handleCapabilityUpdate"
  />
</template>
```

**TypeScript 类型定义**:
```typescript
// frontend/src/types/agent.ts
export interface Agent {
  id: string
  name: string
  desc: string
  model: string
  prompt: string
  temp: number
  maxtok: string
  tools: string[]
  kbs: string[]  // 改为知识库
  wfs: string[]
  mcps: string[]
  skills: string[]
  enabled: boolean
  lastActive: string
  createdAt: string
}
```

#### 5. 数据迁移脚本

```python
# backend/scripts/migrate_agent_docs_to_kbs.py
"""
迁移智能体的 docs 字段到 kbs 字段

策略：
1. 查询每个文档所属的知识库
2. 去重后设置为 kbs 字段
"""
import asyncio
from sqlalchemy import select
from app.db.session import async_session
from app.models.agent import Agent
from app.models.document import Document

async def migrate():
    async with async_session() as session:
        # 获取所有智能体
        agents = await session.execute(select(Agent))
        agents = agents.scalars().all()

        for agent in agents:
            if not agent.docs:
                continue

            # 查询文档所属的知识库
            kb_ids = set()
            for doc_id in agent.docs:
                doc = await session.execute(
                    select(Document).where(Document.id == doc_id)
                )
                doc = doc.scalar_one_or_none()
                if doc and doc.kb_id:
                    kb_ids.add(str(doc.kb_id))

            # 更新智能体
            if kb_ids:
                agent.kbs = list(kb_ids)
                print(f"智能体 '{agent.name}' 已迁移：{len(kb_ids)} 个知识库")

        await session.commit()
        print("迁移完成！")

if __name__ == "__main__":
    asyncio.run(migrate())
```

## 📊 优缺点对比

### 方案一（推荐）

| 维度 | 评价 |
|------|------|
| 业务逻辑 | ✅ 符合知识库概念 |
| 用户体验 | ✅ 更直观、更易管理 |
| 性能 | ✅ 减少数据库查询 |
| 维护性 | ✅ 代码更清晰 |
| 迁移成本 | ⚠️ 需要迁移脚本 |
| 兼容性 | ⚠️ 现有智能体需更新 |

## 🎯 实施建议

### 推荐：采用方案一

**理由**:
1. 符合业务逻辑（知识库是知识单元）
2. 用户体验更好
3. 代码更清晰
4. 性能更好

**实施计划**:
1. **Phase 1**: 修改数据模型和后端 API
2. **Phase 2**: 创建迁移脚本
3. **Phase 3**: 修改前端组件
4. **Phase 4**: 测试验证
5. **Phase 5**: 部署上线

**时间预估**: 1-2 天

**风险**: 现有智能体需要迁移，但可以通过迁移脚本自动完成

## ❓ 待确认问题

1. **是否采用方案一**（完全改为知识库挂载）？
2. **是否需要向后兼容**（保留 docs 字段一段时间）？
3. **迁移时间**（立即迁移还是分阶段迁移）？
4. **是否需要保留单个文档挂载能力**（作为高级功能）？

请确认方案后，我将开始实施修改。