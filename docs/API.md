# FlashSlice API

FlashSlice 的第一版后端 API 使用 FastAPI，SQLite 保存会话和工具调用记录。

## 启动

```powershell
python -m pip install -e ".[web,agent]"
python -m flashslice.api
```

或者：

```powershell
flashslice-api
```

默认地址是 `http://127.0.0.1:8000`。

## 会话流程

```http
POST /api/sessions
```

返回正式 `session_id`。之后所有 Agent 任务都使用这个 ID。

```http
POST /api/sessions/{session_id}/messages
Content-Type: application/json

{"message":"分析刚上传的视频，找出一个精彩团战并输出成片"}
```

后台任务会更新 SQLite 状态。

```http
GET /api/sessions/{session_id}
GET /api/sessions/{session_id}/events
GET /api/sessions/{session_id}/artifacts
```

当前同时提供状态轮询和 SSE 事件推送。

也可以使用 SSE：

```http
GET /api/sessions/{session_id}/stream
```

事件类型包括 `tool_call`、`session` 和心跳注释。React 页面可以用浏览器原生 `EventSource` 连接。

上传视频：

```http
POST /api/sessions/{session_id}/media
Content-Type: multipart/form-data
```

上传成功后，路径会保存到会话。后续只需提交自然语言消息，后端会自动把该视频路径注入 Agent 请求。

SQLite 默认位于：

```text
data/flashslice.db
```

可通过 `FLASHSLICE_DB_PATH` 指定其他路径。

