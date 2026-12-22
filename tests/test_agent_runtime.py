from flashslice.agent.runtime import ToolCallingAgent


class FakeVisionClient:
    def __init__(self):
        self.seen_images = False
        self.calls = 0

    def respond(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": "call_1",
                    "name": "inspect_frames",
                    "arguments": {"video_path": "video.mp4", "times": [1.0]},
                }],
            }
        self.seen_images = any(
            isinstance(message.get("content"), list)
            and any(item.get("type") == "image_url" for item in message["content"])
            for message in messages
        )
        return {"role": "assistant", "content": "done"}


def test_runtime_forwards_visual_tool_output(monkeypatch):
    monkeypatch.setattr(
        "flashslice.agent.runtime.call_tool",
        lambda name, arguments: {
            "ok": True,
            "frames": [{"time": 1.0}],
            "vision_images": [{"time": 1.0, "data_url": "data:image/jpeg;base64,ZmFrZQ=="}],
        },
    )
    client = FakeVisionClient()
    state = ToolCallingAgent(client, max_steps=3).run("查看画面", session_id="session_test")
    assert client.seen_images is True
    assert state.messages[-1]["content"] == "done"


class CompletionClient:
    def __init__(self):
        self.calls = 0

    def respond(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return {"role": "assistant", "content": "我先分析一下"}
        if self.calls == 2:
            return {"role": "assistant", "content": "", "tool_calls": [{
                "id": "plan_1", "name": "create_edit_plan", "arguments": {"title": "高光", "segments": []},
            }]}
        return {"role": "assistant", "content": "计划已生成"}


def test_runtime_continues_until_edit_plan(monkeypatch):
    monkeypatch.setattr("flashslice.agent.runtime.call_tool", lambda name, arguments: {"ok": True, "plan": {"title": "高光"}})
    client = CompletionClient()
    state = ToolCallingAgent(client, max_steps=4).run("找出精彩片段并生成剪辑计划", session_id="session_test")
    assert client.calls == 3
    assert any(item.get("name") == "create_edit_plan" for item in state.tool_results)
