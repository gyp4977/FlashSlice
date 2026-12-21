# 模型配置

FlashSlice 使用 OpenAI 兼容的 Chat Completions 接口。GPT 和百炼可以共用同一套模型客户端，只需要修改模型、API Key 和 Base URL。

## 配置位置

项目根目录下的文件：

```text
D:\PythonProject\zhin\FlashSlice\.env
```

先复制模板：

```powershell
Copy-Item .env.example .env
```

## OpenAI GPT

```dotenv
FLASHSLICE_PROVIDER=openai
FLASHSLICE_MODEL=gpt-4o-mini
FLASHSLICE_API_KEY=你的_OpenAI_API_Key
FLASHSLICE_BASE_URL=https://api.openai.com/v1
```

## 阿里云百炼

```dotenv
FLASHSLICE_PROVIDER=bailian
FLASHSLICE_MODEL=qwen-plus
FLASHSLICE_API_KEY=你的百炼_API_Key
FLASHSLICE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
```

百炼也支持业务空间专属地址。将 `WorkspaceId` 换成你自己的工作空间 ID：

```dotenv
FLASHSLICE_BASE_URL=https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1
```

百炼的 OpenAI 兼容 Chat API 支持使用 OpenAI Python SDK，并通过 `base_url` 切换服务地址。[百炼 OpenAI 兼容 Chat 文档](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions)

## 其他平台

只要平台兼容 OpenAI Chat Completions，可以使用：

```dotenv
FLASHSLICE_PROVIDER=custom
FLASHSLICE_MODEL=模型名称
FLASHSLICE_API_KEY=API_Key
FLASHSLICE_BASE_URL=https://服务地址/v1
```

## 安装模型客户端依赖

```powershell
python -m pip install -e .[agent]
```

当前不会把 `.env` 或 API Key 写入日志、剪辑计划或 Git 提交。

