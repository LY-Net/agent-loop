# Agent Gateway / Agent Loop 项目交接文档

> **用途：** 将当前项目状态、已完成工作、开发约束和后续路线交接给
> Codex。
>
> **交接原则：** 先审查 GitHub `main`
> 的真实代码，再制定实施计划；不推倒重来，不重复造轮子，不针对单个 MCP
> Server 编写特例。

------------------------------------------------------------------------

## 1. 项目目标

本项目是一个基于 Python、FastAPI、PostgreSQL、RAG 和 MCP 的通用 Agent
网关。

-   GitHub 仓库：`LY-Net/agent-loop`
-   本地项目目录：`D:\\AgentLoopRag\\agent-gateway`
-   Embedding Server：`D:\\AgentLoopRag\\embedding-server`

最终目标是构建一个通用 Agent 执行框架，使 Agent
能够理解用户意图、检索知识、发现工具、动态调用多个工具、根据执行结果调整后续步骤，并完整记录和评测执行过程。

核心能力：

1.  用户自然语言理解和意图识别。
2.  基于 RAG 的知识检索。
3.  基于语义向量的工具发现。
4.  MCP Server 接入与工具动态同步。
5.  通用工具执行和参数 Schema 校验。
6.  Agent 多工具连续调用（Tool Loop）。
7.  工具异常处理、失败恢复和结果引用。
8.  Agent 执行过程追踪与可观测性。
9.  后续建设 Agent 评测体系。

核心设计原则：

-   不针对某个 MCP Server 或某个工具编写特殊逻辑。
-   所有工具统一经过 Tool Catalog、Tool Discovery、Dispatcher 和 MCP
    Adapter。
-   工具发现使用语义检索，不依赖工具名称精确匹配。
-   保留现有 ExecutionEngine 和 Planner 架构。
-   Agent Loop 应是通用执行能力，而不是业务特例。
-   优先完善框架，再考虑 RAG 检索效果调优。
-   所有工具调用都必须经过统一的参数校验和执行流程。

------------------------------------------------------------------------

## 2. 技术环境

### 2.1 技术栈

  项目         当前配置
  ------------ ------------------
  Python       3.14.10
  Web 框架     FastAPI
  数据库       PostgreSQL 17.12
  ORM          SQLAlchemy Async
  数据库迁移   Alembic
  向量扩展     pgvector 0.8.7
  Embedding    BGE-M3
  LLM          DeepSeek
  工具协议     MCP
  异步执行     asyncio

### 2.2 服务配置

**Agent Gateway**

-   FastAPI 服务端口：8080
-   应用入口：`app.main:app`

**Embedding Server**

-   服务端口：8090
-   模型：BAAI BGE-M3
-   Provider：`local_bge`
-   向量维度：1024
-   运行设备：CPU
-   模型目录：`G:\\models\\bge-m3`

**DeepSeek**

-   API URL：`https://api.deepseek.com`
-   模型：`deepseek-flash`
-   Timeout：30 秒
-   Retries：2

**PostgreSQL**

-   数据库：`agent_gateway`
-   版本：17.12
-   安装目录：`G:\\PostgreSQL\\17`

**Python**

-   Python 环境：`G:\\conda\\python.exe`
-   Python 版本：3.14.10

测试命令优先采用：

``` powershell
G:\conda\python.exe -m scripts.test_xxx
```

> 以上是目前掌握的环境配置。Codex
> 开始工作时应核对当前配置文件和环境变量，不要把本文中的配置值直接覆盖到项目配置中，也不要在报告或代码中输出密钥。

------------------------------------------------------------------------

## 3. 已完成模块与当前状态

以下内容来自此前开发和测试记录。它们代表已有实现和测试证据，不代表所有生产级边界条件都已验证。Codex
必须以 GitHub `main` 当前代码为准逐项核实。

### 3.1 Agent 基础框架

已实现或已有基础设施：

