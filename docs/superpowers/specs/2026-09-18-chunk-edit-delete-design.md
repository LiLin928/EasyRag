# 知识库分段修改功能设计文档

> 版本：v1.0
> 日期：2026-09-18
> 作者：Claude Code
> 状态：待用户确认

---

## 1. 概述

### 1.1 功能需求

为知识库分段（Chunk）增加以下功能：
- **编辑分段内容**：手工修改分段的文本内容，支持同时修改元数据
- **删除分段**：删除不需要的分段，支持批量删除

### 1.2 当前现状

**已有功能**：
- ✅ 分段列表展示（支持筛选、搜索、分页）
- ✅ 元数据编辑（单个/批量）
- ✅ 启用/禁用分段
- ✅ 重建向量
- ✅ 查看分段详情

**暂不支持**：
- ❌ 修改分段内容
- ❌ 删除分段

### 1.3 设计方案

采用**渐进式方案**：
- **第一阶段**（本次实施）：实现核心功能（编辑内容、删除分段）
- **第二阶段**（可选扩展）：操作历史、软删除、审计日志等高级功能

---

## 2. 后端设计

### 2.1 API 接口设计

#### 2.1.1 更新分段内容

**端点**：`PATCH /api/v2/chunks/{chunk_id}/content`

**请求体**：
```json
{
  "content": "修改后的分段内容文本",
  "metadata": {  // 可选，如果提供则同时更新元数据
    "author": "张三",
    "category": "技术文档"
  }
}
```

**响应**：
```json
{
  "code": 0,
  "message": "success",
  "data": {
    "id": "chunk-uuid",
    "content": "修改后的分段内容文本",
    "char_count": 156,
    "embedding_model": null,
    "metadata": { "author": "张三", "category": "技术文档" },
    "updated_at": "2026-09-18T15:30:00Z"
  }
}
```

**处理逻辑**：
1. 验证用户权限（chunk所属知识库的owner）
2. 验证内容不为空且不超过10000字符
3. 更新 `content` 字段
4. 如果提供 `metadata`，更新元数据
5. 重新计算 `char_count`
6. 清空 `embedding` 和 `embedding_model`（标记为待向量化）
7. 异步触发Celery任务：`reembed_chunks`（复用现有逻辑）
8. 返回更新后的chunk

---

#### 2.1.2 删除单个分段

**端点**：`DELETE /api/v2/chunks/{chunk_id}`

**请求**：无请求体

**响应**：
```json
{
  "code": 0,
  "message": "success",
  "data": {
    "deleted": true,
    "document_chunk_count": 15
  }
}
```

**处理逻辑**：
1. 验证用户权限
2. 删除chunk记录
3. 更新所属文档的 `chunk_count` 字段（减1）
4. 返回删除结果

---

#### 2.1.3 批量删除分段

**端点**：`POST /api/v2/chunks/batch-delete`

**请求体**：
```json
{
  "ids": ["chunk-uuid-1", "chunk-uuid-2", "chunk-uuid-3"]
}
```

**响应**：
```json
{
  "code": 0,
  "message": "success",
  "data": {
    "deleted": 3,
    "failed": 0
  }
}
```

**处理逻辑**：
1. 验证所有chunk的权限
2. 批量删除chunk记录（事务内）
3. 更新相关文档的 `chunk_count` 字段
4. 返回删除统计

---

### 2.2 服务层实现

**文件位置**：`backend/app/services/asset_service.py`

#### 2.2.1 更新分段内容

