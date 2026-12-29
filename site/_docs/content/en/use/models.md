---
title: Choose a model and response speed
description: Start with medium effort for everyday work. Give the model more time for complex comparisons and keep an eye on usage.
---

Try **Medium** for meeting notes. Move toward **Faster** to sort a list of names. To find discrepancies across several spreadsheets, move toward **Smarter** to give the model more time to reason.

## Switch models in a conversation {#pick-a-model}

Click the model name below the message box. Choose a model from the list or press <kbd>1</kbd> through <kbd>9</kbd> while it’s open to select a numbered entry. After a successful switch, the next message uses the new model and keeps the conversation history.

If the conversation won’t fit in a smaller known context window, Coscribe refuses the switch and keeps the current model and history. Try `/compact` on the current model first or choose a model with a larger window.

The list shows models enabled in **Settings › Providers**. If yours is missing, see [Connect a model](../get-started/providers.md). Pick the starting model for new conversations in **Settings › General › Default model**.

## Adjust thinking time {#set-the-effort}

The control next to the model runs from **Faster** to **Smarter**. Higher effort can help with complex tasks and may take longer or cost more.

- Available levels vary by model. You may see **Low**, **Medium**, **High**, **Extra high** and **Max**.
- If Coscribe can’t tell which levels are supported, it shows the full scale and uses the closest available level. It also keeps your choice and matches the closest level when you switch models.
- A greyed-out control means this model doesn’t support the setting.

## See how much room is left {#watch-the-context}

A model can read only so much at once. This limit is called its context window. Once the conversation starts, click the ring beside the message box to see how much space messages, system instructions, tools and skills use and how much remains.

By default, at about four-fifths full, Coscribe tries to summarize earlier messages automatically. Type `/compact` to do this yourself. See [Make space in a long conversation](conversations.md#keep-a-long-conversation-going).

## Manage usage and costs {#keep-costs-down}

Providers that charge by usage generally count what the model reads and writes. A few changes can reduce usage.

- Lower effort for routine work and start a new conversation for a new job.
- Turn off **Prompt suggestions** or **Background agents** in **Settings › General** if you don’t use them. Both can add model calls.
- A [model on your PC](../get-started/providers.md#run-a-model-on-your-pc) avoids per-request charges for a hosted model. Local inference keeps model requests on your computer. Web searches, browser actions, connectors and scripts with network access can still send data to other services.
