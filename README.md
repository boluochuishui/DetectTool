# Text Moderation Service

一个从零开始演进的文本违规检测云服务项目。当前版本采用“FastAPI + 本地策略配置 + 多词库规则检测”的实现方式，已经预留业务、场景、策略、词库、白名单和企业级响应结构，后续可以逐步接入鉴权、Kafka、Elasticsearch、审计日志、报表和 Portal 管理后台。

## 软件开发流程

1. 需求定义：见 `docs/requirements.md`。
2. API 设计：见 `docs/api.md`。
3. 架构设计：见 `docs/design.md`。
4. 开发任务拆分：见 `docs/development-tasks.md`。
5. 服务实现：`app/main.py` 提供 HTTP API，`app/services/` 提供预处理、策略、词库和决策逻辑。
6. 规则配置：`config/rules.example.yml`。
7. 测试验证：`tests/`。

## 本地运行

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8010
```

如果 PowerShell 禁止执行激活脚本，可以不激活虚拟环境，直接使用虚拟环境里的 Python：

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8010
```

服务启动后访问：

- 健康检查：http://127.0.0.1:8010/health
- 存活检查：http://127.0.0.1:8010/health/live
- 就绪检查：http://127.0.0.1:8010/health/ready
- 交互式文档：http://127.0.0.1:8010/docs

如果启动时报 `[WinError 10013]`，通常是端口被占用或被 Windows 保留。可以换一个端口，例如 `--port 8020`。

## 示例请求

```powershell
$payload = @{
  business_id = "biz_001"
  scene = "comment"
  text = "请不要索要验证码"
  trace_id = "demo-1"
} | ConvertTo-Json
$bytes = [System.Text.Encoding]::UTF8.GetBytes($payload)
$timestamp = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds().ToString()
$nonce = [Guid]::NewGuid().ToString("N")
$sha256 = [System.Security.Cryptography.SHA256]::Create()
$bodyHashBytes = $sha256.ComputeHash($bytes)
$bodyHash = ([BitConverter]::ToString($bodyHashBytes) -replace "-", "").ToLower()
$signingString = "POST`n/v1/text/check`n$timestamp`n$nonce`n$bodyHash"
$secretBytes = [System.Text.Encoding]::UTF8.GetBytes("demo-secret")
$signingBytes = [System.Text.Encoding]::UTF8.GetBytes($signingString)
$hmac = New-Object System.Security.Cryptography.HMACSHA256
$hmac.Key = $secretBytes
$signatureBytes = $hmac.ComputeHash($signingBytes)
$signature = ([BitConverter]::ToString($signatureBytes) -replace "-", "").ToLower()

Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8010/v1/text/check `
  -ContentType "application/json; charset=utf-8" `
  -Headers @{
    "X-App-Id" = "app_001"
    "X-Timestamp" = $timestamp
    "X-Nonce" = $nonce
    "X-Signature" = $signature
  } `
  -Body $bytes
```

旧接口 `/v1/moderation/check` 暂时保留兼容，后续主接口以 `/v1/text/check` 为准。

## 测试

```powershell
python -m pytest
```

未激活虚拟环境时：

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## 当前能力

- 支持企业级检测请求结构：`business_id`、`scene`、`text`、`trace_id`、`options`、`metadata`。
- 支持多业务、多场景策略选择。
- 支持 `app_id + app_secret + HMAC-SHA256` 接口签名鉴权。
- 支持多个词库组合检测。
- 支持白名单词库优先放通。
- 支持文本预处理：大小写归一、全半角归一、不可见字符清理、重复空白合并。
- 支持 `pass`、`review`、`block` 三类决策。
- 保留旧版 `/v1/moderation/check` 兼容接口。

## 后续迭代建议

- 将本地策略和词库配置迁移到数据库。
- 接入 Kafka 异步检测链路。
- 接入 Elasticsearch 支持词库检索、日志检索和报表。
- 增加 Portal 管理台和自研审批流。