```python
async def update_chunk_content(
    chunk_id: str,
    user_id: str,
    content: str,
    metadata: dict | None = None
) -> Chunk:
    """更新分段内容和元数据，触发重新向量化。

    Args:
        chunk_id: 分段ID
        user_id: 用户ID
        content: 新的内容文本
        metadata: 可选的元数据更新

    Returns:
        更新后的Chunk对象

    Raises:
        BizException: 分段不存在、无权限、内容验证失败
    """
    # 1. 验证内容
    if not content or not content.strip():
        raise BizException(ErrorCode.PARAM_ERROR, "分段内容不能为空")

    if len(content) > 10000:
        raise BizException(ErrorCode.PARAM_ERROR, "分段内容超过10000字符限制")

    # 2. 查询分段并验证权限
    async with async_session() as session:
        chunk = await _chunk_from(session, chunk_id, user_id)

        # 3. 更新字段
        chunk.content = content.strip()
        chunk.char_count = len(content.strip())
        chunk.embedding = None
        chunk.embedding_model = None

        if metadata is not None:
            chunk.metadata_ = metadata

        session.add(chunk)
        await session.commit()
        await session.refresh(chunk)

    # 4. 触发向量化（异步，失败不影响保存）
    try:
        from app.core.celery_app import celery_app
        celery_app.send_task(
            "app.worker.tasks.parse_tasks.reembed_chunks",
            args=[str(chunk.kb_id), [str(chunk.document_id)], [str(chunk.id)]],
            queue="parse",
        )
    except Exception as e:
        import logging
        logging.error(f"Failed to submit reembed task: {e}")
        # 不抛出异常，保存已成功

    return chunk
```

#### 2.2.2 删除分段

```python
async def delete_chunks(chunk_ids: list[str], user_id: str) -> dict:
    """批量删除分段。

    Args:
        chunk_ids: 分段ID列表
        user_id: 用户ID

    Returns:
        {"deleted": 删除数量, "failed": 失败数量}
    """
    deleted_count = 0
    failed_count = 0

    async with async_session() as session:
        for chunk_id in chunk_ids:
            try:
                # 验证权限并删除
                chunk = await _chunk_from(session, chunk_id, user_id)

                # 更新文档的chunk_count
                doc = await session.get(Document, chunk.document_id)
                if doc:
                    doc.chunk_count = max(0, doc.chunk_count - 1)
                    session.add(doc)

                # 删除chunk
                await session.delete(chunk)
                deleted_count += 1

            except BizException:
                failed_count += 1

        await session.commit()

    return {"deleted": deleted_count, "failed": failed_count}
```

---

## 3. 前端设计

### 3.1 新增组件：ChunkContentEditor.vue

**文件位置**：`frontend/src/views/knowledge/components/ChunkContentEditor.vue`

**功能**：分段内容编辑弹窗

**UI布局**：
```
┌─────────────────────────────────────────────┐
│ 编辑分段内容                         [×]    │
├─────────────────────────────────────────────┤
│                                             │
│ 文档：example.pdf                           │
│ 章节：第一章 > 1.1 概述                      │
│ 页码：第 12 页                              │
│                                             │
│ ┌─────────────────────────────────────────┐ │
│ │                                         │ │
│ │  [文本编辑区]                           │ │
│ │  多行文本输入框                          │ │
│ │                                         │ │
│ └─────────────────────────────────────────┘ │
│                                             │
│ 字符数：156                                  │
│                                             │
│ ┌─ 高级设置（折叠）───────────────────────┐ │
│ │                                         │ │
│ │  元数据字段（动态加载）                  │ │
│ │  - 作者：[输入框]                        │ │
│ │  - 分类：[下拉选择]                      │ │
│ │  - 标签：[多选]                          │ │
│ │                                         │ │
│ └─────────────────────────────────────────┘ │
│                                             │
│               [取消]  [保存]                │
└─────────────────────────────────────────────┘
```

**Props接口**：
```typescript
interface Props {
  visible: boolean
  kbId: string
  chunk: ChunkAsset | null
}

const emit = defineEmits<{
  'update:visible': [value: boolean]
  'saved': [chunk: ChunkAsset]
}>()
```

**状态管理**：
- `content`: 当前编辑的内容
- `metadata`: 当前元数据
- `saving`: 保存中状态
- `advancedExpanded`: 高级设置是否展开

