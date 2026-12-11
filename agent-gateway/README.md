# Agent Loop

```{=html}
<p align="center">
```
`<strong>`{=html}一个面向工具发现、RAG 检索与 MCP 执行的通用 AI Agent
Gateway`</strong>`{=html}
```{=html}
</p>
```
```{=html}
<p align="center">
```
`<em>`{=html}从自然语言理解到动态工具编排，再到可观测与可评测的 Agent
执行链路。`</em>`{=html}
```{=html}
</p>
```

------------------------------------------------------------------------

## 目录

-   [项目简介](#项目简介)
-   [核心特性](#核心特性)
-   [项目状态](#项目状态)
-   [系统架构](#系统架构)
-   [核心执行流程](#核心执行流程)
-   [技术栈](#技术栈)
-   [仓库结构](#仓库结构)
-   [运行环境](#运行环境)
-   [快速开始](#快速开始)
-   [环境变量配置](#环境变量配置)
-   [API 概览](#api-概览)
-   [Agent Tool Loop](#agent-tool-loop)
-   [工具发现与 MCP](#工具发现与-mcp)
-   [RAG 与 Embedding](#rag-与-embedding)
-   [可观测性](#可观测性)
-   [Agent Evaluation](#agent-evaluation)
-   [测试](#测试)
-   [开发指南](#开发指南)
-   [安全建议](#安全建议)
-   [常见问题](#常见问题)
-   [开发路线图](#开发路线图)
-   [参考项目与文档](#参考项目与文档)
-   [贡献](#贡献)
-   [许可证](#许可证)

------------------------------------------------------------------------

## 项目简介

**Agent Loop** 是一个持续开发中的通用 AI Agent 执行框架。项目以 FastAPI
和 PostgreSQL 为基础，将意图识别、执行计划、RAG
知识检索、语义工具发现、MCP
工具接入、动态工具调用、执行追踪和评测能力组织成一条可扩展的 Agent
执行链路。

它不把所有业务工具写死在 Agent 代码里，而是通过 Tool Catalog
管理工具元数据，通过 Tool Discovery
根据用户任务语义发现候选工具，再由统一的 Tool Dispatcher
完成工具加载、参数校验和执行。

Agent
在执行第一个工具后，可以根据工具的真实返回结果决定是否继续调用其他工具。后续工具参数可以引用之前成功调用的结果，从而完成跨工具的数据传递。

项目主要面向希望构建自有 Agent Runtime、MCP 工具网关和 Agent
评测能力的开发者。

### 设计目标

1.  **通用性**：不为单个 MCP Server 或某个业务工具编写专属执行分支。
2.  **可扩展性**：工具通过 Catalog 和 Adapter
    接入，执行框架不依赖具体业务实现。
3.  **语义化**：使用 Embedding
    和向量检索发现工具，而不是仅依赖工具名称精确匹配。
4.  **可控性**：工具调用经过统一的 Schema
    校验、超时、重试策略和结果大小限制。
5.  **可追踪性**：通过 Trace、Run、Span 和 Event 还原 Agent 执行过程。
6.  **可评测性**：逐步建立数据集、评测运行和结果对比能力。
7.  **渐进式演进**：优先完善现有执行链路，避免为了增加单个功能而重写整个架构。

------------------------------------------------------------------------

## 核心特性

  ---------------------------------------------------------------------------------------------
  模块                    能力                                     当前情况
  ----------------------- ---------------------------------------- ----------------------------
  Agent Runtime           意图识别、Planner、Execution Engine      已有基础实现

  Tool Loop               连续工具调用、动态决策、失败恢复         已实现核心能力并有专项测试

  Tool Result Reference   将前序工具输出映射到后续工具参数         已实现嵌套引用与合法性校验

  Tool Catalog            MCP Server 与工具元数据管理              已实现

  Tool Discovery          基于 Embedding 的工具语义发现            已实现

  MCP Adapter             MCP 工具同步、Schema 加载和执行适配      已实现

  RAG                     文档写入、向量检索、全文检索和混合检索   已实现基础能力

  Embedding               独立的本地 BGE-M3 服务                   已实现

  Observability           Trace、Run、Span、Event 和查询 API       已有基础实现

  Evaluation              数据集、测试用例、运行和对比 API         已有基础实现

  Admin API               管理接口、运行统计和资源查询             已有基础实现
  ---------------------------------------------------------------------------------------------

> 状态说明：表格反映项目当前开发记录和已检查到的代码模块，不代表每个功能都已经达到生产环境成熟度。请以当前
> `main` 分支代码和实际测试结果为准。

## 项目状态

项目处于持续开发阶段，当前重点是完善 Agent 主执行链路、真实 MCP
多工具集成测试、可靠性边界和端到端可观测性。

### 已完成的主要工作

-   AgentService、Planner、ExecutionEngine 和 Executor 基础链路。
-   Agent Session、ClarificationManager 和会话澄清状态管理。
-   本地 BGE-M3 Embedding Server。
-   PostgreSQL + pgvector 向量存储。
-   RAG 文档管理与混合检索。
-   Tool Server / CatalogTool 元数据管理。
-   Tool Discovery 语义向量检索。
-   MCP Server 连接、工具同步和 Adapter。
-   Tool Runtime Factory 与统一 Dispatcher。
-   Tool Loop 连续调用和 LLM 动态决策。
-   工具执行失败记录、异常恢复和备用工具调用。
-   `$tool_result` 工具结果引用。
-   Agent Trace / Run / Span / Event 基础设施。
-   Evaluation Dataset / Case / Run 管理 API。

### Tool Loop 专项测试记录

此前已运行并通过以下测试：

``` powershell
G:\conda\python.exe -m scripts.test_agent_tool_failure_flow
G:\conda\python.exe -m scripts.test_tool_loop_result
G:\conda\python.exe -m scripts.test_tool_loop_resilience
```

`test_tool_loop_resilience` 覆盖：

-   Dispatcher 抛出异常后转换为统一失败记录。
-   工具失败后继续执行备用工具。
-   字典字段和多级嵌套字段引用。
-   数组索引引用。
-   Tool Loop 内真实参数解析。
-   拒绝引用失败调用和未来调用。
-   拒绝非法索引、缺失字段、类型不匹配和非法引用结构。

这些是此前实际运行记录。新环境或新提交后，请重新运行测试，不要仅凭历史结果判断当前代码状态。

------------------------------------------------------------------------

## 系统架构

``` mermaid
flowchart TD
    U[User / Client] --> API[FastAPI Agent Gateway]
    API --> AS[Agent Service]
    AS --> IE[Intent Engine]
    IE --> P[Execution Planner]
    P --> EE[Execution Engine]

    EE --> RAG[RAG Retrieval Handler]
    RAG --> RS[RAG Hybrid Search]
    RS --> PG[(PostgreSQL + pgvector)]

    EE --> TL[Tool Loop Handler]
    TL --> LLM[DeepSeek LLM Decision]
    LLM --> TD[Tool Dispatcher]
    TD --> TR[Tool Runtime]
    TR --> TC[Tool Catalog]
    TD --> DISC[Tool Discovery]
    DISC --> EMB[Embedding Service]
    DISC --> TC
    TR --> MCP[MCP Adapter]
    MCP --> EXT[MCP Servers]

    AS --> OBS[Trace / Run / Span / Event]
    OBS --> PG
    API --> EVAL[Evaluation API]
    EVAL --> PG
```

### 模块职责

#### Agent Service

AgentService 是一次 Agent
请求的主要编排入口，负责组织意图识别、会话上下文、执行计划、执行引擎和最终响应。

#### Intent Engine

负责分析用户输入，识别意图、参数、执行模式和需要澄清的信息。

#### Planner

将意图识别结果转换为 ExecutionPlan。Planner
描述任务需要哪些能力、参数和步骤，不直接绑定具体业务工具名称。

#### Execution Engine

负责执行 ExecutionPlan：

-   根据 StepType 选择 Handler。
-   检查 Step 依赖关系。
-   管理 Step 状态。
-   保存执行输出。
-   处理失败和依赖跳过。
-   更新 Plan 最终状态。

当前实现采用串行调度。

#### Tool Loop Handler

负责完成一次连续工具执行过程：

-   执行 Planner 提供的第一个工具步骤。
-   将工具调用历史交给 LLM。
-   根据 LLM 决策决定结束、澄清或继续调用工具。
-   将后续工具请求交给统一 Dispatcher。
-   保存成功和失败的工具调用记录。
-   解析前序工具结果引用。
-   限制工具调用次数并防止重复执行。

#### Tool Catalog

负责维护 MCP Server 和工具的定义、Schema、状态及元数据。Catalog
是工具定义的管理入口，不直接承担具体业务执行。

#### Tool Discovery

根据用户任务描述和工具元数据执行语义发现，返回候选工具。发现与执行是两个不同职责。

#### Tool Dispatcher

统一处理工具执行：

1.  检查内置工具或动态 MCP 工具。
2.  执行工具发现和匹配。
3.  加载完整工具定义。
4.  处理工具匹配歧义。
5.  校验参数。
6.  应用超时、重试和结果大小策略。
7.  执行工具并标准化返回结果。

#### MCP Adapter

将 Catalog 中的 MCP 工具定义转换为运行时可执行工具，并负责与 MCP Server
通信。

------------------------------------------------------------------------

## 核心执行流程

典型 Agent 请求链路：

``` text
用户发送自然语言请求
        |
        v
Agent API
        |
        v
AgentService
        |
        v
Intent Engine
        |
        v
Execution Planner
        |
        v
ExecutionPlan
        |
        v
ExecutionEngine
        |
        +---------------------------+
        |                           |
        v                           v
  RAG Retrieval                 Tool Loop
        |                           |
        v                           v
  Hybrid Search               首次工具调用
        |                           |
        v                           v
  Knowledge Context           Tool Dispatcher
        |                           |
        |                           v
        |                       Tool Result
        |                           |
        |                           v
        |                      LLM Decision
        |                           |
        |               +-----------+-----------+
        |               |           |           |
        |               v           v           v
        |             final      clarify     call_tool
        |                                       |
        |                                       v
        |                                Tool Discovery
        |                                       |
        |                                       v
        |                                Tool Dispatcher
        |                                       |
        |                                       v
        |                                  Tool Result
        |                                       |
        |                                       +----> Tool Loop
        |
        +---------------------------+
                                    |
                                    v
                              Final Response
```

### Tool Loop 的动作

当前 Tool Loop 的决策结构包含三类动作：

  Action        含义               行为
  ------------- ------------------ ----------------------
  `final`       当前任务已可结束   停止工具循环
  `call_tool`   需要额外工具能力   发现并执行下一个工具
  `clarify`     缺少必要信息       请求用户补充信息

每个动作都有对应的结构校验。未知动作、缺少必填字段或包含不允许的字段时，不应直接进入工具执行。

### 工具结果引用

后续工具可以引用此前成功调用的工具结果。

例如，第一个工具返回：

``` json
{
  "success": true,
  "data": {
    "city_slug": "salt-lake-county-ut"
  }
}
```

第二个工具的参数可以这样表达：

``` json
{
  "city_slug": {
    "$tool_result": {
      "call_index": 1,
      "path": ["data", "city_slug"]
    }
  }
}
```

解析后，实际传递给工具的参数为：

``` json
{
  "city_slug": "salt-lake-county-ut"
}
```

引用规则：

-   `call_index` 从 1 开始。
-   `path` 从标准化工具输出 `output` 开始。
-   支持字典字段、多级嵌套和数组索引。
-   只允许引用更早且成功的工具调用。
-   不允许引用失败调用或未来调用。
-   不允许负数、零号、布尔值索引。
-   不允许访问不存在的字段或越界数组索引。
-   引用结构必须符合定义，不能携带额外字段。

------------------------------------------------------------------------

## 技术栈

### Agent Gateway

  技术                用途
  ------------------- ----------------------
  Python              主要开发语言
  FastAPI             HTTP API
  Pydantic            请求、响应与结构校验
  SQLAlchemy Async    异步 ORM
  PostgreSQL          关系型数据存储
  pgvector            向量存储和相似度检索
  Alembic             数据库迁移
  asyncio             异步任务执行
  Loguru              应用日志
  httpx               异步 HTTP 客户端
  OpenAI Python SDK   兼容模型 API 调用

### Embedding Server

  技术                用途
  ------------------- ---------------------
  FastAPI             Embedding HTTP API
  BGE-M3              文本 Embedding 模型
  FlagEmbedding       模型推理
  PyTorch             CPU 推理
  Transformers        模型支持
  Pydantic Settings   服务配置

### 外部服务

-   DeepSeek：LLM 推理。
-   PostgreSQL：Agent 数据、工具目录、RAG 数据和评测数据。
-   MCP Servers：提供外部工具能力。
-   Local Embedding Server：提供本地文本向量生成。

------------------------------------------------------------------------

## 仓库结构

当前仓库包含 Agent Gateway 和独立 Embedding
Server。以下为主要目录的逻辑说明；实际文件以仓库当前 `main` 分支为准。

``` text
agent-loop/
├── README.md
├── agent-gateway/
│   ├── app/
│   │   ├── api/                 # FastAPI 路由
│   │   ├── core/                # 配置、日志等基础设施
│   │   ├── db/                  # 数据库连接和 Base
│   │   ├── embedding/           # Embedding Provider / Space
│   │   ├── evaluation/          # Agent 评测模块
│   │   ├── executor/            # Execution Engine / Tool Loop
│   │   ├── intent/              # 意图识别
│   │   ├── llm/                 # LLM Client
│   │   ├── middleware/          # Trace Middleware
│   │   ├── models/              # SQLAlchemy Models
│   │   ├── observability/       # Trace / Span / Event 记录
│   │   ├── planner/             # Execution Planner
│   │   ├── rag/                 # RAG 检索与文档处理
│   │   ├── repositories/        # 数据访问层
│   │   ├── schemas/             # Pydantic Schemas
│   │   ├── services/            # Agent Services
│   │   └── tools/
│   │       ├── catalog/         # Tool Catalog / Runtime
│   │       ├── discovery/       # Tool Discovery
│   │       ├── adapters/        # 工具适配器
│   │       └── dispatcher.py    # 统一工具调度
│   ├── migrations/              # Alembic migrations
│   ├── scripts/                 # 测试与开发脚本
│   ├── .env.example
│   ├── alembic.ini
│   └── requirements.txt
└── embedding-server/
    ├── app/
    │   ├── main.py              # Embedding API
    │   ├── config.py            # 服务配置
    │   └── model.py             # BGE-M3 模型封装
    └── requirements.txt
```

> 目录树是模块级导航示意，不保证每个子目录在所有提交中都包含文件，也不应据此创建缺失目录。

------------------------------------------------------------------------

## 运行环境

此前开发环境使用：

  组件                 版本或配置
  -------------------- ----------------------------------------
  Python               3.14.10
  PostgreSQL           17.12
  pgvector             0.8.7
  Agent Gateway        8080
  Embedding Server     8090
  Embedding 模型       BAAI BGE-M3
  Embedding 维度       1024
  Embedding Provider   `local_bge`
  LLM Provider         DeepSeek
  LLM 模型             `deepseek-flash`（以实际 `.env` 为准）

项目依赖文件是当前安装依赖的依据。Python
版本和部分深度学习依赖可能受平台影响，建议在独立环境中安装和验证。

------------------------------------------------------------------------

## 快速开始

以下命令以 Windows PowerShell
为例。项目目录和模型路径请根据自己的机器修改。

### 1. 获取代码

``` powershell
git clone https://github.com/LY-Net/agent-loop.git
cd agent-loop
```

### 2. 准备 PostgreSQL

创建数据库：

``` sql
CREATE DATABASE agent_gateway;
```

确认 PostgreSQL 已安装 pgvector 扩展，然后在目标数据库执行：

``` sql
CREATE EXTENSION IF NOT EXISTS vector;
```

检查扩展：

``` sql
SELECT extname, extversion
FROM pg_extension
WHERE extname = 'vector';
```

数据库连接参数由 Agent Gateway 的环境变量控制。

### 3. 启动 Embedding Server

在新的 PowerShell 窗口：

``` powershell
cd embedding-server
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

BGE-M3 模型权重需要提前准备。模型路径通过 `EMBEDDING_MODEL_PATH`
配置。CPU 环境请确认 PyTorch 安装包与当前 Python、操作系统和 CPU
环境兼容；如果锁定版本无法在当前平台安装，应先核对项目依赖策略，不要随意混装不同版本。

Embedding Server 配置示例：

``` dotenv
APP_NAME=Local Embedding Server
APP_HOST=127.0.0.1
APP_PORT=8090
APP_DEBUG=false

EMBEDDING_MODEL_PATH=G:\models\bge-m3
EMBEDDING_MODEL_NAME=BAAI/bge-m3
EMBEDDING_DEVICE=cpu
EMBEDDING_USE_FP16=false

EMBEDDING_DIMENSION=1024
EMBEDDING_BATCH_SIZE=8
EMBEDDING_MAX_LENGTH=512
EMBEDDING_CPU_THREADS=6
```

启动：

``` powershell
uvicorn app.main:app --host 127.0.0.1 --port 8090
```

验证：

``` powershell
Invoke-RestMethod http://127.0.0.1:8090/health
```

Embedding API：

-   `GET /health`
-   `POST /embed`

`POST /embed` 请求示例：

``` json
{
  "texts": [
    "What is an AI agent?",
    "如何通过 MCP 调用外部工具？"
  ]
}
```

### 4. 配置 Agent Gateway

回到仓库根目录后进入 Gateway：

``` powershell
cd agent-gateway
Copy-Item .env.example .env
```

编辑 `.env`，至少配置：

``` dotenv
APP_NAME=Agent Gateway
APP_ENV=development
APP_DEBUG=true
APP_HOST=127.0.0.1
APP_PORT=8080

# 必须替换为随机强密钥；不要在生产环境使用示例值
ADMIN_API_TOKEN=replace-with-a-long-random-secret

DEEPSEEK_API_KEY=your-deepseek-api-key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash

EMBEDDING_PROVIDER=local_bge
EMBEDDING_BASE_URL=http://127.0.0.1:8090
EMBEDDING_MODEL_NAME=BAAI/bge-m3
EMBEDDING_DIMENSION=1024
EMBEDDING_TIMEOUT=60

DATABASE_HOST=127.0.0.1
DATABASE_PORT=5432
DATABASE_NAME=agent_gateway
DATABASE_USER=postgres
DATABASE_PASSWORD=your-database-password
```

`.env.example`
中的值仅用于展示配置格式。尤其不要保留默认管理令牌，也不要将真实 `.env`
提交到 Git。

### 5. 安装依赖并执行数据库迁移

建议使用独立 Python 环境。若使用现有 Conda 环境：

``` powershell
G:\conda\python.exe -m pip install --upgrade pip
G:\conda\python.exe -m pip install -r requirements.txt
```

执行 Alembic 迁移：

``` powershell
G:\conda\python.exe -m alembic upgrade head
```

检查当前迁移版本：

``` powershell
G:\conda\python.exe -m alembic current
G:\conda\python.exe -m alembic history
```

> 不要通过删除数据库或手动重建表来解决迁移问题。数据库结构变更应使用
> Alembic Migration，并在执行前确认目标数据库和备份状态。

### 6. 启动 Agent Gateway

确保 PostgreSQL 和 Embedding Server 正常运行，然后在 `agent-gateway`
目录执行：

``` powershell
G:\conda\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
```

### 7. 验证服务

健康检查：

``` powershell
Invoke-RestMethod http://127.0.0.1:8080/health
```

Swagger UI：

-   http://127.0.0.1:8080/docs

ReDoc：

-   http://127.0.0.1:8080/redoc

------------------------------------------------------------------------

## 环境变量配置

以下配置依据当前 `agent-gateway/app/core/config.py` 与 `.env.example`
整理。实际运行值以当前代码和本地 `.env` 为准。

### 应用配置

  -----------------------------------------------------------------------
  变量                    默认值/示例             说明
  ----------------------- ----------------------- -----------------------
  `APP_NAME`              `Agent Gateway`         应用名称

  `APP_ENV`               `development`           运行环境

  `APP_DEBUG`             `true`                  Debug 开关

  `APP_HOST`              `0.0.0.0`（代码默认）   服务监听地址

  `APP_PORT`              `8080`                  服务端口

  `ADMIN_API_TOKEN`       示例中为 `123456`       管理接口 Bearer
                                                  Token；必须替换
  -----------------------------------------------------------------------

### DeepSeek 配置

  变量                     默认值                         说明
  ------------------------ ------------------------------ ------------------
  `DEEPSEEK_API_KEY`       空                             DeepSeek API Key
  `DEEPSEEK_BASE_URL`      `https://api.deepseek.com`     API Base URL
  `DEEPSEEK_MODEL`         `deepseek-flash`（代码默认）   模型名称
  `DEEPSEEK_TIMEOUT`       `30`                           请求超时秒数
  `DEEPSEEK_MAX_RETRIES`   `2`                            LLM 请求重试次数

### Agent 与工具可靠性配置

  变量                             默认值 说明
  --------------------------- ----------- --------------------
  `AGENT_EXECUTION_TIMEOUT`         `120` Agent 总执行超时
  `TOOL_DISCOVERY_TIMEOUT`           `30` 工具发现超时
  `TOOL_EXECUTION_TIMEOUT`           `30` 工具执行超时
  `TOOL_MAX_RETRIES`                  `1` 工具最大重试次数
  `TOOL_RETRY_BACKOFF`              `0.2` 重试退避秒数
  `TOOL_RESULT_MAX_BYTES`       `1000000` 工具结果最大字节数
  `TOOL_ERROR_MAX_CHARS`           `4000` 错误信息最大字符数
  `MCP_REQUEST_TIMEOUT`              `30` MCP 请求超时

### Agent RAG 配置

  变量                               默认值 说明
  ------------------------------- --------- ------------------------
  `AGENT_RAG_TOP_K`                     `5` Agent RAG 检索数量
  `AGENT_RAG_MAX_CONTENT_CHARS`     `12000` 注入上下文的最大字符数
  `RAG_RETRIEVAL_TIMEOUT`              `30` RAG 检索超时

### Embedding 配置

  -------------------------------------------------------------------------------
  变量                          默认值                    说明
  ----------------------------- ------------------------- -----------------------
  `EMBEDDING_PROVIDER`          `local_bge`               Embedding Provider

  `EMBEDDING_BASE_URL`          `http://127.0.0.1:8090`   Embedding Server 地址

  `EMBEDDING_MODEL_NAME`        `BAAI/bge-m3`             模型名称

  `EMBEDDING_DIMENSION`         `1024`                    向量维度

  `EMBEDDING_TIMEOUT`           `60`                      HTTP 请求超时

  `EMBEDDING_BATCH_SIZE`        `8`                       推理批次大小

  `EMBEDDING_MAX_TEXTS`         `100`                     单次最大文本数

  `EMBEDDING_MAX_TEXT_LENGTH`   `4000`                    单条文本最大长度
  -------------------------------------------------------------------------------

### PostgreSQL 配置

  变量                  默认值            说明
  --------------------- ----------------- ------------
  `DATABASE_HOST`       `127.0.0.1`       数据库地址
  `DATABASE_PORT`       `5432`            数据库端口
  `DATABASE_NAME`       `agent_gateway`   数据库名称
  `DATABASE_USER`       `postgres`        数据库用户
  `DATABASE_PASSWORD`   空                数据库密码

### 日志配置

  变量          默认值   说明
  ------------- -------- ----------
  `LOG_LEVEL`   `INFO`   日志等级
  `LOG_DIR`     `logs`   日志目录

------------------------------------------------------------------------

## API 概览

FastAPI 自动生成完整 OpenAPI 文档，建议以运行时 `/docs`
和当前路由代码作为最终接口契约。

以下路径来自当前代码中已检查的 Router。请求字段和响应结构请以对应
Pydantic Schema 为准。

### 健康检查

  Method   Path        说明                     鉴权
  -------- ----------- ------------------------ ------
  GET      `/health`   Agent Gateway 健康检查   无

### Agent

  Method   Path            说明         鉴权
  -------- --------------- ------------ ------
  POST     `/agent/chat`   调用 Agent   无

请求示例：

``` json
{
  "user_id": "demo-user",
  "session_id": null,
  "message": "请帮我查询某个地区最近的公开会议",
  "metadata": {}
}
```

字段说明：

-   `user_id`：用户唯一标识，必填。
-   `session_id`：会话 ID，可选；继续对话时传入已有 ID。
-   `message`：用户输入，不能为空，最大长度由 Schema 限制。
-   `metadata`：扩展业务参数，默认为空对象。

响应模型包含：

-   `success`
-   `request_id`
-   `trace_id`
-   `session_id`
-   `message`
-   `data`
-   `error`

### Tool Server 管理

以下接口由管理端 Bearer Token 保护。

  Method   Path                                     说明
  -------- ---------------------------------------- ------------------------
  POST     `/tool-servers`                          注册 MCP Server
  GET      `/tool-servers`                          查询 Server 列表
  GET      `/tool-servers/{server_id}`              查询 Server 详情
  POST     `/tool-servers/{server_id}/connect`      连接 Server 并同步工具
  POST     `/tool-servers/{server_id}/sync`         手动重新同步工具
  POST     `/tool-servers/{server_id}/disconnect`   断开 Server

请求时添加：

``` http
Authorization: Bearer <ADMIN_API_TOKEN>
```

### Tool Discovery

  Method   Path                                说明
  -------- ----------------------------------- --------------------------
  POST     `/tool-discovery/search`            根据自然语言需求发现工具
  GET      `/tool-discovery/tools/{tool_id}`   按需加载工具完整 Schema

### RAG

  Method   Path                             说明
  -------- -------------------------------- ---------------------
  POST     `/rag/documents`                 创建或更新 RAG 文档
  DELETE   `/rag/documents/{document_id}`   删除 RAG 文档
  POST     `/rag/search`                    执行混合检索

RAG 管理路由受管理端鉴权保护。请求 Schema 请查看 `app/rag/schemas.py`。

### Trace 查询

  Method   Path                   说明
  -------- ---------------------- -------------------------------------
  GET      `/traces`              分页查询 Trace
  GET      `/traces/{trace_id}`   获取 Trace、Run、Span 和 Event 详情

Trace 查询受管理端鉴权保护。

### Evaluation

  Method   Path                                           说明
  -------- ---------------------------------------------- ------------------
  POST     `/evaluations/datasets`                        创建评测数据集
  GET      `/evaluations/datasets`                        查询数据集
  GET      `/evaluations/datasets/{dataset_id}`           获取数据集详情
  POST     `/evaluations/datasets/{dataset_id}/archive`   归档数据集
  POST     `/evaluations/datasets/{dataset_id}/cases`     添加评测用例
  GET      `/evaluations/datasets/{dataset_id}/cases`     查询评测用例
  POST     `/evaluations/runs`                            创建评测运行
  GET      `/evaluations/runs`                            查询评测运行
  GET      `/evaluations/runs/{run_id}`                   查询评测运行详情
  POST     `/evaluations/runs/compare`                    对比多个评测运行

Evaluation API 受管理端鉴权保护。

### Admin Console API

当前已检查到的管理接口包括：

  Method   Path                     说明
  -------- ------------------------ ----------------------
  GET      `/admin/session`         管理端会话状态
  POST     `/admin/agent/chat`      管理端 Agent 对话
  GET      `/admin/dashboard`       运行统计与资源概览
  GET      `/admin/system/config`   安全过滤后的系统配置

`/admin` 下还可能存在其他资源管理路由，请以 `/docs` 为准。

------------------------------------------------------------------------

## Agent Tool Loop

Tool Loop 是 Agent 的动态工具编排机制。

与只执行一次工具调用的简单 Function Calling 不同，Tool Loop
会把每次工具结果放入执行历史，再让 LLM 决定下一步动作。

### 执行步骤

1.  Planner 生成第一个 `TOOL_CALL` Step。
2.  Tool Loop 将 Step 交给 Dispatcher。
3.  Dispatcher 发现并执行具体工具。
4.  工具返回标准化结果。
5.  Tool Loop 构建 Tool History。
6.  LLM 根据用户原始问题、已有工具结果和错误信息作出决策。
7.  若需要继续，Tool Discovery 发现后续工具。
8.  后续工具仍然通过 Dispatcher 执行。
9.  达到最终条件后返回最终执行结果。

### 失败恢复

Dispatcher 可能返回标准失败结果，也可能在执行过程中抛出异常。

Tool Loop 会将 Dispatcher 抛出的普通 `Exception`
转换为统一失败记录，使后续决策能够看到失败原因并决定是否使用其他工具。

失败工具的结果不能被当作有效业务数据使用。工具调用历史应保留成功和失败记录，便于
LLM 决策和执行追踪。

### 执行边界

-   最大工具调用次数必须受限。
-   重复调用必须受到保护。
-   工具参数必须校验。
-   非法 LLM 决策不能直接执行。
-   失败调用不能被结果引用。
-   不能将未来工具调用作为当前参数来源。
-   工具执行必须经过统一 Dispatcher。

------------------------------------------------------------------------

## 工具发现与 MCP

### Tool Catalog 与 Tool Discovery 的职责边界

  组件                   职责
  ---------------------- ------------------------------------------
  Tool Server            外部 MCP Server 的连接配置和状态
  CatalogTool            工具元数据、描述、Schema 和状态
  Tool Discovery         根据语义需求发现候选工具
  Tool Runtime Factory   创建当前请求所需的运行时组件
  MCP Adapter            将 Catalog 工具定义适配为 MCP 可执行工具
  Tool Dispatcher        统一完成发现、加载、校验和执行

工具定义与工具执行实现分离。工具目录不应直接保存某个业务 Python
Handler。

### 接入 MCP Server 的基本步骤

1.  通过 Tool Server 管理接口注册 Server。
2.  配置符合 MCP 接入要求的连接信息和凭据。
3.  调用 Connect 接口测试连接并同步工具。
4.  检查同步结果和 Server 状态。
5.  检查 Catalog 中工具元数据和 Input Schema。
6.  使用 Tool Discovery 测试自然语言检索。
7.  通过 Agent 请求验证工具实际执行。

具体注册请求字段以 `ToolServerCreate` Schema 为准，不要照搬其他 MCP
Server 的配置格式。

### MCP 安全注意事项

MCP Server 可能代表调用方执行外部操作或访问敏感数据。只连接可信
Server，并根据工具用途设置权限、超时、确认要求和重试策略。

不要把 Access Key、Bearer Token
或其他凭据放入源代码、README、测试日志、Trace 输入输出、Git Commit
或公开截图。

------------------------------------------------------------------------

## RAG 与 Embedding

### Embedding Spaces

当前默认注册两个业务 Embedding Space：

  Space ID           用途
  ------------------ ------------------
  `rag_documents`    RAG 文档向量检索
  `tool_discovery`   MCP 工具语义发现

两个 Space 可以共用同一个 Embedding Provider，但拥有独立的 Space
ID、业务名称和索引配置。

### 本地 BGE-M3

Embedding Server 暴露：

-   `GET /health`
-   `POST /embed`

Agent Gateway 的 `LocalBGEProvider` 通过 HTTP 请求 Embedding
Server，并对返回向量进行基础结构检查。

当前开发环境使用 BGE-M3，向量维度为 1024，CPU 推理。

### RAG 检索

当前 RAG 具备：

-   文档写入与删除。
-   文档分块。
-   向量检索。
-   PostgreSQL 全文检索。
-   Trigram 检索。
-   混合检索。
-   RRF 排序融合。
-   检索评测脚本。

此前评测记录中 Hybrid Recall 为 0.9444、NDCG 为
0.9400。该数据来自特定评测集和历史运行，不应被理解为所有数据集上的准确率保证。

------------------------------------------------------------------------

## 可观测性

项目具备以下观测对象：

-   **AgentTrace**：一次外部请求对应的顶层追踪记录。
-   **AgentRun**：一次 Agent 执行记录。
-   **AgentSpan**：执行过程中的阶段或操作。
-   **AgentEvent**：执行过程中的事件。

HTTP Trace Middleware 会为请求生成 `request_id` 和
`trace_id`，并通过响应头返回：

``` http
X-Request-Id: <request-id>
X-Trace-Id: <trace-id>
```

日志也会关联 request_id 和 trace_id，便于排查请求。

Trace 查询 API 可以按条件查询 Trace，并读取关联的 Run、Span 和 Event。

生产环境需要进一步确认所有 Tool Loop 决策、Tool Discovery
和工具执行都已纳入完整 Span 结构，同时对敏感数据进行脱敏和大小限制。

------------------------------------------------------------------------

## Agent Evaluation

项目已包含 Agent Evaluation 的基础 API 和服务层。

主要对象：

-   Evaluation Dataset：评测数据集。
-   Evaluation Case：数据集中的测试用例。
-   Evaluation Run：一次评测运行。
-   Evaluation Metrics：评测指标。
-   Run Compare：不同评测运行之间的结果对比。

建议逐步建立以下指标：

-   意图识别准确率。
-   工具发现准确率。
-   工具参数正确率。
-   工具调用成功率。
-   多工具任务完成率。
-   最终答案准确性。
-   RAG Recall / MRR / NDCG。
-   执行耗时。
-   Token 消耗。
-   失败原因分布。

评测结果应可复现，保留数据集版本、模型名称、Prompt
版本和运行参数。不要只依赖最终答案的字符串相似度评价 Agent。

------------------------------------------------------------------------

## 测试

测试脚本位于 `agent-gateway/scripts/`。具体测试文件以当前分支为准。

### 运行测试

在 `agent-gateway` 目录执行：

``` powershell
G:\conda\python.exe -m scripts.test_agent_tool_failure_flow
G:\conda\python.exe -m scripts.test_tool_loop_result
G:\conda\python.exe -m scripts.test_tool_loop_resilience
```

也可以根据项目当前测试组织方式运行：

``` powershell
G:\conda\python.exe -m pytest
```

如果使用 pytest，请先检查项目是否存在 `pytest.ini`、`pyproject.toml` 或
`conftest.py` 中的特殊配置。

### 测试分类建议

  测试类型               目标
  ---------------------- -------------------------------------------------
  Unit Test              单个 Service、Resolver、Handler 的行为
  Integration Test       数据库、Catalog、Discovery、Dispatcher 组合行为
  MCP Integration Test   与真实 MCP Server 的通信和执行
  End-to-End Test        从 Agent API 到最终响应的完整链路
  Evaluation Test        在固定数据集上测量 Agent 任务表现

Mock 测试不能代替真实 MCP
集成测试。外部服务不可用时，应明确标注跳过原因。

------------------------------------------------------------------------

## 开发指南

### 推荐开发流程

1.  从 GitHub `main` 获取最新代码。
2.  检查本地分支和工作区，保护未提交修改。
3.  阅读目标模块及其调用方。
4.  阅读现有测试，确认当前行为。
5.  先提出最小改动方案。
6.  实现功能并增加针对性测试。
7.  运行新增测试和相关回归测试。
8.  检查数据库迁移、API 兼容性和日志安全。
9.  汇报改动文件、测试结果和剩余风险。
10. 经维护者确认后再提交和推送。

### 代码原则

-   优先复用现有 Service、Repository、Model 和 Adapter。
-   不把业务规则硬编码到通用 Dispatcher。
-   不为单个 MCP Server 编写专用执行分支。
-   数据库结构变更必须通过 Alembic Migration。
-   对外 API 的 Schema 变更应考虑兼容性。
-   工具执行错误必须可区分参数错误、业务错误、连接错误和超时。
-   对有副作用的工具，不应无条件自动重试。
-   不应为了通过测试而删除校验或放宽安全边界。

### Commit Message 示例

``` text
feat: 增强 Tool Loop 异常恢复与工具结果引用能力

- 捕获 Dispatcher 执行异常并转换为统一失败记录
- 支持工具调用失败后的备用工具执行
- 支持工具结果嵌套字段和数组索引引用
- 在工具执行前递归解析引用参数
- 增加工具结果引用合法性校验
- 新增 Tool Loop Resilience 测试
```

------------------------------------------------------------------------

## 安全建议

本项目仍处于持续开发阶段。部署到真实环境前，至少完成以下检查：

1.  将 `ADMIN_API_TOKEN` 设置为高强度随机值。
2.  不要在公网直接暴露未配置鉴权的管理接口。
3.  将 DeepSeek Key、MCP 凭据和数据库密码放入安全配置系统。
4.  不要把 `.env` 提交到版本控制。
5.  对 MCP Server 使用白名单或可信来源管理。
6.  对工具执行设置合理超时和最大结果大小。
7.  只对明确只读或幂等且非破坏的工具自动重试。
8.  对创建、删除、修改等有副作用的操作设计确认与幂等策略。
9.  对 Trace 和日志中的敏感参数进行脱敏。
10. 为 PostgreSQL 建立备份与恢复策略。
11. 生产环境关闭 Debug。
12. 使用反向代理、TLS 和网络访问控制保护 API。
13. 限制管理接口访问来源。
14. 对工具调用、模型请求和 Agent 总执行时长设置预算。

特别注意：当前配置代码存在开发默认值，`.env.example`
也包含示例管理令牌。部署前必须替换，不可将示例配置直接用于生产环境。

------------------------------------------------------------------------

## 常见问题

### 1. Agent Gateway 启动失败，提示数据库连接错误

检查：

-   PostgreSQL 服务是否启动。
-   数据库是否存在。
-   用户名和密码是否正确。
-   端口是否正确。
-   `.env` 是否位于 `agent-gateway` 工作目录。
-   是否已执行 Alembic Migration。

### 2. Embedding Server 连接失败

检查：

-   Embedding Server 是否启动。
-   `EMBEDDING_BASE_URL` 是否正确。
-   `/health` 是否正常。
-   模型权重目录是否存在。
-   CPU 推理依赖是否安装成功。

### 3. 向量维度不匹配

确认以下配置一致：

-   Embedding Server 的 `EMBEDDING_DIMENSION`。
-   Agent Gateway 的 `EMBEDDING_DIMENSION`。
-   PostgreSQL 中对应 Embedding Space 的维度。
-   已有向量索引和模型 Fingerprint。

不要在不检查已有数据的情况下直接修改向量维度。

### 4. MCP Server 连接成功，但工具发现不到

依次检查：

1.  Server 是否处于可用状态。
2.  工具是否成功同步到 Catalog。
3.  工具状态是否为 active。
4.  工具 Embedding 是否生成。
5.  `tool_discovery` Space 是否可用。
6.  查询语义是否能表达工具实际能力。
7.  工具描述是否足够清晰。
8.  候选工具是否因相似度接近而产生歧义。

不要先通过硬编码工具名称解决语义发现问题。

### 5. 工具调用失败

检查：

-   工具 Input Schema。
-   必填参数和参数类型。
-   MCP Server 是否在线。
-   工具是否需要用户确认。
-   工具执行超时。
-   工具返回结果是否超过大小限制。
-   Trace 中的错误信息和 Span 状态。

### 6. Alembic Migration 失败

先检查：

``` powershell
G:\conda\python.exe -m alembic current
G:\conda\python.exe -m alembic heads
G:\conda\python.exe -m alembic history
```

确认迁移链、数据库当前版本和模型状态。不要直接删除数据库或手工修改
`alembic_version` 来绕过问题。

------------------------------------------------------------------------

## 开发路线图

以下为后续建议方向，不代表全部已经实现。

### Phase 1：Agent 主链路完善

-   验证 AgentService 与 ToolLoopHandler 的集成。
-   验证 ExecutionEngine 的异常与状态处理。
-   验证 Planner 首次工具调用和后续动态调用。
-   验证 `final`、`clarify` 和最大调用次数边界。

### Phase 2：真实多工具集成

-   使用真实 MCP Server 进行只读多工具链路测试。
-   验证工具 A 的结果能正确传入工具 B。
-   验证空结果、失败、缺参和超时场景。
-   保持工具发现和执行逻辑通用。

### Phase 3：可观测性完善

-   完整记录 LLM 决策。
-   完整记录 Tool Discovery。
-   完整记录工具执行。
-   建立 Trace 回放和错误定位能力。
-   完善敏感信息脱敏。

### Phase 4：可靠性与安全

-   完善 Agent 总执行时间预算。
-   完善工具取消和超时控制。
-   完善安全重试和幂等性策略。
-   完善工具确认机制。
-   限制工具结果大小和上下文长度。

### Phase 5：Planner 与意图识别

-   多意图识别。
-   参数缺失检测。
-   实体和时间范围抽取。
-   计划约束检查。
-   更可靠的澄清与恢复机制。

### Phase 6：RAG 与 Tool Discovery 协同

-   将 RAG 上下文更好地融入 Planner。
-   提升相似工具区分能力。
-   基于 Schema 检查候选工具是否可执行。
-   在工具选择不确定时支持澄清。

### Phase 7：Agent Evaluation

-   数据集版本管理。
-   可重复评测运行。
-   工具调用轨迹评分。
-   任务完成率和答案质量评测。
-   模型、Prompt 和策略版本对比。

------------------------------------------------------------------------

## 参考项目与文档

本项目的 README 组织方式参考了成熟开源 Agent
项目常见的文档结构，包括项目定位、核心概念、架构图、快速开始、配置、示例、测试、安全和贡献指南。以下项目可作为架构与文档设计的参考，不代表本项目基于它们构建或与其
API 兼容。

-   [OpenAI Agents
    SDK](https://github.com/openai/openai-agents-python)：Agent、Tools、MCP、Sessions、Tracing
    等概念和开发文档组织。
-   [Agent-Lab](https://github.com/btech-software/agent-lab)：FastAPI、PostgreSQL、Agent
    工作流、观测与评测体系的项目说明方式。
-   [Model Context
    Protocol](https://github.com/modelcontextprotocol)：MCP 协议和 SDK
    生态。
-   [FastAPI](https://github.com/fastapi/fastapi)：API 项目结构、交互式
    OpenAPI 文档和开发体验。
-   [pgvector](https://github.com/pgvector/pgvector)：PostgreSQL
    向量检索扩展。
-   [FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding)：BGE
    系列模型和 Embedding 相关实现。

------------------------------------------------------------------------

## 贡献

欢迎通过 Issue 讨论：

-   Bug 报告。
-   架构建议。
-   功能需求。
-   文档改进。
-   测试用例补充。

提交代码前请：

1.  说明问题和预期行为。
2.  尽量保持改动范围清晰。
3.  增加或更新测试。
4.  运行相关回归测试。
5.  避免提交密钥、日志、数据库备份和模型权重。
6.  对数据库变更提供 Migration。

------------------------------------------------------------------------

## 许可证

请以仓库根目录中的 `LICENSE`
文件为准。如果仓库尚未提供许可证文件，在维护者明确选择许可证之前，不应默认声明项目采用
MIT、Apache-2.0 或其他开源许可证。
