# 企业级文本违规检测平台开发任务拆分

> 状态：开发任务规划版  
> 依据：`docs/design.md`  
> 目标：将当前文本违规检测 MVP 逐步演进为企业级云服务平台。本文不提前虚构容量参数，具体 QPS、资源规格、Kafka 分区数、ES Mapping 细节、HPA 阈值等在实现、联调和压测阶段补充。

## 1. 模块边界总览

平台按“接入层、检测层、异步层、治理层、存储与可观测层”拆分。

```mermaid
flowchart TB
    subgraph Client [调用方]
        Biz["业务系统"]
        Operator["运营 / 管理员"]
    end

    subgraph Access [接入层]
        Nginx["NGINX Ingress"]
        Auth["auth-service 鉴权认证"]
    end

    subgraph Detect [检测层]
        API["detection-api 同步/异步提交"]
        Policy["policy-service 策略编排"]
        Preprocess["文本预处理"]
        Dict["词库检测"]
        Decision["决策合并"]
    end

    subgraph Async [异步层]
        Kafka["Kafka"]
        Worker["detection-worker"]
        Callback["callback-service"]
    end

    subgraph Portal [治理层]
        Web["portal-web"]
        Admin["admin-api"]
        Workflow["workflow-service"]
        KeyMgmt["key-management-service"]
    end

    subgraph Storage [存储与可观测]
        DB["关系型数据库"]
        Redis["Redis"]
        ES["Elasticsearch"]
        LogWorker["log-worker"]
        Report["report-worker"]
    end

    Biz --> Nginx
    Operator --> Web
    Web --> Admin
    Nginx --> Auth
    Nginx --> API
    API --> Policy
    Policy --> Preprocess
    Policy --> Dict
    Policy --> Decision
    Dict --> Redis
    Dict --> ES
    API --> Kafka
    Kafka --> Worker
    Worker --> Policy
    Worker --> Kafka
    Kafka --> Callback
    Callback --> Biz
    Admin --> DB
    Admin --> Workflow
    Admin --> KeyMgmt
    Admin --> ES
    API --> Kafka
    Worker --> Kafka
    Kafka --> LogWorker
    LogWorker --> ES
    ES --> Report
    Report --> ES
```

## 2. 推荐开发顺序

建议不要一开始就拆成很多微服务。当前仓库已有 FastAPI MVP，可以先做“模块化单体”，再按边界拆服务。

```mermaid
flowchart LR
    M0["M0 当前 MVP 整理"] --> M1["M1 检测核心增强"]
    M1 --> M2["M2 鉴权与业务接入"]
    M2 --> M3["M3 策略与词库管理"]
    M3 --> M4["M4 异步检测 Kafka"]
    M4 --> M5["M5 日志检索与报表"]
    M5 --> M6["M6 Portal 与审批流"]
    M6 --> M7["M7 K8s 部署与可观测"]
```

开发原则：

- 第一阶段优先保证核心链路可运行：同步检测、业务鉴权、策略加载、词库匹配。
- 管理后台、审批流、报表可以先做 API，再补 Portal 前端。
- Kafka、ES、Redis 先抽象接口，再接真实组件，方便本地开发和测试。
- 每个模块都要有最小可验收结果，避免只写结构不产出能力。

## 3. M0 当前 MVP 整理

目标：把当前单条文本检测服务整理成后续可扩展的基础。

任务：

- [ ] 梳理当前 `app/main.py`、`app/schemas.py`、`app/services/moderation.py` 的职责。
- [ ] 统一接口命名，评估是否从 `/v1/moderation/check` 迁移到设计文档中的 `/v1/text/check`。
- [ ] 保留兼容接口或明确只支持新接口。
- [ ] 将规则检测逻辑抽象为检测器接口，例如 `Detector`、`DetectionResult`。
- [ ] 将配置加载、规则匹配、结果决策拆成独立模块。
- [ ] 补齐单元测试，覆盖通过、复核、拦截、无命中、多命中场景。

