# 企业级文本违规检测平台设计文档

> 状态：需求整理版  
> 目标：建设一个可在 Kubernetes 上容器化部署的企业级文本违规检测平台，支持统一网关、鉴权认证、密钥管理、可配置检测策略、词库管理、Portal 管理台、审批流、同步/异步检测、熔断降级、日志审计与高可用运行。

## 1. 项目定位

本项目不是单一的文本检测接口，而是一个企业级内容安全平台。平台对内向多个业务系统提供统一文本检测能力，对外暴露标准化 API，并通过管理台完成业务接入、策略配置、词库管理、审批、人员权限、系统配置和审计追踪。

核心能力分为三层：

- 接入层：统一网关、鉴权认证、限流、负载均衡、熔断、降级、密钥校验。
- 检测层：文本预处理、语种检测、去噪、长度控制、策略编排、词库检测、同步检测、异步检测。
- 管理层：Portal 管理台、业务接入审批、策略配置、词库管理、白名单管理、人员权限、系统配置、日志审计。

### 1.1 已确认的关键设计决策

本轮根据项目约束确认以下方向，后续架构设计按这些前提展开：

- 网关：倾向使用 NGINX Ingress / NGINX 作为统一入口，第一阶段不引入 APISIX、Kong 等更重的 API 网关。
- 技术栈：后端服务优先采用 Python 技术栈，建议以 FastAPI 作为 API 服务框架，异步任务 Worker 可复用 Python 生态实现。
- 消息队列：异步检测与日志类事件倾向使用 Kafka。
- Portal 管理台：需要前后端分离，前端独立部署为 `portal-web`，后端提供 `admin-api`。
- 词库规模：单个词库词条上限按万级设计，同时支持创建多个词库，并通过策略组合启用。
- 多租户：Portal 管理台第一阶段不做多租户隔离，采用平台级用户、角色、权限和业务维度授权。
- 原文日志：请求原文允许通过日志记录，但需要加密、脱敏、权限控制、留存周期和查询审计；日志需要支持检索和报表。
- 审批流：审批流程采用自研实现，不对接企业 OA/BPM。

## 2. 总体架构

```mermaid
flowchart TB
    Biz["接入业务系统"] --> Gateway["统一 API 网关"]
    Gateway --> Auth["鉴权认证服务"]
    Gateway --> DetectAPI["文本检测 API 服务"]

    DetectAPI --> Policy["策略编排服务"]
    Policy --> Preprocess["文本预处理服务"]
    Policy --> Lang["语种检测"]
    Policy --> DictMatch["词库检测服务"]
    Policy --> Decision["结果决策服务"]

    DictMatch --> ES["Elasticsearch 词库索引"]
    DictMatch --> Cache["Redis 本地/分布式缓存"]

    DetectAPI --> MQ["Kafka 消息队列"]
    MQ --> Callback["异步结果回传服务"]
    Callback --> Biz

    Portal["Portal 前端 portal-web"] --> AdminAPI["管理后台 API admin-api"]
    AdminAPI --> Workflow["审批流服务"]
    AdminAPI --> Config["配置中心"]
    AdminAPI --> KeyMgmt["密钥管理系统"]
    AdminAPI --> DB["业务数据库"]
    AdminAPI --> ES

    DetectAPI --> Log["日志与审计"]
    AdminAPI --> Log
```

## 3. 模块划分

### 3.1 统一网关模块

职责：

- 作为所有调用方的统一入口。
- 支持路由转发、负载均衡、限流、熔断、超时控制。
- 统一处理鉴权、签名校验、请求大小限制、IP 白名单。
- 生成或透传 `trace_id`，贯穿检测链路。

建议组件：

- 第一阶段采用 NGINX Ingress / NGINX 作为 Kubernetes 统一入口。
- NGINX 负责域名入口、TLS 终止、路径路由、请求大小限制、基础限流、超时配置和上游负载均衡。
- APISIX、Kong、Envoy Gateway 暂不作为首选，后续只有在需要复杂插件体系、消费者治理、动态路由或更强 API 生命周期管理时再评估。
- 服务网格可选，例如 Istio，用于更细粒度的流量治理。

关键能力：

- QPS 限流：按业务、接口、租户维度配置。
- 熔断：检测服务高错误率或高延迟时快速失败或降级。
- 负载均衡：将流量分发到多个检测服务实例。
- 灰度发布：按业务、比例、Header 或策略版本灰度。

