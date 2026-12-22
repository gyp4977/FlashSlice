# FlashSlice

FlashSlice 是一个面向游戏视频的可替换剪辑 Agent。第一阶段以王者荣耀回放为目标，核心设计是让 Agent 生成自己的结构化 `EditPlan`，再由可替换的渲染后端执行。

## 当前阶段

仓库现在包含一个可运行的项目骨架。

- 独立的媒体探测和关键帧抽取工具
- 王者荣耀事件分析接口，当前先生成带证据的音频反应候选锚点
- 统一的 `EventCandidate`、`EditPlan`、`RenderResult` 数据模型
- 基于 FFmpeg 的本地基础渲染器
- 预留 AutoClip 适配器，不让业务代码依赖 AutoClip 内部类型
- Agent 工具注册表和最小工具调用循环
- 可选 MCP Server 入口
- OpenAI 和百炼的 OpenAI 兼容模型客户端
- FastAPI + SQLite 会话 API，正式 session_id 由后端创建

当前不会伪造游戏事件。`detect_wangzhe_events` 只返回 `preliminary` 音频候选，事件类型仍然是 `unknown`，必须经过 OCR、ASR 和视觉复核后才能成为游戏事件。

## 快速开始

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .

flashslice inspect data\王者荣耀视频-马克.mp4
flashslice storyboard data\王者荣耀视频-马克.mp4 --count 12
flashslice plan examples\manual_plan.json
flashslice render examples\manual_plan.json

Copy-Item .env.example .env
python -m pip install -e .[agent]
python -m flashslice agent "读取 data\\王者荣耀视频-马克.mp4，先检查视频信息"
```

也可以直接运行模块。

```powershell
python -m flashslice.cli inspect data\王者荣耀视频-马克.mp4
```

## 项目边界

Agent 只依赖 FlashSlice 自己的工具和数据模型。AutoClip、FFmpeg 或未来的其他渲染器都通过后端适配器接入。后续更换后端时，优先保证 `EditPlan` 格式不变。

FastAPI 创建正式 `session_id` 并写入 SQLite。Agent 只接收这个 ID，不再在生产路径自行生成会话 ID。中间帧放在 `work/<session_id>/frames/`，剪辑计划放在 `work/<session_id>/plans/`，最终视频放在 `outputs/<session_id>/`。项目根目录不会再保存运行产物。

## Web API

安装并启动：

```powershell
python -m pip install -e ".[web,agent]"
python -m flashslice.api
```

API 文档在 `docs/API.md`。SQLite 默认文件是 `data/flashslice.db`。API 提供会话创建、视频上传、后台 Agent 任务、工具调用记录、SSE 进度流和会话文件列表。

前端工作台位于 `web/`：

```powershell
cd web
npm install
npm run dev
```

浏览器打开 `http://localhost:3000`。前端通过 `VITE_API_URL` 连接 FastAPI，默认地址是 `http://127.0.0.1:8000`。

## 下一步

1. 为王者荣耀建立事件索引，先支持击杀、连续击杀、团战、死亡和胜利。
2. 加入本地 ASR、OCR 和关键帧视觉复核。
3. 完善 `EditPlan` 的字幕、变速、冻结帧、转场和音频字段。
4. 接入一个模型客户端，让 Agent 根据用户需求调用工具。
5. 使用同一批人工标注片段评估事件召回率、边界误差和最终成片质量。

模型配置请查看 `docs/MODEL_CONFIG.md`。API Key 放在项目根目录的 `.env`，不要提交到 Git。

