# FlashSlice 架构决策

## 目标

FlashSlice 面向王者荣耀游戏视频。用户上传完整回放或已有切片，用自然语言描述目标，Agent 负责选择分析工具并生成结构化剪辑计划，渲染器负责执行计划。

## 稳定边界

Agent 只依赖 FlashSlice 自己的工具名称和数据模型。后端不直接暴露 AutoClip 的 `Scene`、`Draft`、SQLite 记录或项目目录。

```text
用户需求
   ↓
Agent runtime
   ↓ FlashSlice tools
EventCandidate / EditPlan
   ↓ Renderer interface
AutoClip adapter 或 FFmpeg renderer
```

## 数据模型

- `EventCandidate` 表示游戏事件和证据
- `Segment` 表示源视频时间段
- `EditPlan` 表示完整的剪辑计划
- `RenderResult` 表示渲染产物和错误

这些模型是 FlashSlice 的契约。后端可以替换，模型名称和字段要保持向后兼容。

## 文件会话边界

每次 Agent 运行都会创建一个会话目录：

```text
work/<session_id>/frames/   中间帧
work/<session_id>/plans/    剪辑计划
work/<session_id>/logs/     日志
outputs/<session_id>/       最终视频和导出文件
```

CLI、未来的 FastAPI 和 MCP 都可以复用 `SessionContext`。Web 请求建立会话后，把同一个 `session_id` 传给 Agent 任务即可，不需要在各个工具里重新发明临时目录规则。

## AutoClip 接入规则

AutoClip 只允许通过 `backends/autoclip_backend.py` 接入。接入方式可以是 MCP、CLI 或隔离的 Python 调用。业务代码不应该直接导入 AutoClip 内部模块。

当 AutoClip 的模板或渲染能力不足时，新增 `FFmpegRenderer` 的实现。Agent 和 `EditPlan` 不需要改变。

## 当前实现范围

- FFmpeg 支持单段裁剪和多段拼接
- 媒体探测和关键帧抽取可运行
- 王者荣耀事件工具先返回带证据的 `preliminary` 音频候选
- MCP 入口已经预留

不会把音量变化冒充击杀或团战。事件检测器接入前，Agent 不应自动把候选片段当作高光。

## 后续阶段

1. 接入 ASR、OCR、音频峰值和关键帧视觉分析
2. 建立王者荣耀事件索引
3. 完善变速、冻结帧、转场、字幕和音乐字段
4. 增加模型客户端和人工确认步骤
5. 用人工标注片段做回归测试