-   AgentService
-   ExecutionEngine
-   Planner
-   Executor
-   Tool Dispatcher
-   Agent Session
-   Agent Run
-   Agent Trace
-   Agent Span
-   Agent Event
-   ClarificationManager

已具备基础执行流程：

`用户输入 → 意图识别 → 规划 → 执行 → 结果返回 → Trace 记录`

要求：保留现有 ExecutionEngine 和 Planner，不要为了实现 Tool Loop
重写整套执行架构。

### 3.2 RAG 知识检索模块

已有能力：

-   RAG 文档检索基础框架。
-   Embedding Space 管理。
-   本地 BGE-M3 Embedding。
-   文档向量写入。
-   PostgreSQL pgvector 检索。
-   全文检索 FTS。
-   Trigram 检索。
-   混合检索 Hybrid Search。
-   RRF 排序融合。
-   文档分块与重新写入。
-   RAG 评测脚本。

当前已知配置：

-   RAG Space：`rag_documents`
-   HNSW：`m=16`，`ef_construction=64`
-   `RRF_K=60`
-   `candidate_k=max(top_k*4,20)`
-   `candidate_k` 上限：200

此前评测记录：

-   Hybrid Recall：0.9444
-   Hybrid NDCG：0.9400
-   Vector Recall：0.8889

当前策略：暂不继续调优 RAG 参数，优先完成 Agent
框架。除非审查发现明确缺陷，不要把 RAG 参数调优作为当前第一优先级。

### 3.3 Embedding 服务

已有能力：

-   CPU 模式 BGE-M3 部署。
-   ModelScope 模型加载。
-   Embedding API。
-   1024 维向量生成。
-   模型 Fingerprint 管理。
-   Embedding Space 元数据恢复。
-   多个 Embedding Space 支持。

数据库此前存在两个 Space：

-   `rag_documents`
-   `tool_discovery`

两个 Space 使用同一套 BGE-M3 模型配置，这是有意设计。

### 3.4 Tool Catalog

已有能力：

-   Tool Server 配置管理。
-   CatalogTool 工具元数据管理。
-   MCP Server 工具同步。
-   工具 Schema 存储。
-   工具启用、禁用和状态管理。
-   工具删除和过期状态处理。
-   同步失败保护。
-   工具元数据与执行实现分离。

设计原则：

-   Tool Catalog 只管理工具定义和元数据，不直接保存 Python Handler。
-   同名工具允许来自不同 Server，通过 Source Key 区分。
-   工具 Schema 使用 JSONB 保存。

### 3.5 Tool Discovery

已有能力：

-   工具语义 Embedding。
-   工具向量检索。
-   Tool Discovery Space。
-   工具元数据与向量快照同步。
-   工具重复同步处理。
-   失效工具清理。
-   Embedding 失败回滚保护。

工具发现以语义相似度为基础，而不是只依赖工具名称。

### 3.6 MCP 接入

已有能力：

-   MCP Server 配置。
-   MCP 连接管理。
-   MCP 工具列表同步。
-   MCP Adapter。
-   MCP 工具参数 Schema 映射。
-   MCP 工具调用。
-   工具执行结果标准化。

已接入并验证过 OpenCity MCP：

-   MCP URL：`https://mcp.opencityrecord.org/mcp`
-   Server 名称：`opencity-record`
-   曾成功同步 15 个工具，Embedding 数量为 15。
-   已验证 Salt Lake County 查询链路。

曾见到的工具包括：

-   `find_city`
-   `get_meeting`
-   `search`
-   `search_meetings`
-   `search_documents`
-   `upcoming_meetings`
-   `whats_changed`
-   `list_officials`
-   `application_timeline`
-   `fetch`

注意：以上工具名称和同步数量是此前记录，当前是否仍存在必须以当前 MCP
Server 和数据库状态为准。不要在代码中硬编码这些工具。

**重要：不要为 OpenCity 编写特殊调用逻辑。它只是一个 MCP Server
示例，最终架构必须支持任意符合规范的 MCP Server。**

