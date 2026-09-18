# 智能体知识库检索功能使用指南

## 🎯 功能概述

智能体可以挂载文档，在对话时自动检索知识库内容进行回答。

---

## 📋 使用流程

### 1️⃣ 创建知识库

**前端操作**：
1. 访问 `http://localhost:3000/knowledge`
2. 点击"新建知识库"
3. 填写名称、描述、选择场景

**API 操作**：
```bash
curl -X POST http://localhost:8000/api/v2/knowledge \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "文学知识库",
    "description": "存储文学作品相关内容",
    "scene": "general"
  }'
```

---

### 2️⃣ 上传文档

**前端操作**：
1. 进入知识库详情页
2. 点击"上传文档"
3. 选择文件（支持 PDF、DOCX、TXT、MD 等）
4. 等待文档解析完成

**API 操作**：
```bash
# 上传文档
curl -X POST http://localhost:8000/api/v2/documents/upload \
  -H "Authorization: Bearer <token>" \
  -F "file=@西游记简介.txt" \
  -F "kb_id=<knowledge-base-id>" \
  -F "name=西游记简介"

# 触发解析
curl -X POST http://localhost:8000/api/v2/parse-tasks \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"doc_id":"<document-id>"}'
```

**解析流程**：
```
上传文档 → 创建解析任务 → PDF/DOCX/TXT解析 → 文档分块 → 建立树结构 → 向量化 → 完成
```

---

### 3️⃣ 创建智能体并挂载文档

**前端操作**：
1. 访问 `http://localhost:3000/agents`
2. 点击"新建智能体"
3. 填写基本信息：
   - 名称：知识库助手
   - 模型：gpt-4o
   - 系统提示词：你是一个智能助手，可以根据挂载的文档回答问题
4. **关键步骤**：在"挂载文档"中选择上传的文档
5. 保存智能体

**API 操作**：
```bash
curl -X POST http://localhost:8000/api/v2/agents \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "知识库助手",
    "model": "gpt-4o",
    "prompt": "你是一个智能助手，可以根据挂载的文档回答问题",
    "docs": ["<document-id-1>", "<document-id-2>"],
    "enabled": true
  }'
```

---

### 4️⃣ 与智能体对话

**前端操作**：
1. 在智能体列表中，点击"对话"
2. 输入问题：`西游记讲的是什么？`
3. 智能体会自动：
   - 调用 `search_documents` 工具
   - 检索挂载的文档
   - 基于检索结果回答

**API 操作**：
```bash
curl -X POST http://localhost:8000/api/v2/agents/<agent-id>/chat \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"question":"西游记讲的是什么？"}'
```

**响应示例**（SSE 流式）：
```
event: phase
data: {"phase":"generate","message":"智能体 知识库助手 思考中..."}

event: tool_start
data: {"tool":"search_documents","input":"西游记讲的是什么"}

event: tool_end
data: {"tool":"search_documents","output":"《西游记》是中国古代第一部浪漫主义..."}

event: token
data: {"token":"《"}

event: token
data: {"token":"西游记"}

...

event: done
data: {"agentId":"xxx"}
```

---

## 🔍 验证功能

### 检查智能体是否挂载文档

```bash
# 获取智能体详情
curl -X GET http://localhost:8000/api/v2/agents/<agent-id> \
  -H "Authorization: Bearer <token>"
```

返回结果中应该包含 `docs` 字段：
```json
{
  "code": 0,
  "data": {
    "id": "xxx",
    "name": "知识库助手",
    "docs": ["doc-id-1", "doc-id-2"],
    ...
  }
}
```

### 检查文档解析状态

```bash
# 获取文档列表
curl -X GET http://localhost:8000/api/v2/documents?kb_id=<kb-id> \
  -H "Authorization: Bearer <token>"
```

文档状态应该是 `parsed`（已解析）：
```json
{
  "code": 0,
  "data": [
    {
      "id": "xxx",
      "name": "西游记简介.txt",
      "status": "parsed",
      "chunk_count": 15
    }
  ]
}
```

---

## 🐛 常见问题

### 1. "根据文档内容，无法回答"

**原因**：智能体挂载的文档中没有相关内容

**解决**：
1. 检查智能体的 `docs` 字段是否为空
2. 检查文档内容是否包含关键词
3. 上传包含相关内容的文档

### 2. 文档上传后无法检索

**原因**：文档未完成解析或解析失败

**解决**：
1. 检查文档状态（应为 `parsed`）
2. 检查解析任务日志
3. 重新触发解析

### 3. 智能体没有调用检索工具

**原因**：
- 智能体未挂载文档（`docs` 为空）
- 或者 LLM 认为不需要检索

**解决**：
1. 确认智能体配置了 `docs` 字段
2. 在问题中明确要求"根据文档回答"
3. 调整系统提示词

---

## 📊 技术原理

```
用户提问："西游记讲的是什么？"
    ↓
智能体接收问题
    ↓
LLM 判断需要检索知识库
    ↓
调用 search_documents 工具
    ↓
HybridRetriever 执行混合检索
    ↓
  ├─ 向量检索（语义相似度）
  ├─ 全文检索（关键词匹配）
  ├─ RRF 融合排序
  └─ Rerank 精排（可选）
    ↓
返回 Top-K 相关文档片段
    ↓
智能体基于检索结果回答
```

---

## ✅ 测试用例

我已经为你创建了一个测试文档：

**文件路径**：`D:\4-MyProject\EasyRag\data\西游记简介.txt`

**内容**：
- 西游记的主要内容和主题
- 主要人物介绍
- 经典故事章节
- 文学价值

**使用方法**：
1. 上传这个文档到知识库
2. 创建智能体并挂载这个文档
3. 对话时提问："西游记讲的是什么？"
4. 智能体会检索并回答

---

## 🎉 总结

智能体知识库检索功能**已完全实现**，正确使用流程：

1. ✅ 创建知识库
2. ✅ 上传文档并等待解析完成
3. ✅ 创建智能体并挂载文档（设置 `docs` 字段）
4. ✅ 与智能体对话，自动检索并回答

**关键点**：
- 确保 `docs` 字段不为空
- 确保文档已解析（状态为 `parsed`）
- 确保文档内容与问题相关