NGINX 配置建议：

- 通过 Ingress 注解或 NGINX 配置设置 `proxy_read_timeout`、`proxy_connect_timeout`、`client_max_body_size`。
- 同步检测接口设置较短超时，避免业务链路被检测服务长时间阻塞。
- 异步提交接口重点保障快速入队，响应体仅返回 `task_id` 和受理状态。
- 鉴权逻辑仍由后端 `auth-service` 或 `detection-api` 承担，NGINX 只做入口层基础防护与转发。

### 3.2 鉴权认证模块

职责：

- 验证调用方身份。
- 控制业务系统是否有权限调用检测接口。
- 支持接入业务的密钥、Token、签名、过期时间和权限范围。

建议认证方式：

- 内部系统：`app_id + app_secret + HMAC-SHA256` 签名。
- Portal 用户：OIDC/OAuth2、企业 SSO、LDAP 或本地账号。
- 服务间调用：mTLS 或服务网格身份。

调用方鉴权字段示例：

```http
X-App-Id: app_001
X-Timestamp: 1730000000
X-Nonce: random-string
X-Signature: hmac-sha256(...)
```

待确认：

1. 企业内部是否已有统一 SSO、IAM 或网关？
2. 调用方是否只在内网，还是存在外部客户接入？

### 3.3 密钥管理系统

职责：

- 管理接入业务的 `app_id`、`app_secret`、签名密钥、回调密钥。
- 支持密钥创建、启用、禁用、轮换、过期、吊销。
- 密钥只允许创建时展示一次，后续仅展示脱敏结果。
- 记录密钥操作审计日志。

安全要求：

- 密钥落库前加密。
- 密钥不进入普通业务日志。
- 支持密钥版本，便于平滑轮换。
- 支持按业务配置多个有效密钥。

可选实现：

- 第一阶段：自建密钥表 + KMS 主密钥加密。
- 企业级：对接 Vault、云厂商 KMS、Kubernetes Secrets 或 External Secrets Operator。

### 3.4 检测 API 服务

职责：

- 提供同步检测和异步检测接口。
- 完成请求参数校验、鉴权上下文解析、策略加载、检测编排和结果返回。
- 支持故障放通，即检测链路不可用时按配置返回通过。

核心接口：

- `POST /v1/text/check`：同步检测。
- `POST /v1/text/async-check`：异步检测提交。
- `GET /v1/text/tasks/{task_id}`：异步任务状态查询，可选。
- `GET /health/live`：存活检查。
- `GET /health/ready`：就绪检查。

同步检测适合发帖、评论、提交表单等低延迟链路。异步检测适合批量内容巡检、长文本、低优先级场景或调用方可以接受后置处理的业务。

技术实现建议：

- `detection-api`、`admin-api`、`auth-service`、`workflow-service` 优先采用 Python + FastAPI 实现。
- 数据校验使用 Pydantic 模型，统一定义请求、响应、策略配置和日志事件结构。
- 服务间调用优先使用 HTTP/JSON 起步，后续高性能场景可评估 gRPC。
- 长耗时检测、批量导入、报表生成和回调补偿通过 Worker 异步执行，避免阻塞 API 服务。
- Python 服务统一输出结构化 JSON 日志，便于进入日志检索和报表链路。

### 3.5 异步检测与消息队列模块

职责：

- 接收异步检测请求后快速返回 `task_id`。
- 将检测任务投递到消息队列。
- Worker 消费任务并执行检测。
- 通过消息队列或 HTTP 回调把检测结果返回给调用方。

建议消息流：

```mermaid
sequenceDiagram
    participant B as 业务系统
    participant A as 检测 API
    participant Q as 消息队列
    participant W as 检测 Worker
    participant C as 结果回传服务

    B->>A: 提交异步检测
    A->>Q: 写入检测任务
    A-->>B: 返回 task_id
    Q->>W: 消费任务
    W->>W: 执行检测
    W->>Q: 写入检测结果
    Q->>C: 消费结果
    C-->>B: 回调或投递结果
```

消息队列选型：

- Kafka：高吞吐、日志型消息、适合大规模异步检测。本项目倾向使用 Kafka 作为异步检测和日志事件的核心消息组件。
- RabbitMQ：路由灵活、确认机制清晰。
- RocketMQ：事务消息、延迟消息和企业场景支持较好。