### 3.7 Tool Runtime Factory

此前测试通过的能力：

-   Tool Runtime Factory。
-   CatalogService 注入。
-   ToolRegistry 注入。
-   MCP Provider 注入。
-   Catalog 和 Discovery 共享 Session。
-   动态工具 Adapter 创建。
-   工具运行时组件统一初始化。

Codex 应检查其当前实现、依赖注入关系和生命周期管理，不要重复创建同类
Factory。

### 3.8 Agent Tool Loop

这是最近完成的核心模块。

目标：首次工具调用由 Planner 提供，后续工具调用由 LLM
根据前面工具的真实执行结果动态决定。

逻辑流程：

`首次工具调用 → Dispatcher → 工具结果 → LLM 决策 → Tool Discovery → Dispatcher → 后续工具执行 → 继续循环 → 最终回答`

此前已实现的能力：

-   ToolLoopHandler。
-   首次工具调用。
-   LLM 后续动作决策。
-   `final` 动作。
-   `call_tool` 动作。
-   `clarify` 动作。
-   最大工具调用次数限制。
-   重复工具调用防护。
-   工具参数校验。
-   工具执行历史记录。
-   成功和失败调用统计。
-   工具结果汇总。
-   工具失败信息传递给 LLM。
-   失败工具结果隔离。
-   备用工具执行。
-   Dispatcher 异常捕获。
-   工具结果引用。
-   嵌套参数递归解析。
-   非法引用校验。

#### 工具结果引用格式

当前实现支持的引用形式示例：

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

约定：

-   `call_index` 从 1 开始。
-   `path` 从标准化工具输出 `record["output"]` 开始。
-   支持字典字段。
-   支持多级嵌套。
-   支持数组索引。
-   只允许引用更早且执行成功的工具调用。
-   失败调用、未来调用、非法索引、字段缺失、类型不匹配等情况必须拒绝。

### 3.9 Tool Loop 已通过的测试记录

以下是此前用户实际运行并反馈通过的测试。Codex 接手后必须在当前 `main`
上重新核实测试文件是否存在并运行，不要只引用本文结果。

**A. 工具失败流程**

``` powershell
G:\conda\python.exe -m scripts.test_agent_tool_failure_flow
```

此前通过：

-   首次工具调用失败。
-   备用工具调用成功。
-   两次调用均被保留。
-   成功和失败数量统计正确。
-   Prompt 同时包含有效数据和错误信息。
-   失败工具的数据不会被当成有效业务数据。
-   全部工具失败时，LLM 不会被误导为工具已经成功。

**B. Tool Loop 结果统计**

``` powershell
G:\conda\python.exe -m scripts.test_tool_loop_result
```

此前通过：

-   工具失败状态进入 Tool History。
-   错误信息传递给 LLM。
-   失败调用统计正确。
-   不会错误报告全部成功。

**C. Tool Loop Resilience**

``` powershell
G:\conda\python.exe -m scripts.test_tool_loop_resilience
```

2026-12-07 用户提供的最新结果为 `ALL TESTS PASSED`。

TEST 1：EXCEPTION FALLBACK

-   Dispatcher 异常被捕获。
-   异常转换为统一失败记录。
-   Tool Loop 继续执行备用工具。
-   备用工具成功。
-   两次调用均被保留。

TEST 2：NESTED REFERENCES

-   字典字段引用。
-   多级嵌套字段引用。
-   数组索引引用。
-   嵌套参数递归解析。

TEST 3：REFERENCE IN LOOP

-   Tool Loop 正确解析结果引用。
-   Dispatcher 收到真实参数值。
-   引用标记不会传入实际工具。
-   两次工具调用全部成功。

TEST 4：INVALID REFERENCES