验收标准：

- [ ] 本地 `pytest` 通过。
- [ ] 健康检查接口可用。
- [ ] 同步检测接口可返回稳定结构。
- [ ] 规则检测逻辑与 FastAPI 路由解耦。

## 4. M1 检测核心增强

目标：实现接近设计文档的同步检测核心链路。

交互关系：

```mermaid
sequenceDiagram
    participant B as 业务系统
    participant A as detection-api
    participant P as policy-service
    participant T as 文本预处理
    participant D as 词库检测
    participant R as 决策合并

    B->>A: POST /v1/text/check
    A->>P: 加载业务和场景策略
    P->>T: 文本归一化和位置映射
    P->>D: 根据策略执行词库检测
    D-->>P: 返回命中词条
    P->>R: 合并白名单、风险等级和动作
    R-->>A: pass / review / block
    A-->>B: 检测响应
```

任务：

- [ ] 新增请求模型：`business_id`、`scene`、`text`、`trace_id`、`options`、`metadata`。
- [ ] 新增响应模型：`decision`、`risk_level`、`degraded`、`language`、`strategy_version`、`categories`、`hits`。
- [ ] 实现文本预处理：大小写归一、全半角归一、不可见字符清理、空白归一。
- [ ] 保留原文位置映射，命中结果能定位到原文位置。
- [ ] 实现决策合并：白名单优先、最高风险优先、策略配置决定 `review` 或 `block`。
- [ ] 实现故障放通字段：当检测依赖异常时可返回 `degraded=true`。

验收标准：

- [ ] `/v1/text/check` 可完成同步检测。
- [ ] 支持至少 2 个业务、2 个场景使用不同策略。
- [ ] 命中位置返回正确。
- [ ] 单元测试覆盖预处理、命中、白名单、决策合并。

## 5. M2 鉴权与业务接入

目标：支持业务系统通过 `app_id + app_secret + HMAC-SHA256` 调用检测接口。

任务：

- [x] 设计业务接入数据模型：`business_app`、`app_secret`。当前使用本地 YAML 配置模拟。
- [x] 实现签名字段校验：`X-App-Id`、`X-Timestamp`、`X-Nonce`、`X-Signature`。
- [x] 实现时间窗口校验，避免重放请求。
- [x] 实现 nonce 幂等缓存接口，当前为内存实现，后续可接 Redis。
- [x] 实现业务状态校验：启用、禁用。
- [x] 为主检测接口 `/v1/text/check` 增加鉴权依赖。
- [ ] 记录鉴权失败日志，不记录明文密钥。
- [ ] 将业务接入和密钥从本地 YAML 迁移到数据库。

验收标准：

- [ ] 缺少签名时拒绝请求。
- [ ] 签名错误时拒绝请求。
- [ ] 时间戳过期时拒绝请求。
- [ ] 启用业务可正常调用。
- [ ] 禁用业务无法调用。

## 6. M3 策略与词库管理

目标：从静态规则配置演进为可管理、可版本化的策略和词库。

模块关系：

```mermaid
flowchart TB
    Admin["admin-api"] --> StrategyDB["策略表 / 策略版本表"]
    Admin --> DictDB["词库表 / 词条表 / 导入任务表"]
    Admin --> Approval["审批单"]
    StrategyDB --> Cache["策略缓存"]
    DictDB --> ES["词条索引"]
    Detection["detection-api"] --> Cache
    Detection --> ES
```

任务：

- [ ] 设计策略模型：`detection_strategy`、`strategy_version`。
- [ ] 设计词库模型：`dictionary`、`dictionary_term`、`dictionary_import_task`。
- [ ] 实现策略读取接口，先可基于数据库或本地 JSON/YAML。
- [ ] 实现词库导入接口，支持 CSV、TXT，XLSX 可放后续。
- [ ] 实现重复词校验和导入结果报告。
- [ ] 实现词库版本发布和回滚的基础模型。
- [ ] 实现白名单词库优先级。
- [ ] 预留 ES 词条索引接口，本地开发可先用内存索引替代。

