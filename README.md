# EasyRAG

EasyRAG 是一个集 **知识库 RAG、智能对话、工作流编排、智能体（Agent）、工具 / 技能 / MCP 扩展** 于一体的智能文档检索与问答平台。

- **前端**：Vue 3 + TypeScript + Pinia + Element Plus + Vue Flow
- **后端**：Python 3.11 + FastAPI + SQLAlchemy 2.0 (async) + PostgreSQL 16 (pgvector / pg_trgm) + Redis + Celery
- **AI 能力**：LangChain 1.x + LangGraph（ReAct Agent / 工作流引擎）+ 云 API LLM / Embedding / Rerank（OpenAI 兼容、Ollama、Azure、DashScope、SiliconFlow 等）

> 当前仓库以 `main` 分支为最新整合状态；早期分阶段计划文档保留在 `docs/` 下，实际实现以代码为准。

---

## 目录

- [核心功能](#核心功能)
- [系统架构](#系统架构)
- [技术栈](#技术栈)
- [目录结构](#目录结构)
- [快速开始](#快速开始)
- [环境变量说明](#环境变量说明)
- [API 约定](#api-约定)
- [测试](#测试)
- [相关文档](#相关文档)
- [开发约定](#开发约定)

---

## 核心功能

### 知识库与文档解析
- 知识库管理：创建、编辑、启停、检索配置（向量 / 关键词 / 混合、权重、TopK、阈值、Rerank、导航）。
- 文档上传与解析：支持 **PDF、DOCX、XLSX、Markdown**，解析任务异步入队、状态轮询。
- 解析管线：解析 → 分块（支持父子分段）→ 文档树构建 → Embedding → 章节元数据与摘要。
- 文档详情：树形结构、元素定位、分段内容查看 / 编辑 / 删除、版本与差异。
- 元数据：自定义知识库元数据字段与过滤检索。

### 检索增强生成（RAG）
- 混合检索：pgvector 向量检索 + pg_trgm 全文检索 + RRF 融合。
- 条件 Rerank：头部结果不确定时调用 Rerank 模型精排。
- 导航式检索：先定位文档锚点再做范围内检索。
- 引用构建、检索测试集 / 测试用例 / 测试运行管理。
- 对话（SSE 流式）：阶段提示、检索引用、模型生成、多会话管理、反馈。

### 工作流
- 基于 LangGraph 的可视化工作流引擎，支持版本管理、模板、执行历史。
- 内置节点：开始 / 结束 / LLM / RAG / HTTP / 工具 / 条件 / 循环 / 人工介入 / 代码 / 变量赋值 / 模板渲染。
- Celery 异步执行 + SSE 实时推送节点状态，支持单步调试。
- 失败重试、死信队列（DLQ）、Webhook 回调。

### 智能体（Agent）
- 基于 LangGraph `create_react_agent` 的 ReAct 智能体，支持自定义模型、Prompt、温度、最大 Token。
- 五类挂载资源统一转换为 LangChain Tool：
  - **Tools**：HTTP / Python（沙箱）/ 内置工具；
  - **知识库**：`search_documents` 混合检索工具；
  - **工作流**：触发工作流并等待结果；
  - **MCP**：基于 `langchain-mcp-adapters` 连接 stdio / SSE MCP 服务；
  - **技能（Skill）**：技能 Prompt + 沙箱脚本执行。
- 多轮会话记忆（MemorySaver / PostgresSaver checkpoint）、SSE 流式事件。
- 详见：[`智能体能力调用实现详解.md`](./智能体能力调用实现详解.md)。

### 工具 / 技能 / MCP
- **工具**：HTTP 请求（URL 模板渲染、Bearer / API Key 认证、密钥 Fernet 加密存储）、Python 沙箱执行、内置工具注册表。
- **技能**：Prompt、触发词、关联资源、示例、脚本链、Token 预算。
- **MCP**：stdio / SSE 服务管理、环境变量加密、连通测试与工具数量探测。

### 系统能力
- 认证：JWT Access + Refresh（2h / 7d），角色权限，初始管理员自动创建。
- 模型配置：LLM / Embedding / Rerank 多模型管理，场景（通用问答、标书、合同、技术、产品）预设与 seed。
- 可观测性：structlog 结构化日志 + X-Request-ID、Prometheus 指标、Langfuse / LangSmith 可选追踪。
- 对象存储：本地文件系统 / MinIO 抽象。
- 代码沙箱：OpenSandbox 远程执行 Python 代码与技能脚本。
- 其他：待办中心、审计日志、用户管理、限流、死信队列监控与清理。

---

## 系统架构

```mermaid
flowchart LR
    subgraph Client["前端 Vue 3 SPA"]
        UI["页面 / Vue Flow / SSE 消费"]
    end

    subgraph API["FastAPI 后端"]
        R["API 路由 /api/v2"]
        S["Service 业务编排层"]
        CORE["核心引擎<br/>检索管线 / 解析器 / Agent / 工作流"]
    end

    subgraph Worker["Celery Workers"]
        W1["parse 队列<br/>文档解析"]
        W2["workflow 队列<br/>工作流执行"]
        W3["agent 队列<br/>Agent 对话"]
    end

    subgraph Infra["基础设施"]
        PG[("PostgreSQL 16<br/>pgvector + pg_trgm")]
        RD[("Redis 7<br/>Broker / Result / SSE")]
        OBJ["本地 FS / MinIO"]
        SB["OpenSandbox"]
        LF["Langfuse / LangSmith<br/>可选 Tracing"]
    end

    UI -->|HTTP / SSE| R
    R --> S
    S --> CORE
    S -->|enqueue| RD
    RD --> W1 & W2 & W3
    W1 & W2 & W3 --> CORE
    CORE --> PG
    CORE --> OBJ
    CORE --> SB
    CORE --> LF
```

**说明：**
- API 进程负责同步请求与 SSE 流式输出；Celery Worker 负责解析、工作流、Agent 等异步任务，通过 Redis 队列（`high / default / low / parse / workflow / agent`）分发。
- 检索、Agent、工作流共用 `app/core/retrieval`、`app/core/agent`、`app/core/engine` 等核心模块。
- 支持 Windows 本地开发（Celery 使用 `solo` 池）与 Docker 部署。

---

## 技术栈

| 层次 | 选型 |
|------|------|
| 后端框架 | FastAPI + Uvicorn（async） |
| ORM / 迁移 | SQLAlchemy 2.0 (async) + Alembic |
| 数据库 | PostgreSQL 16 + pgvector + pg_trgm |
| 队列 / 缓存 | Redis 7 + Celery（Beat / 多队列） |
| 文档解析 | PyMuPDF、pdfplumber、python-docx、openpyxl、jieba |
| LLM 编排 | LangChain 1.x、LangGraph、langchain-mcp-adapters |
| 模型接入 | OpenAI 兼容 API、Ollama、Azure OpenAI、DashScope、SiliconFlow |
| 认证安全 | python-jose（JWT）、passlib/bcrypt、cryptography（Fernet） |
| 存储 | 本地 FS / MinIO（minio SDK） |
| 沙箱 | OpenSandbox HTTP API |
| 可观测性 | structlog、Prometheus、Langfuse / LangSmith |
| 前端框架 | Vue 3 + TypeScript + Vite |
| 状态 / 路由 / UI | Pinia + vue-router + Element Plus |
| 工作流画布 | Vue Flow（@vue-flow/core） |
| Markdown | marked + highlight.js + DOMPurify |
| 包管理 | 后端 `uv`；前端 `pnpm` / `npm` |

---

## 目录结构

```text
EasyRag/
├── backend/                      # FastAPI 后端
│   ├── app/
│   │   ├── main.py               # 应用入口（中间件、异常处理、路由注册）
│   │   ├── config.py             # Pydantic Settings 配置
│   │   ├── api/v2/               # /api/v2 路由（auth/knowledge/chat/agents/workflows/tools/skills/mcps/...）
│   │   ├── models/               # SQLAlchemy ORM 模型
│   │   ├── schemas/              # Pydantic 请求 / 响应模型
│   │   ├── services/             # 业务服务层
│   │   ├── core/
│   │   │   ├── retrieval/        # 向量/全文/RRF/Rerank/导航/检索管线
│   │   │   ├── parser/           # 文档解析、分块、建树
│   │   │   ├── agent/            # Agent 工具聚合、MCP 适配、工具调用解析
│   │   │   ├── engine/           # LangGraph 工作流引擎与节点
│   │   │   ├── tools/            # 工具执行器、内置工具
│   │   │   ├── skills/           # 技能脚本执行
│   │   │   └── storage/          # 存储抽象（本地 / MinIO）
│   │   ├── providers/            # LangChain 模型工厂、tracing、sandbox
│   │   ├── worker/tasks/         # Celery 任务（parse/workflow/agent/dlq/sse）
│   │   ├── security/             # JWT、密码、加密、初始化管理员
│   │   ├── db/                   # 数据库会话
│   │   ├── sse/                  # SSE 事件格式化
│   │   └── metrics/              # Prometheus 指标
│   ├── alembic/                  # 数据库迁移
│   ├── tests/                    # pytest 测试
│   ├── celery_worker_main.py     # Worker 启动脚本
│   ├── celery_beat.py            # Beat 定时任务
│   └── pyproject.toml
├── frontend/                     # Vue 3 前端
│   ├── src/
│   │   ├── api/                  # Axios 接口模块
│   │   ├── mock/                 # Mock 数据与拦截
│   │   ├── stores/               # Pinia 状态
│   │   ├── router/               # 路由与守卫
│   │   ├── composables/          # useSSE 等组合式函数
│   │   ├── layouts/              # 布局
│   │   ├── views/                # 页面（chat/knowledge/workflow/agents/tools/skills/mcp/todos/settings/...）
│   │   ├── components/           # 共享组件
│   │   ├── types/                # TypeScript 类型
│   │   └── styles/               # 主题与变量
│   └── package.json
├── deploy/                       # 数据库初始化与镜像 Dockerfile
├── docs/                         # 设计文档、阶段报告、排查指南
├── docker-compose.celery.yml     # Celery 全栈编排示例
├── docker-compose.yml.bak        # 基础设施编排参考
├── 智能体能力调用实现详解.md      # Agent 调用工具/知识库/MCP/Skill 详解
├── CLAUDE.md                     # 项目开发指令
└── README.md
```

---

## 快速开始

### 1. 环境要求

- Python >= 3.11 + [uv](https://docs.astral.sh/uv/)
- Node.js >= 18（推荐 20+）
- PostgreSQL 16 + `pgvector` + `pg_trgm` 扩展
- Redis 7
- 可选：MinIO（对象存储）、OpenSandbox（代码沙箱）、Langfuse（LLM 追踪）

> 本地开发可使用仓库的 `docker-compose.celery.yml` 或自备基础设施，只需在 `.env` 中配置连接地址。Windows 本机无需启动 Docker，直接连接远程服务即可。

### 2. 后端启动

```bash
cd backend

# 1) 安装依赖（首次执行）
uv venv --python 3.11
uv sync                        # 或：uv pip install -e ".[dev]"

# 2) 准备环境变量
cp .env.example .env           # Windows: copy .env.example .env
# 编辑 .env：至少配置 SECRET_KEY、DATABASE_URL、INIT_ADMIN_PASSWORD
# 可选：REDIS_URL / CELERY_BROKER_URL / CELERY_RESULT_BACKEND、STORAGE_*、OPEN_SANDBOX_URL

# 3) 数据库迁移
uv run alembic upgrade head

# 4) 启动 API 服务
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

API 文档：<http://localhost:8000/docs>  
健康检查：<http://localhost:8000/health>、<http://localhost:8000/api/v2/health>

**启动 Celery Worker（另开终端，解析 / 工作流 / Agent 等异步功能依赖）：**

```bash
cd backend
uv run python celery_worker_main.py
# 或指定队列：
# uv run python celery_worker_main.py -Q parse,workflow,agent -c 4
```

**可选：Celery Beat（定时清理、DLQ 监控）：**

```bash
cd backend
uv run python celery_beat.py
```

首次启动会自动：
- 初始化管理员账号（默认取 `INIT_ADMIN_USERNAME` / `INIT_ADMIN_PASSWORD`，`.env.example` 为 `admin / admin123`，请务必修改）；
- 写入内置场景等 seed 数据；
- 配置 tracing provider。

### 3. 前端启动

```bash
cd frontend

# 1) 安装依赖
pnpm install                   # 或 npm install

# 2) 配置接口模式（frontend/.env.development）
# 真实后端：
#   VITE_API_BASE=/api/v2
#   VITE_USE_MOCK=false
# 纯前端 Mock 调试：
#   VITE_API_BASE=/api/v2
#   VITE_USE_MOCK=true

# 3) 启动开发服务器
pnpm dev                       # 或 npm run dev
```

访问 <http://localhost:3000>。Vite 已配置将 `/api/v2` 代理到 `http://localhost:8000`。

**生产构建：**

```bash
cd frontend
pnpm build                     # vue-tsc 类型检查 + vite build，产物在 dist/
```

### 4. 首次使用流程

1. 使用管理员账号登录；
2. 进入 **系统设置 → 模型配置**，添加并启用 LLM / Embedding / Rerank 模型（至少配置默认 Embedding 才能检索）；
3. 创建 **知识库** → 上传文档 → 等待解析任务完成；
4. 进入 **智能对话** 选择知识库提问，或创建 **智能体** 挂载工具 / 知识库 / 工作流 / MCP / 技能后进行对话；
5. 进入 **工作流** 可创建、编排、调试与执行工作流。

---

## 环境变量说明

后端配置位于 `backend/.env`（模板见 `backend/.env.example`），由 `app/config.py` 读取；前端配置位于 `frontend/.env.development`。

### 后端核心变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `ENV` | `development` | 运行环境 |
| `SECRET_KEY` | 必填 | JWT / 加密等使用的密钥，生产环境务必使用随机值 |
| `API_PREFIX` | `/api/v2` | API 统一前缀 |
| `LOG_LEVEL` | `INFO` | 日志级别 |
| `DATABASE_URL` | 必填 | PostgreSQL 异步连接串，格式 `postgresql+asyncpg://user:pass@host:5432/db` |
| `JWT_ACCESS_EXPIRE` | `7200` | Access Token 有效期（秒） |
| `JWT_REFRESH_EXPIRE` | `604800` | Refresh Token 有效期（秒） |
| `INIT_ADMIN_USERNAME` / `INIT_ADMIN_PASSWORD` | `admin` / 必填 | 初始管理员 |
| `CORS_ORIGINS` | `http://localhost:3000` | 允许跨域来源，逗号分隔 |
| `REDIS_URL` | `redis://localhost:6379` | Redis 地址（Celery Broker / Result 回退值） |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | 由 `REDIS_URL` 推导 | Celery 专用配置（自动补 `/0`、`/1`） |
| `TRACING_PROVIDER` | `none` | `langsmith` / `langfuse` / `none` |
| `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` / `LANGSMITH_ENDPOINT` | - | LangSmith 配置 |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_HOST` | - | Langfuse 配置 |
| `WORKFLOW_PERSISTENT` | `false` | `true` 使用 PostgresSaver 持久化 checkpoint，`false` 使用 MemorySaver |
| `STORAGE_TYPE` | `local` | `local` / `minio` |
| `STORAGE_LOCAL_DIR` | `uploads` | 本地存储目录 |
| `MINIO_ENDPOINT` / `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` / `MINIO_BUCKET` | `localhost:9000` 等 | MinIO 配置 |
| `OPENSANDBOX_URL` | `http://192.168.137.13:8090` | OpenSandbox 地址 |
| `OPENSANDBOX_API_KEY` | - | OpenSandbox API Key |
| `OPENSANDBOX_IMAGE` | `easyrag-python-opensandbox:3.11` | 沙箱镜像 |
| `PROMETHEUS_ENABLED` / `PROMETHEUS_PORT` | `true` / `9090` | Prometheus 指标配置 |
| `LLM_DEFAULT_BASE_URL` / `LLM_DEFAULT_API_KEY` / `LLM_QA_MODEL` / `LLM_FAST_MODEL` | - | 首次 seed 默认模型（可选） |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` / `RERANK_MODEL` | - / `1024` / - | 默认 Embedding / Rerank 模型 seed（可选） |

### 前端变量（`frontend/.env.development`）

| 变量 | 说明 |
|------|------|
| `VITE_API_BASE` | API 基础路径，如 `/api/v2`（经 Vite 代理）或完整地址 |
| `VITE_USE_MOCK` | `true` 启用前端 Mock 数据；`false` 请求真实后端 |

---

## API 约定

- 统一前缀：`/api/v2`
- 统一响应结构：

```json
{
  "code": 0,
  "message": "success",
  "data": {}
}
```

- `code === 0` 表示成功；**业务异常返回 HTTP 200 + 非 0 业务码**，由全局异常处理器统一转换，便于前端 axios 拦截器读取 `message`。
- 错误码分段：
  - `40001-40099`：参数 / 请求错误
  - `40100-40199`：认证错误（`40101` / `40102` 触发前端刷新 Token）
  - `40300`：无权限 / 资源不可用
  - `40400+`：资源不存在
  - `42901`：并发达限
  - `50001+`：服务端错误
  - `50301`：依赖不可用
- 认证：`Authorization: Bearer <access_token>`；Access Token 2 小时、Refresh Token 7 天。
- 流式接口使用 SSE：
  - 智能对话：`POST /api/v2/chat/...`（事件含 `phase` / `references` / `token` / `done` 等）
  - 智能体对话：`POST /api/v2/agents/{id}/chat`（`phase` / `token` / `tool_start` / `tool_end` / `done` / `error`）
  - 工作流执行：`GET /api/v2/executions/{id}/stream`
- 主要路由前缀：`/auth`、`/knowledge`、`/documents`、`/parse-tasks`、`/settings`、`/scenes`、`/chat`、`/workflows`、`/executions`、`/templates`、`/agents`、`/tools`、`/skills`、`/mcps`、`/todos`、`/users`、`/audit-logs`、`/feedback`、`/webhooks`、`/dead-letter`、`/retrieval`、`/retrieval-testing` 等。

---

## 测试

后端测试位于 `backend/tests/`，使用 `pytest` + `pytest-asyncio`：

```bash
cd backend

# 快速单元测试（不依赖外部服务）
uv run pytest tests/test_sandbox.py tests/test_embedder.py tests/test_reranker.py -v

# 全量测试（需要 PostgreSQL；部分集成测试另需 OpenSandbox / Redis / Celery）
uv run pytest tests/ --ignore=tests/stress -v
```

> Windows 环境测试已处理 `WindowsSelectorEventLoopPolicy` 与 asyncpg 事件循环关闭问题；数据库相关测试需确保 `DATABASE_URL` 可用。

---

## 相关文档

| 文档 | 说明 |
|------|------|
| [`智能体能力调用实现详解.md`](./智能体能力调用实现详解.md) | Agent 调用工具、知识库检索、MCP、Skill 的实现与流程图 |
| [`docs/本地开发测试指南.md`](./docs/本地开发测试指南.md) | 本地基础设施、前后端启动、测试与 Celery 说明 |
| [`docs/backend-architecture-v2.md`](./docs/backend-architecture-v2.md) | 后端架构、任务队列与核心流程 |
| [`docs/项目总体完成报告.md`](./docs/项目总体完成报告.md) | 各阶段完成情况与 API 统计 |
| [`docs/backend-plans/`](./docs/backend-plans/) | 后端设计总方案与 Phase2/3 详细设计 |
| [`docs/frontend-plans/`](./docs/frontend-plans/) | 前端 12 模块实施计划 |
| [`docs/opensandbox-integration.md`](./docs/opensandbox-integration.md) | OpenSandbox 集成说明 |
| [`docs/langfuse-integration.md`](./docs/langfuse-integration.md) | Langfuse Tracing 集成说明 |
| [`新版RAG需求设计文档_V2.md`](./新版RAG需求设计文档_V2.md) | 产品需求与接口契约 |
| [`CLAUDE.md`](./CLAUDE.md) | 面向 AI 编码 / 开发者的项目约定 |

---

## 开发约定

- **异步优先**：后端统一 `async def` + asyncpg + async SQLAlchemy；所有后端方法与函数保留中文 docstring。
- **TDD**：先写失败测试 → 实现 → 测试通过；按功能模块提交。
- **提交规范**：Conventional Commits（`feat:` / `fix:` / `docs:` / `refactor:` / `test:` / `chore:`）。
- **前端规范**：见 `frontend/AGENTS.md`；HTTP 只走 `src/api/request.ts`，SSE 统一走 `useSSE`，Markdown 渲染必须经 DOMPurify 净化。
- **密钥管理**：模型 API Key、工具认证密钥、MCP 环境变量等使用 Fernet 加密存储，`.env` 不入库。
- **分支模型**：`main` 为稳定整合分支，功能开发建议在特性分支进行后合并。

---

## 常见问题

- **前端提示接口 404 / 跨域**：确认 `frontend/.env.development` 的 `VITE_API_BASE=/api/v2`、`VITE_USE_MOCK=false`，后端运行在 `8000` 端口，Vite 代理配置见 `frontend/vite.config.ts`。
- **解析 / 工作流 / Agent 一直排队**：确认 Celery Worker 已启动（`uv run python celery_worker_main.py`）且 Redis 可连接。
- **知识库检索提示未配置 Embedding**：进入设置页添加 Embedding 模型并设为默认模型。
- **代码执行 / 技能脚本失败**：检查 `OPENSANDBOX_URL`、`OPENSANDBOX_API_KEY` 与 OpenSandbox 服务状态。
- **工作流或 Agent 历史丢失**：开发环境默认 `WORKFLOW_PERSISTENT=false`（MemorySaver，进程重启丢失），需要持久化请设为 `true` 并确保 PostgreSQL 可连接。