-   引用失败调用。
-   引用未来调用。
-   引用零号调用。
-   布尔值调用索引。
-   不存在的字段。
-   数组索引越界。
-   字典字段类型错误。
-   数组索引类型错误。
-   `path` 类型错误。
-   引用结构包含额外字段。

**结论：Tool Loop 的专项测试曾全部通过，但仍需完成主流程集成和真实 MCP
多工具链路验证。**

------------------------------------------------------------------------

## 4. 当前进度判断

目前已完成的主要基础设施：

1.  Agent 基础执行框架。
2.  RAG 基础设施。
3.  本地 Embedding 服务。
4.  Tool Catalog。
5.  Tool Discovery。
6.  MCP 接入。
7.  Tool Runtime Factory。
8.  Tool Dispatcher。
9.  Agent Tool Loop 基础能力。
10. 工具异常恢复。
11. 工具结果引用。
12. 对应的基础和专项测试。

当前工作重点已经从"搭建基础设施"转向：

**完善通用 Agent 执行能力、提高执行可靠性、补齐可观测性和端到端测试。**

重要说明：

-   Tool Loop 专项测试通过，不等于 Agent API
    的完整请求链路已经全部打通。
-   Mock 测试通过，不等于真实 MCP 多工具连续执行已经验证。
-   已存在 Trace 模型，不等于 Tool Loop 的每一步都已经正确写入 Trace。
-   以上未验证事项必须通过代码审查和实际测试确认，不要将其描述为已经完成。

------------------------------------------------------------------------

## 5. 后续开发路线与优先级

请按阶段推进。每一阶段先审查，再确定改动，再测试。不要一次性大规模重构。

### 第一阶段：审查并完善 Tool Loop 主流程

**优先级：最高。**

专项测试虽然通过，但仍需审查完整执行链路。

重点检查：

1.  ToolLoopHandler 是否正确注册到 AgentService。
2.  ExecutionEngine 是否能够正确调用 ToolLoopHandler。
3.  Planner 的首次工具调用与后续工具调用是否统一。
4.  后续工具是否全部经过 Tool Discovery。
5.  后续工具是否全部经过 Tool Dispatcher。
6.  是否所有工具都经过 Schema 校验。
7.  `in_your_plan=false` 是否能够立即停止工具调用。
8.  `max_tool_calls` 是否在所有执行路径下生效。
9.  重复调用检测是否能够正确识别参数相同的调用。
10. `final` 和 `clarify` 是否正确终止循环。
11. 工具执行超时、取消和异常是否有明确处理。
12. LLM 返回非法 JSON 或非法 action 时是否能够安全处理。

特别关注：

-   是否存在异常路径绕过统一失败记录。
-   是否可能在达到最大调用次数后仍执行工具。
-   是否可能重复调用工具造成无限循环。
-   是否可能把失败工具的数据传递成有效业务数据。
-   是否可能因为一次工具失败而丢失之前的有效结果。
-   是否存在对工具发现结果或工具参数的信任边界问题。

本阶段先审查现有代码和测试，确认问题后再修改。

### 第二阶段：真实多工具链路集成测试

**优先级：最高。**

当前已有 Mock 测试，需要进一步验证真实 Agent 多工具连续执行。

建议使用 OpenCity MCP 作为真实测试对象，但不得把 OpenCity
特殊逻辑写入通用框架。

建议验证链路：

`find_city → upcoming_meetings`

实际测试前必须：

1.  读取当前工具目录中的真实工具定义。
2.  确认两个工具的真实 Schema。
3.  确认必填参数、可选参数和默认值。
4.  确认第一个工具的真实返回结构。
5.  根据真实返回字段设计结果引用。
6.  不允许假定字段一定存在。
7.  测试时保护 access key，不得写入代码、日志或交接报告。

重点验证：

1.  用户提出需要多个步骤的问题。
2.  Planner 选择第一个工具。
3.  第一个工具返回真实结果。
4.  LLM 根据真实结果决定下一步。
5.  Tool Discovery 找到合适的后续工具。
6.  LLM 根据前一次结果构造参数。
7.  `$tool_result` 引用解析成功。
8.  Dispatcher 执行后续工具。
9.  LLM 根据最终结果生成自然语言回答。

