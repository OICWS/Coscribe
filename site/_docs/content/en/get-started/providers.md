---
title: Connect an AI service
description: Use an online service with an API key or run a model on your PC with Ollama or LM Studio.
---

Coscribe needs an AI model to answer you. Choose one of the two options below. If you already use Ollama or LM Studio, [skip to the local setup](#run-a-model-on-your-pc).

## Connect an online service {#add-a-provider}

1. Click the gear icon at the top right and open **Settings › Providers**.
2. Choose your service. If you don’t have an API key yet, use **Get an API key** to visit the service’s website and create one.
3. Paste the key into **API key**. Coscribe uses it to connect to your account.
4. Under **Models**, click **List models** and switch on at least one model. If yours is missing, enter its exact name in **Model ID** and click **Add**.
5. Check which model is marked **Default**. To change it, hover over another enabled model and click **Make default**. Click **Add provider** to save.

> [!IMPORTANT]
> Keep the key out of chat. Coscribe stores the key you enter in settings on your PC, usually in Windows Credential Manager. It doesn’t include the key in messages to the model or in your chat history.

You’re ready to [start your first conversation](first-conversation.md).

## Run a model on your PC {#run-a-model-on-your-pc}

1. Start [Ollama](https://ollama.com) and download a model with `ollama pull <model>`, replacing `<model>` with its name. Or load a model in [LM Studio](https://lmstudio.ai) and start its local server.
2. Open **Settings › Providers**. Under **On this computer**, choose the service you started.
3. Fill in **API key**. This field can’t be empty. If the local server doesn’t require a key, type `ollama` or `lmstudio`. If you turned on authentication, enter the server’s token.
4. In **Model ID**, enter the exact name of the model you downloaded or loaded. Click **Add**. Check that the model is on and marked **Default**. Use **Make default** if needed, then click **Add provider**.

The model processes requests on your PC. Searches, browser actions, connectors and scripts with internet access can still [send data to other services](../help/privacy-and-safety.md#what-leaves-your-computer).

## Check web search charges {#paid-search}

With a direct DeepSeek or Z.AI (international) connection, searches use the account for the current chat model by default. [DeepSeek](https://api-docs.deepseek.com/guides/search.md) charges US$0.75 per 1,000 successful searches. Empty results and failures are free. [Z.AI](https://docs.z.ai/guides/overview/pricing.md) charges US$0.01 per search.

To opt out, go to **Settings › Providers › Web search** and turn off **Use paid search from my chat model provider**. Coscribe uses free engines when paid search is off, unavailable or returns no results. This controls `WebSearch` only. [Reading a page can still cost money](../help/privacy-and-safety.md#what-leaves-your-computer).

## Switch models {#switch-models}

Click the model name below the message box to change it for this conversation. To choose the model for new conversations, open **Settings › General › Default model**.

## Which services can I use? {#which-services-you-can-use}

| Service type | Examples |
|---|---|
| Built in | Anthropic (Claude), OpenAI (GPT), Google Gemini |
| Other online services | DeepSeek, Kimi, GLM (Zhipu), Qwen (Alibaba Cloud Model Studio), Doubao (Volcano Engine Ark), MiniMax, SiliconFlow, OpenRouter, Mistral AI, xAI, Groq, Together AI, Fireworks AI, Cerebras |
| On this PC | Ollama, LM Studio |

For an unlisted service with an OpenAI-compatible API, choose **Add › Add custom provider**. Enter **Name**, **Base URL** and **API key**, then choose your models and save.
