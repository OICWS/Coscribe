---
title: 添加模型服务商
description: 用 API Key 接入在线服务，或使用电脑上的 Ollama 或 LM Studio。
---

Coscribe 需要接入模型服务。使用在线服务请按下面的步骤操作。使用 Ollama 或 LM Studio 请看[在本机运行模型](#run-a-model-on-your-pc)。

## 添加一个服务商 {#add-a-provider}

1. 点窗口右上角的齿轮图标打开 **Settings**，进入 **Providers**。
2. 在列表里找到你要用的服务，点它打开设置页。没有现成的，就选 **Custom provider**。
3. 在 **API key** 里粘贴你的 Key。还没有 Key 的话，点 **Get an API key** 会打开那家服务的申请页面。
4. 列出可用的模型后，打开你想用的模型（至少要打开一个），再选一个 **Default model**（默认模型）。
5. 点 **Add provider** 保存。

> [!IMPORTANT]
> API Key 只保存在你自己的电脑上（通常存放在 Windows 凭据管理器里），模型看不到它，聊天记录里也不会出现。

## 可以用哪些服务 {#which-services-you-can-use}

| 类型 | 服务 |
|---|---|
| 内置支持 | Anthropic（Claude）、OpenAI（GPT）、Google Gemini |
| 国内服务 | DeepSeek、Kimi、GLM（智谱）、Qwen（阿里云百炼）、Doubao（火山方舟）、MiniMax、SiliconFlow（硅基流动） |
| 国外服务 | OpenRouter、Mistral AI、xAI、Groq、Together AI、Fireworks AI、Cerebras |
| 在本机运行 | Ollama、LM Studio |

列表里没有的服务，只要兼容 OpenAI 的接口，都可以用 **Custom provider** 添加：填一个名字、服务的 **Base URL**（接口地址）和 API Key 即可。

## 在本机运行模型 {#run-a-model-on-your-pc}

1. 启动 [Ollama](https://ollama.com)，用 `ollama pull <模型名>` 下载本地模型。使用 [LM Studio](https://lmstudio.ai) 时，先加载模型，再启动本地服务器。
2. 打开 **Settings › Providers**，在 **On this computer** 下选择刚启动的服务。
3. **API key** 不能为空。本地服务无需认证时，可填 `ollama` 或 `lmstudio` 作为占位符。已开启认证时，请填写服务器的令牌。
4. 输入已下载或加载的模型的准确名称，启用它并选为 **Default model**，然后点 **Add provider**。

本地模型在你的电脑上推理。搜索、浏览器操作、连接器和能联网的脚本仍可能[向其他服务发送数据](../help/privacy-and-safety.md#what-leaves-your-computer)。

## 换一个模型 {#switch-models}

每个对话都可以单独换模型：点输入框下方的模型名称，从列表里选。新对话默认用哪个模型，在 **Settings › General** 的 **Default model** 里设置。
