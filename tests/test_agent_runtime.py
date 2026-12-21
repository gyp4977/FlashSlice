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
