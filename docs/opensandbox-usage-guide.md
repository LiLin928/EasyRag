# OpenSandbox 使用说明文档

## 目录

- [概述](#概述)
- [架构设计](#架构设计)
- [部署配置](#部署配置)
- [快速开始](#快速开始)
- [API 参考](#api-参考)
- [客户端使用](#客户端使用)
- [最佳实践](#最佳实践)
- [故障排查](#故障排查)
- [性能优化](#性能优化)

---

## 概述

### 什么是 OpenSandbox？

OpenSandbox 是一个安全的代码执行沙箱服务，为 EasyRAG 项目提供隔离的代码执行环境。主要用于：

- **技能脚本执行**：执行用户定义的 Python/JavaScript 脚本
- **数据处理**：安全地运行数据转换和分析代码
- **Agent 工具**：为 AI Agent 提供代码执行能力

### 核心特性

✅ **安全隔离**：每个沙箱独立运行，互不干扰
✅ **资源限制**：CPU、内存、执行时间可配置
✅ **异步执行**：支持异步创建和状态轮询
✅ **自动重试**：内置重试机制和指数退避
✅ **多语言支持**：Python 3.11、Node.js 18+
✅ **网络隔离**：默认禁用网络访问

---

## 架构设计

### 系统架构

```
┌─────────────────────────────────────────────────────────┐
│                     EasyRAG Backend                      │
│                                                           │
│  ┌──────────────┐       ┌──────────────────────┐        │
│  │ CodeSandbox  │──────>│ OpenSandboxClient    │        │
│  │   服务层      │       │   (HTTP Client)       │        │
│  └──────────────┘       └──────────────────────┘        │
│                                   │                       │
└───────────────────────────────────┼───────────────────────┘
                                    │ HTTP API
                                    ▼
┌─────────────────────────────────────────────────────────┐
│            OpenSandbox Server (虚拟机 192.168.137.13)   │
│                                                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  │
│  │  Sandbox 1   │  │  Sandbox 2   │  │  Sandbox N   │  │
│  │  (Container) │  │  (Container) │  │  (Container) │  │
│  └──────────────┘  └──────────────┘  └──────────────┘  │
│                                                           │
│  镜像：easyrag-python-opensandbox:3.11                   │
│  端口：8090                                               │
└─────────────────────────────────────────────────────────┘
```

### 组件说明

#### 1. OpenSandbox Server
- **位置**：虚拟机 192.168.137.13:8090
- **功能**：接收创建沙箱请求，管理容器生命周期
- **镜像管理**：使用包含 `/execd` 的定制镜像

#### 2. OpenSandboxClient
- **文件**：`backend/app/providers/sandbox/opensandbox_client.py`
- **功能**：
  - HTTP API 交互
  - 自动重试（最多 3 次）
  - 指数退避（2.0 倍）
  - 熔断器保护

#### 3. CodeSandbox
- **文件**：`backend/app/core/tools/sandbox.py`
- **功能**：
  - 高层抽象接口
  - 危险代码检测
  - 多语言支持
  - 结果格式化

---

## 部署配置

### 环境要求

- **OpenSandbox Server**：已在虚拟机部署
- **Docker**：运行容器沙箱
- **定制镜像**：包含 `/execd` 的 Python 镜像

### 配置参数

在 `backend/.env` 文件中配置：

```bash
# OpenSandbox 服务地址
OPENSANDBOX_URL=http://192.168.137.13:8090

# API 密钥（可选）
OPENSANDBOX_API_KEY=easyrag2026

# 执行超时（秒）
OPENSANDBOX_TIMEOUT=30

# 内存限制（MB）
OPENSANDBOX_MEMORY_MB=512

# CPU 限制（核心数）
OPENSANDBOX_CPU=1.0

# Docker 镜像
OPENSANDBOX_IMAGE=easyrag-python-opensandbox:3.11
```

### 构建定制镜像

OpenSandbox 要求容器镜像包含 `/execd` 可执行文件，需要构建定制镜像：

#### 方法一：使用项目提供的 Dockerfile

```bash
# 在虚拟机上执行
cd /lilin/EasyRAG
docker build -t easyrag-python-opensandbox:3.11 \
  -f deploy/Dockerfile.python-opensandbox .
```

#### 方法二：手动创建（简化版）

```bash
# SSH 到虚拟机
ssh user@192.168.137.13

# 创建 Dockerfile
cat > /tmp/Dockerfile.sandbox << 'EOF'
FROM python:3.11-slim

# 安装系统依赖
RUN apt-get update && apt-get install -y wget && rm -rf /var/lib/apt/lists/*

# 创建模拟 execd（快速方案）
RUN echo '#!/bin/sh' > /execd && \
    echo 'exec "$@"' >> /execd && \
    chmod +x /execd

# 安装常用 Python 包
RUN pip install --no-cache-dir numpy pandas requests httpx

WORKDIR /workspace
CMD ["python"]
EOF

# 构建镜像
docker build -t easyrag-python-opensandbox:3.11 -f /tmp/Dockerfile.sandbox .
```

#### 验证镜像

```bash
# 测试镜像
docker run --rm easyrag-python-opensandbox:3.11 python -c "print('OK')"

# 检查 execd 文件
docker run --rm easyrag-python-opensandbox:3.11 ls -la /execd
```

---

## 快速开始

### 1. 健康检查

```python
from app.providers.sandbox import get_opensandbox_client

async def check_health():
    client = get_opensandbox_client()
    result = await client.health_check()
    print(result)
    # 输出：{'status': 'healthy', 'url': 'http://192.168.137.13:8090', 'response': 200}
```

### 2. 执行简单代码

```python
from app.core.tools.sandbox import execute_code

# 执行 Python 代码
result = await execute_code(
    language="python",
    code='print("Hello, OpenSandbox!")',
    timeout=30,
    memory_limit_mb=512
)

print(result.stdout)  # 输出：Hello, OpenSandbox!
print(result.success)  # 输出：True
```

### 3. 执行带输入的代码

```python
from app.core.tools.sandbox import execute_code

code = """
import json
import os

# 读取输入数据
input_file = '/code/input.json'
if os.path.exists(input_file):
    with open(input_file, 'r') as f:
        data = json.load(f)
    print(f"Received: {data}")
    
    # 处理数据
    result = data['a'] + data['b']
    print(f"Result: {result}")
"""

result = await execute_code(
    language="python",
    code=code,
    inputs={"a": 10, "b": 20},
    timeout=30
)

print(result.stdout)
# 输出：
# Received: {'a': 10, 'b': 20}
# Result: 30
```

### 4. 执行 JavaScript 代码

```python
from app.core.tools.sandbox import execute_code, SandboxLanguage

code = """
const data = JSON.parse(process.env.SANDBOX_INPUT || '{}');
console.log('Hello from Node.js!');
console.log('Data:', data);
"""

result = await execute_code(
    language=SandboxLanguage.NODEJS,
    code=code,
    inputs={"name": "EasyRAG"},
    timeout=30
)
```

---

## API 参考

### OpenSandboxClient API

#### 创建沙箱

```python
async def create_sandbox(
    image: str,                    # Docker 镜像
    command: list[str],            # 执行命令
    env: Optional[dict] = None,    # 环境变量
    memory_mb: int = 512,          # 内存限制（MB）
    cpu: float = 1.0,              # CPU 限制
    timeout_seconds: int = 30,     # 执行超时（秒）
    metadata: Optional[dict] = None  # 元数据
) -> SandboxInfo
```

**示例**：

```python
from app.providers.sandbox import get_opensandbox_client

client = get_opensandbox_client()

sandbox = await client.create_sandbox(
    image="easyrag-python-opensandbox:3.11",
    command=["python", "-c", "print('test')"],
    memory_mb=256,
    cpu=0.5,
    timeout_seconds=60
)

print(sandbox.sandbox_id)  # 输出：sb_xxx
print(sandbox.status)      # 输出：SandboxState.CREATING
```

#### 获取沙箱状态

```python
async def get_sandbox(sandbox_id: str) -> SandboxInfo
```

**示例**：

```python
info = await client.get_sandbox(sandbox_id)
print(info.status)      # SandboxState.RUNNING / TERMINATED
print(info.exit_code)   # 0 表示成功
print(info.error)       # 错误信息（如果有）
```

#### 等待执行完成

```python
async def wait_for_completion(
    sandbox_id: str,
    timeout: int = 60,           # 最大等待时间（秒）
    poll_interval: float = 0.5   # 轮询间隔（秒）
) -> SandboxInfo
```

**示例**：

```python
final_info = await client.wait_for_completion(
    sandbox_id,
    timeout=120,
    poll_interval=1.0
)

if final_info.exit_code == 0:
    print("执行成功")
```

#### 获取日志

```python
async def get_logs(
    sandbox_id: str,
    tail: int = 1000  # 最后 N 行
) -> SandboxLogs
```

**示例**：

```python
logs = await client.get_logs(sandbox_id)
print(logs.stdout)  # 标准输出
print(logs.stderr)  # 错误输出
```

#### 删除沙箱

```python
async def delete_sandbox(sandbox_id: str) -> None
```

**示例**：

```python
await client.delete_sandbox(sandbox_id)
```

### CodeSandbox API（推荐）

#### 执行代码

```python
async def execute(
    language: SandboxLanguage | str,  # 编程语言
    code: str,                        # 代码内容
    inputs: Optional[dict] = None,    # 输入数据
    config: Optional[SandboxConfig] = None  # 执行配置
) -> SandboxResult
```

**示例**：

```python
from app.core.tools.sandbox import CodeSandbox, SandboxConfig

config = SandboxConfig(
    memory_limit_mb=1024,
    cpu_limit=2.0,
    timeout_seconds=60
)

sandbox = CodeSandbox(config)
result = await sandbox.execute(
    language="python",
    code="print('Hello')",
    inputs={"key": "value"}
)

print(result.success)           # True/False
print(result.stdout)            # 标准输出
print(result.stderr)            # 错误输出
print(result.exit_code)         # 退出码
print(result.execution_time_ms) # 执行时间（毫秒）
```

---

## 客户端使用

### 自动重试机制

OpenSandboxClient 内置了自动重试功能：

```python
# 配置重试参数
client = OpenSandboxClient(
    max_retries=3,          # 最大重试次数
    timeout=60,             # HTTP 超时（秒）
    backoff_factor=2.0      # 退避因子（指数退避）
)

# 重试策略：
# 第 1 次失败：等待 2^0 = 1 秒后重试
# 第 2 次失败：等待 2^1 = 2 秒后重试
# 第 3 次失败：等待 2^2 = 4 秒后重试
# 放弃并抛出异常
```

### 错误处理

```python
from app.exceptions import BizException, ErrorCode

try:
    result = await execute_code(
        language="python",
        code="print('test')"
    )
except BizException as e:
    if e.code == ErrorCode.DEPENDENCY_DOWN:
        print("OpenSandbox 服务不可用")
    elif e.code == ErrorCode.PARAM_ERROR:
        print("参数错误")
    else:
        print(f"未知错误: {e}")
```

### 单例模式

推荐使用全局单例客户端：

```python
from app.providers.sandbox import get_opensandbox_client

# 获取单例客户端（自动初始化）
client = get_opensandbox_client()
```

---

## 最佳实践

### 1. 代码大小限制

```python
# ✅ 推荐：控制代码大小 < 100KB
if len(code) > 100000:
    raise ValueError("代码过大")

# ❌ 不推荐：发送超大代码
result = await execute_code(language="python", code=huge_code)
```

### 2. 危险代码检测

```python
# CodeSandbox 自动检测危险操作
dangerous_patterns = [
    "__import__",
    "eval(",
    "exec(",
    "os.system",
    "subprocess.",
]

# 如果代码包含这些模式，将抛出 BizException
```

### 3. 资源配置建议

| 场景 | 内存 | CPU | 超时 |
|------|------|-----|------|
| 简单计算 | 256 MB | 0.5 核 | 10s |
| 数据处理 | 512 MB | 1.0 核 | 30s |
| 复杂分析 | 1024 MB | 2.0 核 | 60s |
| 长时间任务 | 2048 MB | 2.0 核 | 120s |

### 4. 输入数据传递

```python
# ✅ 推荐：使用 inputs 参数
result = await execute_code(
    language="python",
    code=code,
    inputs={"data": large_data}  # 自动序列化为 JSON
)

# ❌ 不推荐：在代码中硬编码数据
code = f"data = {large_data}"  # 可能导致注入风险
```

### 5. 清理资源

```python
# ✅ 推荐：自动清理（CodeSandbox）
sandbox = CodeSandbox()
result = await sandbox.execute(...)  # 自动删除沙箱

# ✅ 手动清理（OpenSandboxClient）
sandbox_id = await client.create_sandbox(...)
try:
    # 执行操作
    pass
finally:
    await client.delete_sandbox(sandbox_id)
```

### 6. 超时设置

```python
# ✅ 推荐：设置合理的超时时间
result = await execute_code(
    language="python",
    code=code,
    timeout=60  # 60 秒
)

# ❌ 不推荐：过短的超时
timeout=5  # 可能导致任务未完成就被终止
```

---

## 故障排查

### 常见错误

#### 1. 连接失败

**症状**：
```
BizException: OpenSandbox 连接失败: Connection refused
```

**原因**：
- OpenSandbox 服务未启动
- 网络不通
- 配置的 URL 错误

**解决方案**：

```bash
# 检查服务状态
curl http://192.168.137.13:8090/health

# 检查 Docker 容器
ssh user@192.168.137.13
docker ps | grep opensandbox

# 重启服务
docker restart easyrag-opensandbox-server
```

#### 2. 镜像缺少 execd

**症状**：
```
Error: /execd not found in container
```

**原因**：使用了标准镜像而非定制镜像

**解决方案**：

```bash
# 构建定制镜像（见上文"构建定制镜像"部分）
docker build -t easyrag-python-opensandbox:3.11 \
  -f deploy/Dockerfile.python-opensandbox .

# 更新配置
# .env
OPENSANDBOX_IMAGE=easyrag-python-opensandbox:3.11
```

#### 3. 执行超时

**症状**：
```
BizException: 沙箱执行超时（60s）
```

**原因**：
- 代码执行时间过长
- 网络问题导致轮询失败

**解决方案**：

```python
# 增加超时时间
result = await execute_code(
    language="python",
    code=code,
    timeout=120  # 增加到 120 秒
)
```

#### 4. API Key 错误

**症状**：
```
HTTP 401 Unauthorized
```

**原因**：API Key 配置错误或缺失

**解决方案**：

```bash
# 检查 .env 配置
OPENSANDBOX_API_KEY=easyrag2026

# 或在代码中设置
client = OpenSandboxClient(api_key="your-api-key")
```

#### 5. 内存不足

**症状**：
```
Exit code: 137 (OOM Killed)
```

**原因**：容器内存不足

**解决方案**：

```python
# 增加内存限制
result = await execute_code(
    language="python",
    code=code,
    memory_limit_mb=1024  # 增加到 1GB
)
```

### 调试技巧

#### 1. 查看详细日志

```python
import logging

# 启用调试日志
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger('app.providers.sandbox')
logger.setLevel(logging.DEBUG)

# 执行代码，查看详细请求/响应
result = await execute_code(...)
```

#### 2. 直接调用 API

```bash
# 测试 OpenSandbox API
curl -X POST http://192.168.137.13:8090/sandboxes \
  -H "OPEN-SANDBOX-API-KEY: easyrag2026" \
  -H "Content-Type: application/json" \
  -d '{
    "image": {"uri": "easyrag-python-opensandbox:3.11"},
    "entrypoint": ["python", "-c", "print(\"test\")"],
    "resourceLimits": {
      "cpu": "1000m",
      "memory": "512Mi"
    },
    "timeout": 60
  }'

# 获取日志
curl http://192.168.137.13:8090/sandboxes/{sandbox_id}/diagnostics/logs \
  -H "OPEN-SANDBOX-API-KEY: easyrag2026"
```

#### 3. 检查容器状态

```bash
# SSH 到虚拟机
ssh user@192.168.137.13

# 查看运行中的沙箱容器
docker ps | grep sandbox

# 查看容器日志
docker logs <container_id>
```

---

## 性能优化

### 1. 连接复用

OpenSandboxClient 使用 HTTP 连接池，复用连接减少开销：

```python
# ✅ 推荐：使用单例客户端
client = get_opensandbox_client()

# 执行多个任务
for code in codes:
    result = await client.create_sandbox(...)

# ❌ 不推荐：频繁创建客户端
for code in codes:
    client = OpenSandboxClient()  # 每次创建新连接
    result = await client.create_sandbox(...)
    await client.close()
```

### 2. 并发执行

```python
import asyncio
from app.core.tools.sandbox import execute_code

async def execute_batch(codes: list[str]):
    """并发执行多个代码片段。"""
    tasks = [
        execute_code(language="python", code=code, timeout=30)
        for code in codes
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return results

# 使用
codes = [code1, code2, code3]
results = await execute_batch(codes)
```

### 3. 预安装依赖

在定制镜像中预安装常用包，减少运行时安装：

```dockerfile
# Dockerfile
RUN pip install --no-cache-dir \
    numpy \
    pandas \
    requests \
    httpx \
    scikit-learn \
    matplotlib
```

### 4. 代码优化

```python
# ✅ 推荐：高效的代码
code = """
# 使用生成器处理大数据
def process_data(data):
    for item in data:
        yield transform(item)

result = list(process_data(data))
"""

# ❌ 不推荐：内存密集型操作
code = """
# 一次性加载所有数据到内存
result = [transform(item) for item in huge_data]
"""
```

### 5. 资源监控

```python
# 监控执行时间和资源使用
result = await execute_code(
    language="python",
    code=code,
    timeout=60
)

print(f"执行时间: {result.execution_time_ms}ms")
print(f"退出码: {result.exit_code}")
```

---

## 附录

### A. SandboxState 状态说明

| 状态 | 说明 |
|------|------|
| CREATING | 正在创建容器 |
| RUNNING | 正在执行代码 |
| PAUSING | 正在暂停 |
| PAUSED | 已暂停 |
| RESUMING | 正在恢复 |
| STOPPING | 正在停止 |
| TERMINATED | 已终止（执行完成） |
| ERROR | 执行错误 |

### B. 错误码说明

| 错误码 | 说明 |
|--------|------|
| `ErrorCode.DEPENDENCY_DOWN` | OpenSandbox 服务不可用 |
| `ErrorCode.PARAM_ERROR` | 参数错误（不支持的语言、代码过大等） |

### C. 相关文件

| 文件 | 说明 |
|------|------|
| `backend/app/providers/sandbox/opensandbox_client.py` | OpenSandbox HTTP 客户端 |
| `backend/app/core/tools/sandbox.py` | 代码沙箱服务层 |
| `backend/app/config.py` | 配置定义 |
| `deploy/Dockerfile.python-opensandbox` | 定制镜像 Dockerfile |
| `docs/opensandbox-integration.md` | 集成说明 |

### D. 参考链接

- [OpenSandbox GitHub](https://github.com/opensandbox-group/OpenSandbox)
- [项目集成文档](../opensandbox-integration.md)
- [后端设计方案](../backend-plans/后端开发设计方案.md)

---

## 更新历史

| 版本 | 日期 | 说明 |
|------|------|------|
| 1.0.0 | 2026-09-20 | 初始版本 |

---

**维护者**：EasyRAG Team
**最后更新**：2026-09-20