Kafka Topic 建议：

- `detect.task.submit`：异步检测任务提交 Topic。
- `detect.task.result`：检测结果 Topic。
- `detect.callback.retry`：回调失败后的补偿重试 Topic。
- `detect.log.raw`：检测原始请求日志 Topic，按权限和合规要求控制写入。
- `detect.log.event`：检测事件日志 Topic，保存结构化摘要、命中结果、耗时、降级状态。

消费与可靠性建议：

- 按 `business_id` 或 `task_id` 作为消息 Key，保证同一业务或同一任务相关事件尽量有序。
- Worker 消费任务后先写任务状态，再执行检测，避免重复消费导致状态不可追踪。
- 结果写入与回调发送拆分，`callback-service` 独立消费结果 Topic。
- Kafka 不直接替代数据库，任务最终状态、审批单、策略版本等仍落关系型数据库。

需要设计：

- 重试次数。
- 死信队列。
- 幂等键。
- 回调签名。
- 回调失败补偿。
- 任务过期时间。

### 3.6 文本检测策略模块

职责：

- 根据业务、场景、语种、文本长度、检测类型选择检测策略。
- 支持策略可配置、可版本化、可灰度。
- 支持是否启用词库检测、启用哪些词库、是否启用白名单、是否启用语种检测、是否启用去噪。

策略配置维度：

- 接入业务：不同业务可以使用不同策略。
- 场景：评论、私信、商品标题、商品描述、AI 输出。
- 语种：中文、英文、多语种、未知语种。
- 文本长度：短文本、长文本、超长文本。
- 检测模式：同步、异步、强检测、轻检测。
- 词库组合：违规词库、白名单词库、业务专属词库。

策略示例：

```json
{
  "strategy_id": "strategy_comment_default",
  "business_id": "biz_001",
  "scene": "comment",
  "enabled": true,
  "fail_open": true,
  "max_text_length": 10000,
  "preprocess": {
    "deduplicate_spaces": true,
    "normalize_width": true,
    "remove_invisible_chars": true
  },
  "language_detection": {
    "enabled": true,
    "allowed_languages": ["zh", "en"]
  },
  "dictionary_detection": {
    "enabled": true,
    "blocked_dictionary_ids": ["dict_fraud", "dict_abuse"],
    "whitelist_dictionary_ids": ["dict_brand_whitelist"]
  },
  "decision": {
    "block_on": ["high"],
    "review_on": ["medium"]
  }
}
```

### 3.7 文本预处理与去噪模块

职责：

- 对输入文本进行规范化，提升词库匹配召回。
- 去除或归一化干扰字符。
- 输出原文位置映射，保证命中位置可追溯。

能力：

- 全角半角归一。
- 大小写归一。
- 繁简转换，可选。
- 去除零宽字符、不可见字符。
- 合并重复空白。
- 特殊符号归一。
- 拼音、谐音、拆字检测，可作为后续增强。

注意：

- 预处理不能破坏审计可追溯性。
- 返回结果需要能关联到原文位置。

### 3.8 语种检测模块

职责：

- 识别文本语言，辅助选择对应策略和词库。
- 对未知语种或混合语种给出可配置处理方式。

策略：

- 检测到不支持语种：通过、复核或拦截，由策略配置。
- 混合语种：可同时加载多个语种词库。
- 短文本：语种识别不稳定，需要低置信度处理。

### 3.9 词库管理模块

职责：

- 管理违规词库、白名单词库、业务专属词库。
- 支持上传词、批量导入、版本管理、生效审批。
- 使用 Elasticsearch 提供词库检索和匹配能力。

词库类型：

- 系统违规词库：全局生效，平台维护。
- 业务违规词库：仅某业务或场景生效。
- 白名单词库：覆盖误杀或合法业务词。
- 灰度词库：仅对部分业务或比例生效。

词条字段建议：

```json
{
  "term_id": "term_001",
  "dictionary_id": "dict_fraud",
  "term": "验证码",
  "normalized_term": "验证码",
  "language": "zh",
  "category": "fraud",
  "risk_level": "high",
  "match_type": "keyword",
  "enabled": true,
  "effective_time": "2026-01-01T00:00:00Z",
  "expire_time": null
}
```

上传能力：

- 支持 CSV、XLSX、TXT。
- 支持上传前校验。
- 支持重复词检测。
- 支持敏感变更审批。
- 支持导入结果报告。

