# Text Moderation Service

一个从零开始的文本违规检测微服务。第一版采用“可配置规则引擎 + FastAPI”的实现方式，后续可以逐步接入模型审核、审计日志、批量检测和管理后台。

## 软件开发流程

1. 需求定义：见 `docs/requirements.md`。
2. API 设计：见 `docs/api.md`。
3. 服务实现：`app/main.py` 提供 HTTP API，`app/services/moderation.py` 提供检测逻辑。
4. 规则配置：`config/rules.example.yml`。
5. 测试验证：`tests/`。

## 本地运行

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn app.main:app --reload
```

服务启动后访问：

- 健康检查：http://127.0.0.1:8000/health
- 交互式文档：http://127.0.0.1:8000/docs

## 示例请求

```powershell
$payload = @{ text = "请不要索要验证码"; trace_id = "demo-1" } | ConvertTo-Json
$bytes = [System.Text.Encoding]::UTF8.GetBytes($payload)
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/v1/moderation/check `
  -ContentType "application/json; charset=utf-8" `
  -Body $bytes
```

## 测试

```powershell
pytest
```

## 后续迭代建议

- 增加批量检测接口。
- 增加规则热加载和规则版本号。
- 增加审核日志、指标和告警。
- 接入大模型或专用分类模型，规则引擎作为兜底层。
