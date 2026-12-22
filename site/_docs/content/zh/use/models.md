---
title: 选择模型和回答速度
description: 日常整理可以先用中等强度。遇到复杂对账，再调整思考时间，并留意用量。
---

整理会议纪要时，可以先用 **Medium**。如果只是把名单按姓氏排序，可以往 **Faster** 调。核对几份账表、查找差异时，可以往 **Smarter** 调，让模型多花些时间分析。

## 在对话里换模型 {#pick-a-model}

点输入框下方的模型名称，从列表中选择，也可以在列表打开时按 <kbd>1</kbd> 到 <kbd>9</kbd> 选择对应编号。新模型从下一条消息起生效，之前的对话记录会保留。

列表只显示在 **Settings › Providers** 中已开启的模型。找不到想用的模型时，先[连接模型](../get-started/providers.md)。在 **Settings › General › Default model** 选择新对话默认使用的模型。

## 调整思考时间 {#set-the-effort}

模型旁边的控制条从 **Faster** 到 **Smarter**。调高思考强度可能有助于复杂任务，也可能让回答更慢、用量更高。

- 可用档位因模型而异，例如 **Low**、**Medium**、**High**、**Extra high** 和 **Max**。
- 如果 Coscribe 不知道模型支持哪些档位，会显示完整刻度，实际使用最接近的可用档位。更换模型时也会保留选择，匹配最接近的档位。
- 控制条是灰色的，表示当前模型不支持调整。

## 查看对话还能容纳多少内容 {#watch-the-context}

模型一次能读的内容有上限，称为上下文窗口。开始对话后，点输入框旁的圆环，可以看到消息、系统说明、工具和技能各用了多少空间，以及还剩多少。

用到大约五分之四时，Coscribe 会自动总结前面的内容。也可以输入 `/compact` 立即总结，详见[对话太长时](conversations.md#keep-a-long-conversation-going)。

## 控制用量和花费 {#keep-costs-down}

按用量计费的服务通常会计算模型读入和生成的内容。可以从这些地方减少用量。

- 常规工作调低思考强度，换一件事时新开对话。
- 不需要 **Prompt suggestions** 或 **Background agents** 时，可以在 **Settings › General** 关闭。两者都可能增加模型调用。
- 使用[本机模型](../get-started/providers.md#run-a-model-on-your-pc)可以省去云端模型的按次费用。模型请求在本机处理。搜索、浏览器、连接器和获准联网的脚本仍可能把数据发给其他服务。