Elasticsearch 设计方向：

- 第一阶段不按租户拆分索引，按平台统一索引 + `dictionary_id`、`business_id`、`scene` 字段过滤。
- 使用标准字段保存原词、归一化词、类别、风险等级、版本。
- 对精确匹配、模糊匹配、分词匹配分别设计字段。
- 运行时可结合缓存降低 ES 压力。

容量与组织方式：

- 单个词库词条上限按万级设计，例如 1 万到 10 万以内，避免单库过大导致导入、审批、发布和回滚成本过高。
- 支持创建多个词库，例如系统违规词库、业务违规词库、场景词库、白名单词库、临时灰度词库。
- 策略中通过词库组合启用多个词库，运行时按 `dictionary_ids` 合并查询。
- 对高频词库和白名单词库可进行缓存预热，减少同步检测链路中的 ES 查询压力。
- 词库发布采用版本化机制，新版本导入完成并审批通过后再切换生效版本，保留旧版本用于回滚。

词库边界建议：

- 系统级词库：面向全平台默认启用。
- 业务级词库：通过 `business_id` 限定使用范围，不作为租户隔离，只作为授权和策略过滤条件。
- 场景级词库：通过 `scene` 限定评论、私信、标题、描述等不同业务场景。
- 白名单词库：在决策阶段优先级高于违规词库，用于降低误杀。

待确认：

1. 词库检测是以精确匹配为主，还是需要分词、模糊、正则和变体识别？
2. 单个词库上限已按万级设计，但仍需确认首版是否要求支持 10 万级单库压测。
3. Portal 第一阶段不做多租户隔离，后续若出现外部客户或组织隔离诉求再扩展。

### 3.10 Portal 管理台

职责：

- 管理接入业务。
- 管理检测策略。
- 管理违规词库和白名单词库。
- 管理人员、角色、权限。
- 发起和处理审批。
- 管理系统配置项。
- 查看调用日志、检测日志、审计日志和报表。

形态要求：

- Portal 管理台采用前后端分离架构。
- 前端独立为 `portal-web`，负责页面路由、表单交互、表格筛选、图表展示和审批操作。
- 后端独立为 `admin-api`，负责鉴权、权限校验、业务规则、审批流、数据读写和报表查询。
- 前端不直接访问数据库、Kafka、ES 或 Redis，统一通过 `admin-api` 访问。
- 第一阶段不做多租户隔离，但需要保留业务维度权限控制，避免普通业务管理员修改其他业务的策略和词库。

主要页面：

- 首页仪表盘：调用量、拦截量、放通量、异常量、延迟、Top 违规类别。
- 业务管理：新增业务、编辑业务、业务状态、回调地址、限流配置。
- 策略管理：策略列表、策略编辑、版本发布、灰度、回滚。
- 词库管理：词库列表、词条检索、上传词、导入记录、版本管理。
- 白名单管理：白名单词、白名单业务、白名单生效范围。
- 审批中心：待我审批、我发起的、审批历史。
- 人员权限：用户、角色、权限、部门。
- 系统配置：全局开关、默认检测长度、默认故障放通、日志保留时间。
- 日志审计：调用日志、检测日志、配置变更日志、密钥操作日志。
- 报表中心：调用趋势、拦截趋势、风险类别分布、业务命中排行、词库命中排行、异常与降级统计、审批效率统计。

### 3.11 人员、角色与审批模块

职责：

- 管理平台用户、角色、权限。
- 对关键操作进行审批，防止策略和词库直接影响线上业务。

角色建议：

- 平台管理员：管理系统配置、用户、角色、全局词库。
- 安全运营：维护违规词库和策略。
- 业务管理员：申请接入业务、维护业务级策略。
- 审批人：审批业务接入、词库发布、策略发布、密钥创建。
- 只读审计员：查看日志和审计记录。

审批场景：

- 新增接入业务审批。
- 创建或启用密钥审批。
- 新增或发布检测策略审批。
- 上传或发布违规词库审批。
- 修改白名单审批。
- 修改系统级配置审批。

审批状态：

- draft：草稿。
- pending：待审批。
- approved：已通过。
- rejected：已拒绝。
- published：已发布。
- rolled_back：已回滚。

自研审批流设计：