还需要覆盖：

-   第一个工具返回空结果。
-   第一个工具返回失败。
-   后续工具发现不到。
-   后续工具参数不完整。
-   中间步骤执行异常。
-   所有工具失败。
-   LLM 主动结束。
-   超过最大调用次数。

### 第三阶段：Agent 执行可观测性

**优先级：高。**

项目已有：

-   AgentTrace
-   AgentRun
-   AgentSpan
-   AgentEvent
-   AgentSession

需要审查 Tool Loop 是否完整记录执行过程。

建议实现或补齐：

1.  每次 Tool Loop 执行有明确记录。
2.  每次 LLM 决策有独立记录。
3.  每次 Tool Discovery 有记录。
4.  每次工具执行有记录。
5.  成功和失败状态明确。
6.  记录必要的工具输入参数。
7.  记录工具输出结果或受控摘要。
8.  记录异常和错误信息。
9.  记录每一步耗时。
10. 能通过 `trace_id` 还原完整执行链路。

建议形成如下 Span 结构：

``` text
Agent Run
├── Planner Span
└── Tool Loop Span
    ├── LLM Decision Span
    ├── Tool Discovery Span
    ├── Tool Execution Span
    ├── LLM Decision Span
    ├── Tool Discovery Span
    └── Tool Execution Span
```

注意：

-   不要重复创建已有 Trace、Run、Span、Event 基础设施。
-   先审查现有 Model、Repository、Service 和写入方式，再决定如何扩展。
-   敏感参数、凭据和个人数据不能不加区分地写入日志。
-   需要考虑输入输出大小限制和日志脱敏。

### 第四阶段：工具执行可靠性

**优先级：高。**

逐步完善：

1.  工具超时控制。
2.  工具取消机制。
3.  MCP 连接异常处理。
4.  MCP Server 断开后的状态处理。
5.  工具执行重试策略。
6.  重试次数限制。
7.  幂等性考虑。
8.  参数校验失败处理。
9.  工具返回异常数据处理。
10. 工具结果大小限制。
11. 循环调用预算限制。
12. 总体执行时间限制。

重要约束：

重试策略不能简单地对所有工具自动重试。对于有副作用的工具，例如创建、删除、修改操作，必须考虑幂等性，避免网络异常导致重复执行。

### 第五阶段：意图识别与 Planner 完善

**优先级：中高。**

建议完善：

1.  用户意图识别。
2.  业务实体识别。
3.  时间范围识别。
4.  地理位置识别。
5.  缺失参数识别。
6.  多意图识别。
7.  工具能力匹配。
8.  执行计划生成。
9.  计划约束检查。
10. 澄清机制。

需要明确区分：

-   用户真正想做什么。
-   需要哪些工具能力。
-   哪些参数已经具备。
-   哪些参数需要从 RAG 或工具结果获取。
-   哪些参数必须询问用户。
-   哪些工具不允许调用。

不要把意图识别简单实现成关键词匹配。

### 第六阶段：RAG 与 Tool Discovery 协同

**优先级：中。**

RAG 和 Tool Discovery 已分别具备基础能力，下一步考虑让 Agent 同时利用：

-   RAG：发现业务知识和上下文。
-   Tool Discovery：发现可执行工具。
-   Planner：决定执行路径。
-   Tool Loop：根据结果动态调整执行步骤。

重点关注：

1.  RAG 检索结果如何进入 Planner。
2.  Tool Discovery 如何结合用户真实意图。
3.  如何避免相似工具误匹配。
4.  如何处理多个工具分数接近的情况。
5.  如何根据工具 Schema 判断参数是否满足。
6.  是否需要引入工具发现置信度阈值。
7.  是否需要在工具选择不确定时进行澄清。