---

### 3.2 修改现有组件：SegmentsTab.vue

**修改点1：操作列按钮**

在操作列中添加"编辑"和"删除"按钮：

```vue
<el-table-column label="操作" width="200" fixed="right" align="center">
  <template #default="{ row }">
    <el-tooltip content="详情" placement="top">
      <el-button icon="View" circle text type="primary" @click="openDetail(row)" />
    </el-tooltip>
    <el-tooltip content="编辑" placement="top">
      <el-button icon="EditPen" circle text type="primary" @click="openEditor(row)" />
    </el-tooltip>
    <el-tooltip content="元数据" placement="top">
      <el-button icon="Edit" circle text type="primary" @click="openMetadataEditor([row])" />
    </el-tooltip>
    <el-tooltip content="重建向量" placement="top">
      <el-button icon="Refresh" circle text type="primary" @click="rebuild([row.id])" />
    </el-tooltip>
    <el-tooltip content="删除" placement="top">
      <el-button icon="Delete" circle text type="danger" @click="handleDelete([row.id])" />
    </el-tooltip>
  </template>
</el-table-column>
```

**修改点2：批量操作栏**

```vue
<div v-if="selectedIds.length" class="batch-bar">
  <span>已选 {{ selectedIds.length }} 项</span>
  <el-button size="small" icon="EditPen" @click="openEditor(firstSelected)">编辑</el-button>
  <el-button size="small" icon="Edit" @click="openMetadataEditor(selectedChunks)">批量元数据</el-button>
  <el-button size="small" icon="Open" @click="setEnabled(selectedIds, true)">批量启用</el-button>
  <el-button size="small" icon="TurnOff" @click="setEnabled(selectedIds, false)">批量禁用</el-button>
  <el-button size="small" icon="Refresh" @click="rebuild(selectedIds)">重建向量</el-button>
  <el-button size="small" icon="Delete" type="danger" @click="handleDelete(selectedIds)">批量删除</el-button>
</div>
```

**新增方法**：

```typescript
// 编辑器状态
const editorVisible = ref(false)
const editingChunk = ref<ChunkAsset | null>(null)

// 打开编辑器
function openEditor(chunk: ChunkAsset): void {
  editingChunk.value = chunk
  editorVisible.value = true
}

// 删除确认
async function handleDelete(ids: string[]): Promise<void> {
  const message = ids.length === 1
    ? '确定要删除这个分段吗？删除后无法恢复。'
    : `确定要删除选中的 ${ids.length} 个分段吗？删除后无法恢复。`

  await ElMessageBox.confirm(message, '删除确认', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning',
  })

  try {
    await knowledgeStore.deleteChunks(props.kbId, ids)
    ElMessage.success('删除成功')
    await load()
  } catch (error) {
    // 错误已在store中处理
  }
}
```

---

### 3.3 Store 新增方法

**文件位置**：`frontend/src/stores/knowledge.ts`

```typescript
// 更新分段内容
async updateChunkContent(
  kbId: string,
  chunkId: string,
  content: string,
  metadata?: Record<string, unknown>
) {
  const response = await axios.patch(`/api/v2/chunks/${chunkId}/content`, {
    content,
    metadata,
  })
  return response.data.data
}

// 删除分段
async deleteChunks(kbId: string, chunkIds: string[]) {
  if (chunkIds.length === 1) {
    const response = await axios.delete(`/api/v2/chunks/${chunkIds[0]}`)
    return response.data.data
  } else {
    const response = await axios.post('/api/v2/chunks/batch-delete', {
      ids: chunkIds,
    })
    return response.data.data
  }
}
```

---

## 4. 数据流设计

### 4.1 编辑分段内容流程