- 审批流第一阶段自研实现，不对接 OA/BPM。
- 审批能力以“审批单 + 审批节点 + 审批记录”的通用模型实现，覆盖业务接入、密钥启用、策略发布、词库发布、白名单变更和系统配置变更。
- 审批模板支持按操作类型配置审批人角色，例如词库发布由安全运营负责人审批，业务接入由平台管理员审批。
- 审批通过后不直接修改线上配置，而是触发发布动作，生成新版本并记录发布人、发布时间和版本号。
- 审批拒绝时保留草稿和拒绝原因，发起人可修改后重新提交。
- 所有审批动作写入审计日志，支持按发起人、审批人、审批类型、业务、状态和时间范围检索。

核心表建议：

- approval_ticket：审批单主表，保存审批类型、业务 ID、对象 ID、状态、发起人、当前节点、摘要信息。
- approval_node：审批节点配置，保存节点顺序、审批角色、是否会签、是否允许跳过。
- approval_record：审批操作记录，保存审批人、动作、意见、操作时间。
- approval_snapshot：审批对象快照，保存提交审批时的策略、词库或配置内容，避免审批期间源数据被修改。

### 3.12 系统配置模块

职责：

- 管理平台级配置项。
- 支持配置版本、审批、生效时间和回滚。

配置示例：

- 默认最大文本长度。
- 默认故障放通策略。
- 默认接口超时时间。
- 默认异步任务过期时间。
- 日志保留天数。
- 是否开启详细命中日志。
- ES 查询超时时间。
- MQ 重试次数。
- 网关限流默认值。

配置层级：

- 全局配置。
- 业务配置。
- 场景配置。
- 策略配置。

优先级建议：

策略配置 > 场景配置 > 业务配置 > 全局配置。

## 4. 检测流程

### 4.1 同步检测流程

```mermaid
sequenceDiagram
    participant B as 业务系统
    participant G as API 网关
    participant A as 鉴权服务
    participant D as 检测 API
    participant P as 策略服务
    participant E as ES/缓存

    B->>G: POST /v1/text/check
    G->>A: 校验 app_id/signature
    A-->>G: 鉴权通过
    G->>D: 转发请求
    D->>P: 加载业务策略
    P->>P: 文本去噪和语种检测
    P->>E: 查询词库/白名单
    E-->>P: 返回命中结果
    P->>P: 决策合并
    P-->>D: 检测结果
    D-->>B: 返回 pass/review/block
```

故障放通：

- 如果策略配置 `fail_open = true`，当检测服务、ES、缓存或下游依赖异常时，返回 `pass`，并在响应中标记 `degraded = true`。
- 同时写入降级日志和告警指标。
- 如果特定业务不允许放通，可以配置 `fail_open = false`，异常时返回错误或 `review`。

### 4.2 异步检测流程

异步检测用于不适合同步等待的场景。提交接口返回 `task_id`，最终结果通过消息队列或回调通知调用方。

结果返回方式：

- MQ Topic：调用方消费自己的结果 Topic。
- HTTP Callback：平台向业务配置的回调地址推送结果。
- 查询接口：调用方使用 `task_id` 主动查询。

建议第一版至少支持 MQ 结果返回，HTTP Callback 可作为增强。

## 5. API 草案

### 5.1 同步检测

`POST /v1/text/check`

请求：

```json
{
  "business_id": "biz_001",
  "scene": "comment",
  "text": "请不要索要验证码",
  "trace_id": "req_001",
  "options": {
    "use_dictionary": true,
    "dictionary_ids": ["dict_fraud"],
    "detect_language": true,
    "max_text_length": 10000
  },
  "metadata": {
    "user_id": "u_123",
    "content_id": "c_456"
  }
}
```

响应：

```json
{
  "trace_id": "req_001",
  "decision": "block",
  "risk_level": "high",
  "degraded": false,
  "language": "zh",
  "strategy_version": "v2026.05.27.001",
  "categories": ["fraud"],
  "hits": [
    {
      "source": "dictionary",
      "dictionary_id": "dict_fraud",
      "term": "验证码",
      "category": "fraud",
      "risk_level": "high",
      "start": 5,
      "end": 8
    }
  ]
}
```

### 5.2 异步检测

`POST /v1/text/async-check`

响应：

```json
{
  "trace_id": "req_002",
  "task_id": "task_001",
  "accepted": true
}
```

异步结果消息：

