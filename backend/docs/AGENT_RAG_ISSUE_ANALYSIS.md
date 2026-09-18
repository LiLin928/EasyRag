# 智能体知识库检索问题分析报告

## 问题现象

用户在 `http://localhost:3000/agents` 对智能体挂载了知识库文档，但智能体没有根据知识库进行检索回答。

## 根本原因（Root Cause）

**默认 Embedding 模型未配置**

### 诊断过程

1. **检查智能体配置** ✅
   - 智能体 "测试2" 已挂载文档（ID: 5deae484-ddd3-4263-b928-d215b452d8c7）
   - 文档名称：测试.docx
   - 文档状态：done（已解析完成）
   - 文档分块：3 个分块

2. **检查文档解析状态** ✅
   - 文档已正确解析
   - 状态为 `done`（正确）
   - 有 3 个分块（有效）

3. **检查默认 Embedding 模型** ❌ **问题所在**
   - 场景配置：general
   - Embedding 模型：**未配置（NOT SET）**

### 问题链条

```
用户提问
    ↓
智能体调用 search_documents 工具
    ↓
HybridRetriever 初始化
    ↓
RetrievalPipeline.search()
    ↓
build_embeddings() 被调用
    ↓
检查默认 embedding 模型配置
    ↓
未找到默认 embedding 模型
    ↓
抛出异常：BizException("未配置默认 Embedding 模型，请在设置页配置")
    ↓
检索失败，无法返回结果
```

### 代码证据

`backend/app/providers/langchain_factory.py:212-214`:

```python
async def build_embeddings() -> Embeddings:
    """构造嵌入模型。"""
    cfg = await get_default_model("embed", "retrieval") or await get_default_model("embed")
    if not cfg:
        raise BizException(ErrorCode.DEPENDENCY_DOWN, "未配置默认 Embedding 模型，请在设置页配置")
    return await build_embeddings_from_config(cfg)
```

## 解决方案

### 立即解决方案（用户操作）

1. 访问系统设置页面：`http://localhost:3000/settings`
2. 在"模型配置"部分，找到 Embedding 模型配置
3. 添加一个 Embedding 模型配置（例如：OpenAI text-embedding-3-small）
4. 将其设置为默认模型（`def = true`）
5. 保存配置

### 具体配置步骤

**方法一：通过前端 UI**

1. 访问 `http://localhost:3000/settings`
2. 找到"模型配置"区域
3. 点击"Embedding 模型" Tab
4. 点击"添加模型"
5. 填写配置：
   - 名称：`text-embedding-3-small`
   - 提供商：`openai`
   - API Key：`your-openai-api-key`
   - 默认：✅ 勾选
   - 启用：✅ 勾选
6. 保存

**方法二：通过 API**

```bash
curl -X POST http://localhost:8000/api/v2/settings/models \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "text-embedding-3-small",
    "provider": "openai",
    "grp": "embed",
    "apikey": "your-openai-api-key",
    "def": true,
    "enabled": true,
    "params": {"dim": 1024}
  }'
```

**方法三：直接修改数据库**

```sql
INSERT INTO model_configs (id, name, provider, grp, apikey, def, enabled, params)
VALUES (
  gen_random_uuid(),
  'text-embedding-3-small',
  'openai',
  'embed',
  'your-encrypted-api-key',
  true,
  true,
  '{"dim": 1024}'
);
```

### 验证配置

配置完成后，运行诊断脚本验证：

```bash
cd backend
uv run python diagnose_agent_rag.py
```

应该看到：
```
[OK] 已配置 embedding 模型: text-embedding-3-small
```

### 测试检索功能

配置完成后，测试智能体对话：

```bash
curl -X POST http://localhost:8000/api/v2/agents/<agent-id>/chat \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"question":"文档中有什么内容？"}'
```

应该看到 `tool_start` 和 `tool_end` 事件，表明智能体调用了 `search_documents` 工具。

## 长期改进建议

### 1. 前端增强提示

在智能体挂载文档时，如果检测到没有默认 embedding 模型，应该显示警告：

```typescript
// frontend/src/views/agents/components/AgentCapabilityPicker.vue
if (selectedDocs.value.length > 0 && !hasDefaultEmbeddingModel()) {
  showWarning('未配置默认 Embedding 模型，文档检索功能将无法使用。请在系统设置中配置。')
}
```

### 2. 后端异常处理增强

在 `_rag_tool` 中捕获 `build_embeddings` 异常，返回友好的错误信息：

```python
async def _s(query: str) -> str:
    try:
        from app.core.retrieval.hybrid_retriever import HybridRetriever
        from app.core.scenes import get_scene_config
        scene = await get_scene_config("general")
        retriever = HybridRetriever(doc_ids=doc_ids, scene_config=scene, top_k=5, enable_nav=False)
        docs = await retriever.ainvoke(query)
        return "\n\n".join(d.page_content for d in docs) or "未找到相关信息"
    except BizException as e:
        if "未配置默认 Embedding 模型" in str(e):
            return "错误：系统未配置默认 Embedding 模型，无法进行知识库检索。请在设置页面配置 Embedding 模型。"
        raise
```

### 3. 系统健康检查

在系统启动或健康检查时，验证必要的配置：

```python
async def check_system_health():
    checks = []
    
    # 检查默认 embedding 模型
    try:
        cfg = await get_default_model("embed")
        checks.append(("default_embedding_model", True, f"已配置: {cfg.name}"))
    except:
        checks.append(("default_embedding_model", False, "未配置默认 Embedding 模型"))
    
    return checks
```

## 总结

**问题**：智能体知识库检索功能无法使用

**根本原因**：默认 Embedding 模型未配置

**解决方案**：在系统设置中配置默认 Embedding 模型

**验证方法**：配置后测试智能体对话，观察是否调用 `search_documents` 工具

**影响范围**：所有依赖向量检索的功能（智能体知识库检索、检索测试等）