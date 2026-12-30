---
title: 接入 AI 服务
description: 用密钥连接在线服务，或用 Ollama、LM Studio 在自己的电脑上运行模型。
---

Coscribe 需要用 AI 模型回答你的问题。下面两种方式选一种就好。如果已经在用 Ollama 或 LM Studio，可以直接看[本机设置](#run-a-model-on-your-pc)。

## 连接在线服务 {#add-a-provider}

1. 点窗口右上角的齿轮，打开 **设置 › AI 服务商**。
2. 选你要用的服务。如果还没有密钥，点 **获取密钥**，到服务商的网站申请。
3. 把密钥粘贴到 **密钥** 一栏。Coscribe 用它连接你的账户。
4. 在 **模型** 下点 **获取模型列表**，打开至少一个模型的开关。如果列表里没有你要的模型，在 **模型 ID** 输入完整的模型名称，再点 **添加**。
5. 带 **默认** 标记的是默认模型。想换一个，把鼠标移到另一个已启用的模型上，点 **设为默认**。最后点 **添加服务商** 保存。

> [!IMPORTANT]
> 请勿把密钥发到对话里。你在设置里填的密钥保存在自己的电脑上，通常由 Windows 凭据管理器保管。Coscribe 不会把它写进发给模型的消息或聊天记录。

现在可以[开始第一次对话](first-conversation.md)了。

## 在自己的电脑上运行模型 {#run-a-model-on-your-pc}

1. 如果用 [Ollama](https://ollama.com)，启动后运行 `ollama pull <模型名>` 下载模型，把 `<模型名>` 换成实际名称。如果用 [LM Studio](https://lmstudio.ai)，先加载模型，再启动本地服务器。
2. 打开 **设置 › AI 服务商**，在 **在这台电脑上** 下选择刚启动的服务。
3. **密钥** 不能为空。本地服务不要求密钥时，可填 `ollama` 或 `lmstudio` 占位。已开启身份验证时，请填服务器的令牌。
4. 在 **模型 ID** 输入刚下载或加载的模型的完整名称，点 **添加**。确认模型已启用并带有 **默认** 标记。需要时点 **设为默认**，最后点 **添加服务商** 保存。

本地模型在你的电脑上处理请求。搜索、浏览器操作、连接器和能联网的脚本仍可能[向其他服务发送数据](../help/privacy-and-safety.md#what-leaves-your-computer)。

## 查看网页搜索费用 {#paid-search}

直连 DeepSeek 或 Z.AI（国际站）时，默认用当前对话所选模型的账号付费搜索。[DeepSeek](https://api-docs.deepseek.com/guides/search.md) 每 1,000 次成功搜索收费 0.75 美元，搜索失败或没有结果时不收费。[Z.AI](https://docs.z.ai/guides/overview/pricing.md) 每次搜索收费 0.01 美元。

要停用付费搜索，在 **设置 › AI 服务商 › 网页搜索** 中关闭 **使用当前对话模型提供商的付费搜索**。关闭后，或者付费搜索不可用、没有结果时，Coscribe 会改用免费搜索引擎。这个开关只控制 `WebSearch`，[读取网页仍可能收费](../help/privacy-and-safety.md#what-leaves-your-computer)。

## 更换模型 {#switch-models}

点输入框下方的模型名称，可以为当前对话换一个模型。要设置新对话使用的默认模型，打开 **设置 › 常规 › 默认模型**。

## 可以用哪些服务 {#which-services-you-can-use}

| 服务类型 | 举例 |
|---|---|
| 内置支持 | Anthropic（Claude）、OpenAI（GPT）、Google Gemini |
| 其他在线服务 | DeepSeek、Kimi、GLM（智谱）、Qwen（阿里云百炼）、Doubao（火山方舟）、MiniMax、SiliconFlow（硅基流动）、OpenRouter、Mistral AI、xAI、Groq、Together AI、Fireworks AI、Cerebras |
| 在本机运行 | Ollama、LM Studio |

如果服务没列出来，但兼容 OpenAI 接口，点 **添加 › 添加自定义服务商**。填好 **名称**、**服务地址**和 **密钥**，再选模型并保存。
