# API 契约

## `GET /health`

健康检查。

### 响应

```json
{
  "status": "ok"
}
```

## `POST /v1/moderation/check`

检测一条文本是否违规。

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
      "category": "fraud",
      "keyword": "验证码",
      "risk_level": "block",
      "start": 5,
      "end": 8
    }
  ]
}
```