先做好现有模块协同，不要急于增加复杂算法。

### 第七阶段：Agent 评测中台

**优先级：中长期。**

建议建设独立的 Agent Evaluation 能力：

1.  测试数据集管理。
2.  用户问题与标准答案管理。
3.  意图识别准确率。
4.  工具发现准确率。
5.  工具参数正确率。
6.  工具调用成功率。
7.  多工具执行成功率。
8.  任务完成率。
9.  最终答案准确性。
10. RAG Recall、MRR、NDCG。
11. 执行耗时。
12. Token 消耗。
13. 失败原因统计。
14. 不同模型和 Prompt 版本对比。

评测指标应尽量可量化、可复现。不要把 Agent
评测简单等同于最终答案的文本相似度。

------------------------------------------------------------------------

## 6. 建议的目标架构

以下是目标逻辑结构，不代表当前代码目录或模块边界必须与图完全一致。Codex
应先映射现有实现，再提出必要调整。

``` text
User
  |
  v
API Gateway
  |
  v
Agent Service
  |
  +----------------------+
  |                      |
  v                      v
Intent Recognition      Session / Context
  |
  v
Planner
  |
  +----------------------+
  |                      |
  v                      v
RAG Retrieval       Tool Discovery
  |                      |
  +----------+-----------+
             |
             v
       Execution Engine
             |
             v
       Tool Loop Handler
             |
             v
       LLM Decision
             |
       +-----+------+
       |            |
       v            v
     Final       Call Tool
                    |
                    v
              Tool Discovery
                    |
                    v
               Tool Catalog
                    |
                    v
               Tool Runtime
                    |
                    v
               Dispatcher
                    |
                    v
                MCP Adapter
                    |
                    v
                MCP Server
                    |
                    v
                Tool Result
                    |
                    +------> Tool Loop
                                |
                                v
                           Final Answer

整个执行过程由 Agent Trace / Run / Span / Event 记录。
```

------------------------------------------------------------------------

## 7. 开发约束（必须遵守）

### 7.1 代码来源与分支

唯一代码依据：GitHub `LY-Net/agent-loop` 的 `main` 分支。

每次开始任务：

1.  获取或检查最新 `main`。
2.  检查工作区状态和当前分支。
3.  检查相关文件和现有测试。
4.  确认代码实际状态。
5.  再开始修改。

不要凭历史聊天记录猜测代码结构。不要假设本文描述的实现仍与当前代码完全一致。

如果本地代码和远程 `main` 不一致，先检查差异，不要直接覆盖。

### 7.2 架构与修改方式

-   尽量沿用已有架构。
-   不要为了实现一个功能大规模重构。
-   不要重复创建已有 Service、Repository 和 Model。
-   不要引入没有必要的新依赖。
-   不要为单个 MCP Server 或工具增加特殊分支。
-   保持现有 API 兼容性。
-   数据库变更必须使用 Alembic Migration。
-   不能随意清空数据库或重建现有表。
-   修改前先检查调用方、被调用方和测试覆盖。
-   不要为了让测试通过而削弱校验或删除已有功能。
-   不要在代码、测试样例或日志中硬编码真实密钥。

### 7.3 测试要求

每一个开发阶段都必须有测试。

执行顺序：

1.  先运行相关旧测试。
2.  再增加新测试。
3.  执行新增测试。
4.  执行相关回归测试。
5.  确认全部通过后再结束当前阶段。

测试优先使用：

``` powershell
G:\conda\python.exe -m scripts.test_xxx
```

不要只报告代码已经写完，必须给出实际测试命令和结果。

如果测试依赖外部服务、真实 MCP
或密钥，应明确区分单元测试、集成测试和真实环境测试，不得把 Mock
测试说成真实环境验证。

### 7.4 修改交付格式

每完成一个阶段，向用户汇报：

-   本阶段完成内容。
-   修改文件列表。
-   新增文件列表。
-   数据库是否发生变化。
-   是否需要执行 Migration。
-   测试命令。
-   测试结果。
-   尚存问题。
-   下一步计划。