```
用户点击"编辑"按钮
    ↓
打开 ChunkContentEditor 弹窗
    ↓
用户修改内容和元数据（可选）
    ↓
点击"保存"
    ↓
前端调用 PATCH /api/v2/chunks/{chunk_id}/content
    ↓
后端处理：
  1. 验证用户权限
  2. 更新 content 和 metadata
  3. 更新 char_count
  4. 清空 embedding 和 embedding_model
  5. 提交 Celery 任务：reembed_chunks
    ↓
返回更新后的 chunk 数据
    ↓
前端关闭弹窗，刷新列表
    ↓
后台 Celery worker 异步执行向量化
    ↓
向量化完成后，embedding_model 字段更新
```

---

### 4.2 删除分段流程

**单个删除**：
```
用户点击"删除"按钮
    ↓
显示确认对话框（"删除后无法恢复"）
    ↓
用户确认
    ↓
前端调用 DELETE /api/v2/chunks/{chunk_id}
    ↓
后端处理：
  1. 验证用户权限
  2. 删除 chunk 记录
  3. 更新文档的 chunk_count（减1）
    ↓
返回删除结果
    ↓
前端刷新列表，显示成功提示
```

**批量删除**：
```
用户选中多个分段，点击"批量删除"
    ↓
显示确认对话框（"删除后无法恢复"）
    ↓
用户确认
    ↓
前端调用 POST /api/v2/chunks/batch-delete
    ↓
后端批量处理（事务内）：
  1. 验证所有 chunk 权限
  2. 批量删除 chunks
  3. 更新相关文档的 chunk_count
    ↓
返回删除统计
    ↓
前端刷新列表，显示成功提示
```

---

## 5. 错误处理设计

### 5.1 编辑内容错误处理

| 错误场景 | 错误码 | 错误消息 | 前端处理 |
|---------|--------|---------|---------|
| 分段不存在 | 40400 | 分段不存在 | 弹窗提示，刷新列表 |
| 无权限访问 | 40300 | 无权访问该分段 | 弹窗提示，关闭编辑器 |
| 内容为空 | 40001 | 分段内容不能为空 | 表单验证，阻止提交 |
| 内容过长 | 40002 | 分段内容超过最大限制（10000字符） | 表单验证，阻止提交 |
| 向量化任务提交失败 | 50001 | 向量化任务提交失败 | 保存成功但警告："内容已保存，但向量化任务提交失败" |
| 网络错误 | - | 网络请求失败 | 弹窗提示，保持编辑器打开 |

---

### 5.2 删除分段错误处理

| 错误场景 | 错误码 | 错误消息 | 前端处理 |
|---------|--------|---------|---------|
| 分段不存在 | 40400 | 分段不存在 | 弹窗提示，刷新列表 |
| 无权限访问 | 40300 | 无权删除该分段 | 弹窗提示 |
| 批量删除部分失败 | - | 部分分段删除失败 | 显示成功/失败统计 |

---

### 5.3 并发和一致性保证

#### 编辑冲突处理（可选，第一阶段可暂不实现）

使用数据库行的 `updated_at` 字段作为乐观锁：
- 编辑时记录 `updated_at`，提交时检查是否被修改
- 如果被修改，提示用户"内容已被他人修改，请刷新后重试"

#### 向量化状态一致性

- 编辑保存成功，但向量化任务失败时，`embedding_model` 保持为 `null`
- 前端列表显示"未向量化"标签
- 用户可以手动点击"重建向量"按钮重新触发

---

## 6. 测试计划

### 6.1 后端单元测试

**文件位置**：`backend/tests/test_asset_service.py`

#### 编辑分段内容测试
- ✅ 成功更新内容
- ✅ 同时更新内容和元数据
- ✅ 空内容抛出异常
- ✅ 超长内容抛出异常
- ✅ 分段不存在抛出异常
- ✅ 无权限访问抛出异常

#### 删除分段测试
- ✅ 成功删除单个分段
- ✅ 成功批量删除多个分段
- ✅ 分段不存在处理
- ✅ 无权限删除处理

---

### 6.2 后端 API 集成测试

**文件位置**：`backend/tests/api/test_assets.py`

