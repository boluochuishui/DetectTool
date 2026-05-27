# 企业级文本违规检测平台设计文档

> 状态：需求整理版  
> 目标：建设一个可在 Kubernetes 上容器化部署的企业级文本违规检测平台，支持统一网关、鉴权认证、密钥管理、可配置检测策略、词库管理、Portal 管理台、审批流、同步/异步检测、熔断降级、日志审计与高可用运行。

## 1. 项目定位

本项目不是单一的文本检测接口，而是一个企业级内容安全平台。平台对内向多个业务系统提供统一文本检测能力，对外暴露标准化 API，并通过管理台完成业务接入、策略配置、词库管理、审批、人员权限、系统配置和审计追踪。

核心能力分为三层：

- 接入层：统一网关、鉴权认证、限流、负载均衡、熔断、降级、密钥校验。
- 检测层：文本预处理、语种检测、去噪、长度控制、策略编排、词库检测、同步检测、异步检测。
- 管理层：Portal 管理台、业务接入审批、策略配置、词库管理、白名单管理、人员权限、系统配置、日志审计。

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

    DetectAPI --> MQ["消息队列"]
    MQ --> Callback["异步结果回传服务"]
    Callback --> Biz

    Portal["Portal 管理台"] --> AdminAPI["管理后台 API"]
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

- Kubernetes Ingress Gateway，例如 NGINX Ingress、APISIX、Kong、Envoy Gateway。
- 服务网格可选，例如 Istio，用于更细粒度的流量治理。

关键能力：

- QPS 限流：按业务、接口、租户维度配置。
- 熔断：检测服务高错误率或高延迟时快速失败或降级。
- 负载均衡：将流量分发到多个检测服务实例。
- 灰度发布：按业务、比例、Header 或策略版本灰度。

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

- Kafka：高吞吐、日志型消息、适合大规模异步检测。
- RabbitMQ：路由灵活、确认机制清晰。
- RocketMQ：事务消息、延迟消息和企业场景支持较好。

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

- 一个词库索引或按租户/业务拆分索引。
- 使用标准字段保存原词、归一化词、类别、风险等级、版本。
- 对精确匹配、模糊匹配、分词匹配分别设计字段。
- 运行时可结合缓存降低 ES 压力。

待确认：

1. 词库检测是以精确匹配为主，还是需要分词、模糊、正则和变体识别？
2. 词库规模预计是万级、百万级还是更大？
3. 词库是否多租户隔离？

### 3.10 Portal 管理台

职责：

- 管理接入业务。
- 管理检测策略。
- 管理违规词库和白名单词库。
- 管理人员、角色、权限。
- 发起和处理审批。
- 管理系统配置项。
- 查看调用日志、检测日志、审计日志和报表。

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

Elasticsearch 建议保存词条索引和可检索日志：

- dictionary_terms：词条索引。
- detection_logs：检测日志，可选。
- operation_logs：操作日志，可选。

Redis 建议用于：

- 策略缓存。
- 词库热点缓存。
- 幂等键。
- 限流计数。
- 临时任务状态。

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

建议默认不保存原文，只保存：

- 文本哈希。
- 文本长度。
- 命中片段，可配置是否脱敏。
- 命中类别和规则。

如果业务要求保存原文，需要：

- 明确数据保留时间。
- 加密存储。
- 严格权限控制。
- 查询审计。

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
- 搭建 K8s 本地或测试环境。

### M2：检测 MVP

- 实现统一网关接入。
- 实现鉴权认证。
- 实现同步检测。
- 实现策略配置读取。
- 实现词库检测和白名单检测。
- 实现故障放通。

### M3：管理台与治理

- 实现 Portal 管理台。
- 实现业务接入管理。
- 实现词库上传。
- 实现策略配置。
- 实现人员权限。
- 实现基础审批流。

### M4：异步与高可用

- 接入消息队列。
- 实现异步检测。
- 实现结果回传。
- 增加 HPA、限流、熔断、队列削峰。
- 完善日志、指标和告警。

### M5：企业级增强

- 密钥轮换。
- 策略灰度发布。
- 词库版本回滚。
- 多租户隔离。
- 完整审计报表。
- 性能压测和容量规划。

## 11. 需要继续确认的问题

下一轮建议优先确认这些问题：

1. 网关你倾向用 APISIX、Kong、Nginx Ingress、Envoy，还是先用 Spring Cloud Gateway / FastAPI 网关起步？
2. 技术栈倾向是什么：Java/Spring Boot，Python/FastAPI，Go，还是混合？
3. 消息队列倾向 Kafka、RabbitMQ、RocketMQ，还是公司已有组件？
4. Portal 管理台是否需要完整前端，还是先做后台 API 加简单页面？
5. 词库规模预期多大：万级、百万级，还是更高？
6. 是否必须多租户隔离？
7. 是否允许保存原文？如果允许，保留多久？
8. 审批流是自研简单流程，还是要接企业已有 OA/BPM？