验收标准：

- [ ] 可创建多个词库。
- [ ] 单个策略可组合多个词库。
- [ ] 词库变更不直接影响线上版本，需要发布后生效。
- [ ] 同步检测能按业务、场景加载对应策略和词库。

## 7. M4 异步检测与 Kafka

目标：实现异步提交、Worker 消费、结果回传的基础链路。

交互关系：

```mermaid
sequenceDiagram
    participant B as 业务系统
    participant A as detection-api
    participant K as Kafka
    participant W as detection-worker
    participant C as callback-service

    B->>A: POST /v1/text/async-check
    A->>K: produce detect.task.submit
    A-->>B: 返回 task_id
    K->>W: consume detect.task.submit
    W->>W: 执行检测
    W->>K: produce detect.task.result
    K->>C: consume detect.task.result
    C-->>B: HTTP Callback
```

任务：

- [ ] 新增 `/v1/text/async-check` 接口。
- [ ] 定义异步任务消息结构。
- [ ] 定义检测结果消息结构。
- [ ] 抽象消息队列接口，支持本地内存实现和 Kafka 实现。
- [ ] 实现 `detection-worker` 消费任务并复用同步检测核心逻辑。
- [ ] 实现任务状态表：已提交、处理中、成功、失败、过期。
- [ ] 实现回调服务和回调签名。
- [ ] 实现回调失败重试和补偿 Topic 的接口预留。

验收标准：

- [ ] 异步接口提交后立即返回 `task_id`。
- [ ] Worker 可消费任务并生成结果。
- [ ] 任务最终状态可查询。
- [ ] 回调失败不会导致检测结果丢失。

## 8. M5 日志检索与报表

目标：实现请求原文日志、检测事件日志、检索和基础报表。

日志链路：

```mermaid
flowchart LR
    API["detection-api"] --> K1["Kafka detect.log.raw"]
    API --> K2["Kafka detect.log.event"]
    Worker["detection-worker"] --> K1
    Worker --> K2
    K1 --> LogWorker["log-worker"]
    K2 --> LogWorker
    LogWorker --> ES["Elasticsearch 日志索引"]
    ES --> ReportWorker["report-worker"]
    ReportWorker --> ReportIndex["报表聚合索引"]
    Portal["portal-web"] --> Admin["admin-api"]
    Admin --> ES
    Admin --> ReportIndex
```

任务：

- [ ] 定义原文日志事件：加密原文、文本哈希、文本长度、业务、场景、trace_id、task_id。
- [ ] 定义检测事件：决策、风险等级、命中类别、命中词库、耗时、是否降级。
- [ ] 实现日志写入接口，先支持文件或内存，后续接 Kafka。
- [ ] 实现 `log-worker`，消费日志事件并写入 ES。
- [ ] 实现日志查询 API：按时间、业务、场景、trace_id、决策、风险等级查询。
- [ ] 实现报表聚合任务：调用趋势、拦截趋势、风险类别分布、词库命中排行。
- [ ] 实现原文查看权限控制和查看审计。

验收标准：

- [ ] 每次检测都能生成结构化日志。
- [ ] Portal 或 API 可以检索检测记录。
- [ ] 默认只展示脱敏内容。
- [ ] 报表接口可返回趋势和排行数据。

## 9. M6 Portal 与自研审批流

目标：实现前后端分离管理台和自研审批流程。

审批交互：

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> pending: 提交审批
    pending --> approved: 审批通过
    pending --> rejected: 审批拒绝
    rejected --> draft: 修改后重新提交
    approved --> published: 发布生效
    published --> rolled_back: 回滚
