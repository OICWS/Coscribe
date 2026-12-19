---
title: Add a model provider
description: Connect a hosted service with an API key or use Ollama or LM Studio on your PC.
---

Coscribe needs a model provider. For a hosted service, follow the steps below. For Ollama or LM Studio, [set up a local model](#run-a-model-on-your-pc).

## Add a provider

1. Click the gear icon at the top right of the window to open **Settings**, then go to **Providers**.
2. Find the service you want in the list and click it to open its page. If it isn't listed, choose **Custom provider**.
3. Paste your key into **API key**. No key yet? **Get an API key** opens the service's page for creating one.
4. Once the models are listed, turn on the ones you want (at least one), then choose a **Default model**.
5. Click **Add provider** to save.

> [!IMPORTANT]
> Your API key is kept only on your own PC (normally in Windows Credential Manager). The model can't see it, and it never appears in a conversation.

## Which services you can use

| Kind | Services |
|---|---|
| Built in | Anthropic (Claude), OpenAI (GPT), Google Gemini |
| China | DeepSeek, Kimi, GLM (Zhipu), Qwen (Alibaba Cloud Model Studio), Doubao (Volcano Engine Ark), MiniMax, SiliconFlow |
| Elsewhere | OpenRouter, Mistral AI, xAI, Groq, Together AI, Fireworks AI, Cerebras |
| On your PC | Ollama, LM Studio |

Any other service with an OpenAI-compatible API can be added as a **Custom provider**: enter a name, the service's **Base URL** and your API key.

## Run a model on your PC

1. Start [Ollama](https://ollama.com) and pull a local model with `ollama pull <model>`, or load a model in [LM Studio](https://lmstudio.ai) and start its local server.
2. In **Settings › Providers**, find **On this computer** and choose the service you started.
3. **API key** cannot be blank. If the local server requires no authentication, enter a placeholder such as `ollama` or `lmstudio`. If you enabled authentication, use the server's token.
4. Enter the exact name of the model you pulled or loaded, enable it, choose it as the **Default model** and click **Add provider**.

With a local model, inference runs on your PC. Searches, browser actions, connectors and scripts with network access can still [send data to other services](../help/privacy-and-safety.md#what-leaves-your-computer).

## Switch models

Each conversation can use its own model: click the model name below the message box and pick one. The model a new conversation starts with is the **Default model** under **Settings › General**.