```json
{
  "task_id": "task_001",
  "trace_id": "req_002",
  "business_id": "biz_001",
  "decision": "review",
  "risk_level": "medium",
  "degraded": false,
  "finished_at": "2026-05-27T10:00:00Z"
}
```

## 6. 存储设计初稿

关系型数据库建议保存强一致的管理数据：

- business_app：接入业务。
- app_secret：业务密钥。
- detection_strategy：检测策略。
- strategy_version：策略版本。
- dictionary：词库。
- dictionary_import_task：词库导入任务。
- approval_ticket：审批单。
- user：用户。
- role：角色。
- permission：权限。
- system_config：系统配置。
- audit_log：审计日志。
- approval_node：审批节点配置。
- approval_record：审批操作记录。
- approval_snapshot：审批对象快照。

Elasticsearch 建议保存词条索引和可检索日志：

- dictionary_terms：词条索引。
- detection_logs：检测日志，包含结构化检测摘要、命中结果、耗时、降级状态和可选原文索引字段。
- operation_logs：操作日志，包含配置、策略、词库、密钥、审批等操作记录。
- raw_request_logs：原文请求日志索引，保存加密后的请求原文、脱敏展示字段和检索字段。
- report_metrics_daily：日报表聚合索引，用于 Portal 快速查询趋势和排行。

Redis 建议用于：

- 策略缓存。
- 词库热点缓存。
- 幂等键。
- 限流计数。
- 临时任务状态。

Kafka 建议用于：

- 异步检测任务流转。
- 检测结果事件投递。
- 回调重试补偿。
- 原文日志、检测事件日志进入检索与报表链路前的削峰。

日志检索与报表链路：

```mermaid
flowchart LR
    Detect["检测 API / Worker"] --> KRaw["Kafka 原文日志 Topic"]
    Detect --> KEvent["Kafka 检测事件 Topic"]
    KRaw --> LogWorker["日志消费 Worker"]
    KEvent --> LogWorker
    LogWorker --> ESLog["Elasticsearch 日志索引"]
    ESLog --> ReportJob["报表聚合任务"]
    ReportJob --> ReportIndex["报表聚合索引"]
    Portal["Portal 报表中心"] --> AdminAPI["admin-api"]
    AdminAPI --> ESLog
    AdminAPI --> ReportIndex
```

## 7. Kubernetes 部署设计

### 7.1 服务拆分

建议容器化部署以下服务：

- gateway：统一入口，由 Ingress/APISIX/Kong 承担。
- auth-service：鉴权认证。
- detection-api：同步和异步提交 API。
- detection-worker：异步检测 Worker。
- policy-service：策略编排，可与 detection-api 合并起步。
- admin-api：Portal 后端。
- portal-web：管理台前端。
- callback-service：异步结果回传。
- workflow-service：审批流。
- key-management-service：密钥管理。

### 7.2 K8s 能力

需要配置：

- Deployment：服务实例部署。
- Service：服务发现与负载均衡。
- Ingress/Gateway：统一入口。
- HPA：基于 CPU、内存、QPS 或队列堆积自动扩缩容。
- ConfigMap：非敏感配置。
- Secret：敏感配置。
- NetworkPolicy：限制服务间访问。
- PodDisruptionBudget：保障滚动升级可用性。
- Readiness/Liveness Probe：健康检查。

### 7.3 高可用与高负载保护

能力：

- 多副本部署。
- HPA 自动扩缩容。
- 网关限流。
- 服务端超时。
- 熔断降级。
- 队列削峰。
- ES 查询超时和降级。
- 缓存预热。
- 故障放通。

## 8. 日志、审计与可观测性

### 8.1 日志类型

- 访问日志：调用方、接口、状态码、耗时、trace_id。
- 检测日志：策略版本、命中类别、词库、风险等级、是否降级。
- 审计日志：谁在什么时候修改了什么配置。
- 密钥日志：密钥创建、禁用、轮换、审批。
- 审批日志：审批流转记录。
- 系统日志：服务启动、配置加载、依赖异常。

### 8.2 原文存储策略

本项目允许通过日志记录请求原文，用于问题追溯、检索和报表分析。但原文属于敏感数据，必须按受控日志处理，不能作为普通业务日志裸写。

原文日志建议保存：

- 文本哈希。
- 文本长度。
- 加密后的请求原文。
- 脱敏后的命中片段。
- 命中类别和规则。
- 调用业务、场景、trace_id、task_id、请求时间、检测结果、风险等级。

