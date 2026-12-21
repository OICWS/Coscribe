---
title: 接入 AI 服务
description: 用密钥连接在线服务，或用 Ollama、LM Studio 在自己的电脑上运行模型。
---

Coscribe 需要用 AI 模型回答你的问题。下面两种方式选一种就好。如果已经在用 Ollama 或 LM Studio，可以直接看[本机设置](#run-a-model-on-your-pc)。

## 连接在线服务 {#add-a-provider}

1. 点窗口右上角的齿轮，打开 **Settings › Providers**。
2. 选你要用的服务。如果还没有密钥，点 **Get an API key**，到服务商的网站申请。
3. 把密钥粘贴到 **API key** 一栏。Coscribe 用它连接你的账户。
4. 在 **Models** 下点 **List models**，打开至少一个模型的开关。如果列表里没有你要的模型，在 **Model ID** 输入完整的模型名称，再点 **Add**。
5. 带 **Default** 标记的是默认模型。想换一个，把鼠标移到另一个已启用的模型上，点 **Make default**。最后点 **Add provider** 保存。

> [!IMPORTANT]
> 请勿把密钥发到对话里。你在设置里填的密钥保存在自己的电脑上，通常由 Windows 凭据管理器保管。Coscribe 不会把它写进发给模型的消息或聊天记录。

现在可以[开始第一次对话](first-conversation.md)了。

## 在自己的电脑上运行模型 {#run-a-model-on-your-pc}

1. 如果用 [Ollama](https://ollama.com)，启动后运行 `ollama pull <模型名>` 下载模型，把 `<模型名>` 换成实际名称。如果用 [LM Studio](https://lmstudio.ai)，先加载模型，再启动本地服务器。
2. 打开 **Settings › Providers**，在 **On this computer** 下选择刚启动的服务。
3. **API key** 不能为空。本地服务不要求密钥时，可填 `ollama` 或 `lmstudio` 占位。已开启身份验证时，请填服务器的令牌。
4. 在 **Model ID** 输入刚下载或加载的模型的完整名称，点 **Add**。确认模型已启用并带有 **Default** 标记。需要时点 **Make default**，最后点 **Add provider** 保存。

本地模型在你的电脑上处理请求。搜索、浏览器操作、连接器和能联网的脚本仍可能[向其他服务发送数据](../help/privacy-and-safety.md#what-leaves-your-computer)。

## 更换模型 {#switch-models}

点输入框下方的模型名称，可以为当前对话换一个模型。要设置新对话使用的默认模型，打开 **Settings › General › Default model**。

## 可以用哪些服务 {#which-services-you-can-use}

| 服务类型 | 举例 |
|---|---|
| 内置支持 | Anthropic（Claude）、OpenAI（GPT）、Google Gemini |
| 其他在线服务 | DeepSeek、Kimi、GLM（智谱）、Qwen（阿里云百炼）、Doubao（火山方舟）、MiniMax、SiliconFlow（硅基流动）、OpenRouter、Mistral AI、xAI、Groq、Together AI、Fireworks AI、Cerebras |
| 在本机运行 | Ollama、LM Studio |

如果服务没列出来，但兼容 OpenAI 接口，点 **Add › Add custom provider**。填好 **Name**（名称）、**Base URL**（接口地址）和 **API key**（密钥），再选模型并保存。
