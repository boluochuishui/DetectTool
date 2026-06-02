# API 契约

## `GET /health`

基础健康检查。

### 响应

```json
{
  "status": "ok"
}
```

## `GET /health/live`

Kubernetes 存活检查。

## `GET /health/ready`

Kubernetes 就绪检查。

## `POST /v1/text/check`

同步检测一条文本是否违规。该接口是当前主接口。

### 请求

```json
{
  "business_id": "biz_001",
  "scene": "comment",
  "text": "请不要索要验证码",
  "trace_id": "optional-request-id",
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

### 响应

```json
{
  "trace_id": "optional-request-id",
  "decision": "block",
  "risk_level": "block",
  "degraded": false,
  "language": "zh",
  "strategy_version": "v2026.06.02.001",
  "categories": ["fraud"],
  "hits": [
    {
      "source": "dictionary",
      "dictionary_id": "dict_fraud",
      "category": "fraud",
      "term": "验证码",
      "keyword": "验证码",
      "risk_level": "block",
      "start": 5,
      "end": 8
    }
  ]
}
```

## `POST /v1/moderation/check`

旧版兼容接口。后续开发以 `/v1/text/check` 为主。

### 请求

```json
{
  "text": "请不要索要验证码",
  "trace_id": "optional-request-id"
}
```

### 响应

```json
{
  "trace_id": "optional-request-id",
  "allowed": false,
  "risk_level": "block",
  "categories": ["fraud"],
  "hits": [
    {
      "source": "dictionary",
      "dictionary_id": "dict_fraud",
      "category": "fraud",
      "term": "验证码",
      "keyword": "验证码",
      "risk_level": "block",
      "start": 5,
      "end": 8
    }
  ]
}
```