安全要求：

- 明确数据保留时间。
- 加密存储。
- 严格权限控制。
- 查询审计。
- Portal 默认展示脱敏内容，查看完整原文需要专门权限，并记录查看审计。
- 原文日志与普通系统日志分开索引、分开权限、分开生命周期策略。
- 对外导出报表时默认不包含完整原文，只导出摘要、命中类别、风险等级和统计指标。

检索能力：

- 支持按 `trace_id`、`task_id`、业务、场景、时间范围、检测结果、风险等级、命中词库、命中类别检索。
- 对原文全文检索需要结合合规要求决定是否启用。若启用，建议只对脱敏字段或分词后的安全字段建索引。
- 支持按查询条件生成报表，包含调用量、拦截量、复核量、放通量、命中类别分布、词库命中排行和业务排行。

### 8.3 指标与告警

指标：

- QPS。
- P50/P95/P99 延迟。
- 错误率。
- 降级次数。
- 放通次数。
- 拦截率。
- 复核率。
- ES 查询耗时。
- MQ 堆积量。
- 回调失败数。

告警：

- 错误率超过阈值。
- 延迟超过阈值。
- MQ 堆积过高。
- ES 不可用。
- 降级放通比例异常。
- 词库发布失败。

## 9. 决策与降级策略

检测结果：

- pass：通过。
- review：进入复核或业务侧谨慎处理。
- block：拦截。

故障结果：

- degraded_pass：系统异常但按配置放通。
- failed：系统异常且不允许放通。

默认建议：

- 普通业务默认故障放通，避免检测系统故障拖垮主业务。
- 高风险业务可配置故障不放通或转人工复核。
- 所有故障放通必须记录日志和指标。

## 10. 研发里程碑建议

### M1：平台骨架与设计确认

- 完成企业级架构设计。
- 确认服务拆分、API、鉴权方式、词库方案。
- 确认 NGINX Ingress、Python/FastAPI、Kafka、前后端分离 Portal 的首版技术路线。
- 搭建 K8s 本地或测试环境。

### M2：检测 MVP

- 实现统一网关接入。
- 实现鉴权认证。
- 实现同步检测。
- 实现策略配置读取。
- 实现词库检测和白名单检测。
- 实现故障放通。

### M3：管理台与治理

- 实现前后端分离 Portal 管理台。
- 实现业务接入管理。
- 实现词库上传。
- 实现策略配置。
- 实现人员权限。
- 实现自研基础审批流。

### M4：异步与高可用

- 接入 Kafka 消息队列。
- 实现异步检测。
- 实现结果回传。
- 增加 HPA、限流、熔断、队列削峰。
- 完善日志、指标、告警、原文日志检索和基础报表。

### M5：企业级增强

- 密钥轮换。
- 策略灰度发布。
- 词库版本回滚。
- 完整审计报表。
- 原文日志权限治理和导出审批。
- 性能压测和容量规划。

## 11. 已确认问题与后续待细化事项

### 11.1 已确认问题

1. 网关选型：倾向使用 NGINX Ingress / NGINX。
2. 技术栈：后端服务倾向 Python，建议 API 层采用 FastAPI。
3. 消息队列：倾向使用 Kafka。
4. Portal 管理台：需要完整前端，采用前后端分离架构。
5. 词库规模：单个词库上限按万级设计，支持多个词库组合使用。
6. 多租户隔离：Portal 管理台第一阶段不需要多租户隔离。
7. 原文存储：允许通过日志记录请求原文，并支持检索和报表，但需要加密、脱敏、权限控制和查询审计。
8. 审批流：采用自研审批流程，不对接企业已有 OA/BPM。

### 11.2 后续待细化事项

1. NGINX Ingress 的限流策略：按业务、接口、IP 还是组合维度限流。
2. Python 服务运行规范：包管理、镜像基础版本、异步框架、ORM、迁移工具和统一异常模型。
3. Kafka Topic 分区数、副本数、消息保留时间和重试补偿策略。
4. Portal 前端技术栈：Vue、React 或公司已有前端框架。
5. 单词库万级规模的具体上限、导入文件大小、一次导入最大词条数和发布 SLA。
6. 原文日志留存周期、完整原文查看权限、报表导出权限和脱敏规则。
7. 自研审批流是否需要会签、或签、转交、撤回、催办和超时自动处理。