```

任务：

- [ ] 建立 `admin-api` 路由分组：业务管理、策略管理、词库管理、审批中心、日志报表、系统配置。
- [ ] 建立 `portal-web` 前端项目。
- [ ] 实现登录和基础 RBAC 权限。
- [ ] 实现业务接入管理页面和接口。
- [ ] 实现策略列表、编辑、发布、回滚页面和接口。
- [ ] 实现词库上传、导入记录、版本管理页面和接口。
- [ ] 实现审批单模型：`approval_ticket`、`approval_node`、`approval_record`、`approval_snapshot`。
- [ ] 实现审批中心：待我审批、我发起的、审批历史。
- [ ] 实现操作审计日志。

验收标准：

- [ ] 管理员可以创建业务、策略和词库。
- [ ] 关键变更必须走审批。
- [ ] 审批通过后才生成可发布版本。
- [ ] 审批历史和操作审计可查询。

## 10. M7 Kubernetes 部署与可观测

目标：将平台部署到 Kubernetes，并具备基础可观测和高可用能力。

部署关系：

```mermaid
flowchart TB
    Ingress["NGINX Ingress"] --> APIService["detection-api Service"]
    Ingress --> AdminService["admin-api Service"]
    Ingress --> WebService["portal-web Service"]
    APIService --> APIPods["detection-api Pods"]
    AdminService --> AdminPods["admin-api Pods"]
    WebService --> WebPods["portal-web Pods"]
    Kafka["Kafka"] --> WorkerPods["detection-worker Pods"]
    WorkerPods --> ES["Elasticsearch"]
    APIPods --> Redis["Redis"]
    APIPods --> DB["Database"]
    AdminPods --> DB
    AdminPods --> ES
```

任务：

- [ ] 编写 Dockerfile。
- [ ] 编写 Kubernetes Deployment、Service、Ingress。
- [ ] 配置 ConfigMap 和 Secret。
- [ ] 配置健康检查：`/health/live`、`/health/ready`。
- [ ] 配置基础 HPA，具体阈值在压测后确定。
- [ ] 配置 NGINX Ingress 路由、请求体大小、超时和基础限流。
- [ ] 配置结构化日志输出。
- [ ] 接入基础指标：请求量、延迟、错误率、降级次数、队列堆积、ES 查询耗时。

验收标准：

- [ ] 服务可在 K8s 环境启动。
- [ ] 滚动发布期间健康检查有效。
- [ ] 网关可转发检测接口和管理接口。
- [ ] 日志和指标可用于定位问题。

## 11. 任务依赖矩阵

| 模块 | 依赖模块 | 可并行开发 | 说明 |
| --- | --- | --- | --- |
| M0 当前 MVP 整理 | 无 | 否 | 后续模块的基础 |
| M1 检测核心增强 | M0 | 否 | 核心检测链路先稳定 |
| M2 鉴权与业务接入 | M0 | 可与 M1 部分并行 | 需要最终接入检测接口 |
| M3 策略与词库管理 | M1 | 可与 M2 后半并行 | 管理模型和检测策略要对齐 |
| M4 异步检测与 Kafka | M1、M2 | 可与 M3 部分并行 | Worker 复用同步检测核心 |
| M5 日志检索与报表 | M1、M4 | 可与 M6 部分并行 | 同步和异步都要产生日志 |
| M6 Portal 与审批流 | M2、M3 | 可与 M5 并行 | 先 API 后前端 |
| M7 Kubernetes 部署与可观测 | M1 起可逐步做 | 可持续并行 | 每完成一个服务就补部署 |

## 12. 首轮建议实现清单

如果现在开始编码，建议第一轮只做以下内容：

- [ ] 新增 `/v1/text/check`，保留旧 `/v1/moderation/check` 兼容。
- [ ] 扩展请求和响应模型，贴近设计文档。
- [ ] 抽象检测核心服务，拆出预处理、策略、词库、决策。
- [ ] 用本地配置模拟业务、策略和多词库。
- [ ] 补齐核心测试。
- [ ] 更新 README，说明新接口和开发路线。

这一轮完成后，项目就能从“简单规则微服务”升级为“企业级平台雏形”，后续再接数据库、Kafka、ES、Portal 会更顺。