如果需要用户手动修改本地文件：

-   优先提供完整文件内容。
-   明确写出文件路径。
-   不要只给零散代码片段，让用户猜测放置位置。

### 7.5 Git 要求

-   不要未经用户授权直接提交。
-   不要未经用户授权推送。
-   每个阶段完成后提供中文 Commit Message。
-   不要覆盖用户尚未提交的本地修改。
-   不要自动执行破坏性 Git 操作。

------------------------------------------------------------------------

## 8. Codex 接手后的第一项任务：只审查，暂不编码

**不要一上来就修改代码。先完成以下审查并提交报告。**

### 任务 A：确认当前代码状态

检查以下目录（以 `main` 实际结构为准）：

-   `app/agent`
-   `app/planner`
-   `app/executor`
-   `app/tools`
-   `app/rag`
-   `app/services`
-   `app/models`
-   `app/repositories`
-   `scripts`

如果目录不存在，不要自行假定其内容；根据真实项目结构说明实际模块位置。

重点读取：

-   AgentService
-   ExecutionEngine
-   Planner
-   ToolLoopHandler
-   Tool Dispatcher
-   Tool Discovery
-   Tool Catalog
-   Tool Runtime Factory
-   MCP Adapter
-   Agent Trace 相关代码

### 任务 B：审查 Tool Loop 完整链路

确认：

1.  AgentService 是否正确注册 ToolLoopHandler。
2.  Planner 是否正确产生首次工具调用。
3.  后续调用是否正确经过 Tool Discovery。
4.  所有工具是否统一经过 Dispatcher。
5.  Schema 是否在执行前校验。
6.  结果引用是否正确解析。
7.  工具异常是否统一处理。
8.  最大调用次数是否严格生效。
9.  重复调用是否受到限制。
10. `final`、`clarify` 是否正确结束执行。
11. `in_your_plan=false` 是否立即阻止工具调用。
12. Trace 是否能够记录完整执行过程。

### 任务 C：运行回归测试

优先运行：

``` powershell
G:\conda\python.exe -m scripts.test_agent_tool_failure_flow

G:\conda\python.exe -m scripts.test_tool_loop_result

G:\conda\python.exe -m scripts.test_tool_loop_resilience
```

如果测试文件名称或代码已发生变化，以 `main`
实际情况为准。若测试失败，先分析失败原因，不要直接修改测试来绕过问题。

### 任务 D：提交审查报告

报告至少包含：

1.  当前实际架构图。
2.  已完成模块清单。
3.  已通过的测试清单及本次实际运行结果。
4.  当前 Tool Loop 实际执行链路。
5.  AgentService、ExecutionEngine、Planner 与 Tool Loop 的集成关系。
6.  已发现的问题。
7.  尚未完成的功能。
8.  推荐的下一阶段开发任务及优先级。
9.  每项任务涉及的文件。
10. 对现有架构的风险评估。
11. 哪些内容只是历史记录、尚未在当前 `main` 上确认。

完成审查后，先给用户报告。不要一次性重写整个项目。

------------------------------------------------------------------------

## 9. 对 Codex 的额外建议

以下是交接时最重要的实施建议。

### 建议一：先确认 Tool Loop 是否真正融入 Agent 主流程

Tool Loop 专项测试通过，只能证明局部逻辑符合测试预期，不能证明真实 Agent
请求已经完整经过 Tool Loop。

优先确认：

-   API 请求是否进入正确的 AgentService。
-   AgentService 是否调用 ExecutionEngine。
-   ExecutionEngine 是否进入 ToolLoopHandler。
-   Planner 的首次工具调用是否正确传递。
-   后续工具发现、参数校验和执行是否都走统一链路。
-   最终结果是否正确回到 API 响应。

这是当前最值得优先确认的架构问题。

### 建议二：优先打通真实多工具链路