- ✅ 成功更新分段内容API
- ✅ 空内容返回错误
- ✅ 未授权访问
- ✅ 成功删除单个分段
- ✅ 成功批量删除分段

---

### 6.3 前端组件测试

**文件位置**：`frontend/src/views/knowledge/components/__tests__/ChunkContentEditor.spec.ts`

- ✅ 渲染编辑器并显示内容
- ✅ 点击保存按钮触发saved事件
- ✅ 验证空内容

---

### 6.4 端到端测试

**文件位置**：`frontend/tests/e2e/segments.spec.ts`

- ✅ 编辑分段内容流程
- ✅ 删除单个分段流程
- ✅ 批量删除分段流程

---

### 6.5 测试覆盖率目标

| 模块 | 覆盖率目标 |
|-----|----------|
| 后端服务层 | ≥ 90% |
| 后端API层 | ≥ 85% |
| 前端组件 | ≥ 80% |
| 端到端测试 | 覆盖主要用户流程 |

---

## 7. 实施计划

### 7.1 开发任务清单

**后端开发**（约 1 天）：
- [ ] 实现 `update_chunk_content` 服务方法
- [ ] 实现 `delete_chunks` 服务方法
- [ ] 添加 `PATCH /chunks/{id}/content` API端点
- [ ] 添加 `DELETE /chunks/{id}` API端点
- [ ] 添加 `POST /chunks/batch-delete` API端点
- [ ] 编写单元测试和API测试

**前端开发**（约 1 天）：
- [ ] 创建 `ChunkContentEditor.vue` 组件
- [ ] 修改 `SegmentsTab.vue` 添加编辑和删除按钮
- [ ] 在 `useKnowledgeStore` 中添加 `updateChunkContent` 和 `deleteChunks` 方法
- [ ] 编写组件测试
- [ ] 编写端到端测试

**集成测试**（约 0.5 天）：
- [ ] 端到端功能测试
- [ ] 性能测试（批量删除性能）
- [ ] UI/UX验收测试

---

### 7.2 第二阶段扩展（可选）

如果用户需要，可在后续版本中增加：

**操作历史记录**：
- 新增 `chunk_edit_history` 表记录每次修改
- 支持查看历史版本
- 支持回滚到历史版本

**软删除机制**：
- 新增 `deleted_at` 字段
- 删除时标记为已删除而非物理删除
- 支持撤销删除（30天内）
- 添加"回收站"功能

**审计日志**：
- 记录所有编辑、删除操作
- 记录操作人、时间、IP等信息
- 提供审计日志查询功能

---

## 8. 风险和注意事项

### 8.1 技术风险

| 风险 | 影响 | 缓解措施 |
|-----|------|---------|
| 向量化API调用失败 | 用户无法检索到更新后的内容 | 失败后标记为未向量化，用户可手动重建 |
| 批量删除性能问题 | 大量删除时响应慢 | 限制单次批量删除数量（如最多100个） |
| 并发编辑冲突 | 数据不一致 | 第一阶段暂不处理，第二阶段可加乐观锁 |

---

### 8.2 业务风险

| 风险 | 影响 | 缓解措施 |
|-----|------|---------|
| 用户误删分段 | 数据丢失 | 删除前二次确认，提示"删除后无法恢复" |
| 编辑后忘记向量化 | 检索结果不准确 | 自动触发向量化，失败时显著提示 |
| 内容过长导致向量化失败 | API错误 | 限制单段内容不超过10000字符 |

---

## 9. 附录

### 9.1 相关文档

- 后端设计方案：`docs/backend-plans/后端开发设计方案.md`
- API契约：`frontend/src/api/*.ts`
- 数据库模型：`backend/app/models/chunk.py`

### 9.2 变更记录

| 版本 | 日期 | 变更内容 |
|-----|------|---------|
| v1.0 | 2026-09-18 | 初始版本，完整设计方案 |

---

**文档结束**