Mock
测试已经覆盖异常恢复、参数引用和失败隔离。下一步的价值不在于继续堆叠大量相似
Mock，而在于验证真实 MCP 工具之间的数据传递。

建议先选一个真实、可重复、低风险的只读查询场景，验证：

`用户问题 → Planner → 工具 A → 结果引用 → 工具 B → 最终回答`

不要一开始选择会创建、删除或修改数据的工具。真实测试必须控制请求范围、超时和凭据暴露风险。

### 建议三：把 Trace 做完整，而不是另建一套日志系统

项目已经有 Trace、Run、Span、Event。应先检查已有模型和写入机制，再将
Tool Loop 的每一次 LLM 决策、工具发现和工具执行纳入统一 Trace。

目标是能够通过一个 `trace_id` 还原：

-   Agent 收到什么请求。
-   Planner 制定了什么计划。
-   LLM 每一步做了什么决策。
-   找到了哪些候选工具。
-   最终选择了哪个工具。
-   工具收到什么参数。
-   工具返回了什么结果。
-   哪一步失败、耗时多少。
-   Agent 最终如何结束任务。

同时要做日志脱敏、输入输出大小控制和敏感数据保护。

### 建议四：先补可靠性边界，再扩展功能数量

优先审查超时、取消、异常、最大循环次数、重复调用、结果大小和重试行为。

特别是有副作用的工具，不得在不考虑幂等性的情况下自动重试。

### 建议五：保持通用性，不写 MCP 特例

OpenCity 只是验证样例。所有能力都应基于通用 MCP 协议、Tool
Catalog、Schema、Runtime 和 Dispatcher 实现。

如果某个工具无法工作，应先判断是通用协议适配问题、Schema
映射问题、工具元数据问题还是工具自身错误，不要直接增加工具名称判断分支。

### 建议六：小步提交，每阶段可回归

推荐顺序：

1.  审查并确认现状。
2.  修复 Tool Loop 主流程集成问题。
3.  完成真实只读多工具集成测试。
4.  完善 Trace。
5.  完善工具执行可靠性。
6.  再扩展 Planner 和意图识别。
7.  最后推进 RAG 与 Tool Discovery 协同及评测中台。

每阶段独立测试、独立汇报，并提供中文 Commit
Message。是否提交和推送由用户决定。

------------------------------------------------------------------------

## 10. 最终开发目标

用户提出一个复杂的自然语言问题后：

1.  Agent 理解用户真实意图。
2.  Agent 识别需要完成的任务。
3.  Agent 判断是否需要知识检索。
4.  Agent 发现合适的工具。
5.  Agent 自动生成执行计划。
6.  Agent 执行第一个工具。
7.  Agent 理解工具返回结果。
8.  Agent 根据结果决定下一步。
9.  Agent 自动发现和调用后续工具。
10. Agent 能够处理异常、缺失参数和失败恢复。
11. Agent 能够在必要时向用户澄清。
12. Agent 最终给出可靠答案。
13. 整个执行过程可以追踪、回放和评测。

**核心方向：建设一个通用、可扩展、可观测、可评测的 Agent
执行框架，而不是一个只会调用 MCP 工具的简单聊天机器人。**

------------------------------------------------------------------------

## 11. 给 Codex 的启动指令

请先阅读本交接文档，并严格按照第 8 节执行。

第一轮只做代码审查和回归测试，不要修改代码。

请以 GitHub `main`
的当前实际代码为唯一依据，输出一份审查报告，明确区分：

-   当前代码中确实存在且已验证的功能。
-   当前代码中存在但尚未充分测试的功能。
-   只有历史开发记录、当前代码尚未确认的功能。
-   当前缺失或存在问题的功能。

审查报告完成后，提出下一阶段最小、可测试、风险可控的实施任务。等待用户确认后再开始修改。

**不要重写现有架构，不要擅自提交或推送，不要泄露任何密钥。**
