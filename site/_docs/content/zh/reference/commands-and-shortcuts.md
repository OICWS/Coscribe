---
title: 常用命令和快捷键
description: 查找换行、复制对话、停止回答和切换工作区的快捷操作。
---

想换行又不想发出去？按 <kbd>Shift</kbd> + <kbd>Enter</kbd>。想试另一种写法又保留原对话？输入 `/fork`，在副本里继续。

## 在输入框里找命令 {#commands}

输入 <kbd>/</kbd>，再输入几个字母缩小范围。按 <kbd>Enter</kbd> 执行选中的命令。下表中，方括号里的名字可以省略，尖括号里的内容要换成你自己的。输入时去掉括号。

| 我想做什么 | 输入 |
|---|---|
| 请求总结前面的对话，为后续消息腾出空间。见[对话长度](../use/models.md#watch-the-context)。 | `/compact` |
| 归档这个对话，在同一个工作区开一个新对话。 | `/clear` |
| 把对话复制成一个新对话并打开。见[复制一个对话](../use/conversations.md#copy-a-conversation)。 | `/fork [名字]` |
| 浏览工作区，在根目录写入或更新 `OVERVIEW.md`。 | `/init` |
| 把这个对话变成可以重复使用的技能。见[技能和插件](../customize/skills.md)。 | `/create-skill <名字>` |
| 检查本机设置。已配置默认模型时，会向它发送一次简短的测试请求。见[排查问题](../help/troubleshooting.md)。 | `/doctor` |
| 用这个技能处理你的请求。你的每个技能都以自己的名字出现在列表里。 | `/<技能>` |

以下操作也有按钮。命令列表里找不到它们时，直接输入即可。

| 我想做什么 | 输入 |
|---|---|
| 打开 **先出方案** 模式。已经打开时回到 **每次询问**。 | `/plan` |
| 打开 **自动接受编辑** 模式，或回到 **每次询问**。 | `/accept-edits` |
| 打开 **帮我判断** 模式，或回到 **每次询问**。 | `/auto` |
| 停下正在进行的回答。 | `/stop` |
| 根据对话起草一个工作流。见[工作流](../workflows/workflows.md)。 | `/saveworkflow [名字]` |

## 键盘快捷键 {#keyboard-shortcuts}

在文本框之外的任何地方按 <kbd>?</kbd>，或者点右上角的键盘图标，就能在应用里看到快捷键。

### 任何地方 {#everywhere}

| 按键 | 作用 |
|---|---|
| <kbd>?</kbd> | 显示快捷键列表。 |
| <kbd>Esc</kbd> | 关闭对话框，或取消编辑消息。 |

### 输入框里 {#in-the-message-box}

| 按键 | 作用 |
|---|---|
| <kbd>Enter</kbd> | 发送消息。 |
| <kbd>Shift</kbd> + <kbd>Enter</kbd> 或 <kbd>Ctrl</kbd> + <kbd>Enter</kbd> | 换行。 |
| <kbd>/</kbd> | 打开命令列表。 |

### 模型选择器里 {#in-the-model-picker}

| 按键 | 作用 |
|---|---|
| <kbd>1</kbd> 到 <kbd>9</kbd> | 切换到对应编号的模型。 |

### 桌面应用里 {#in-the-desktop-app}

| 按键 | 作用 |
|---|---|
| <kbd>Ctrl</kbd> + <kbd>N</kbd> | 新对话。 |
| Ctrl + 滚轮或 Ctrl + 加号、减号 | 缩放桌面端界面。按 Ctrl + 0 恢复默认大小。 |
| <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>O</kbd> | 选择工作区。 |
| <kbd>Ctrl</kbd> + <kbd>,</kbd> | 打开设置。 |
| <kbd>Ctrl</kbd> + <kbd>W</kbd> | 离开这个对话，开一个新对话。 |
| <kbd>Ctrl</kbd> + <kbd>F</kbd> | 在页面中查找。对话只加载了一部分时，仅搜索已加载的消息。向上滚动可加载更多。<kbd>F3</kbd> 和 <kbd>Shift</kbd> + <kbd>F3</kbd> 跳到下一个和上一个结果。 |
| <kbd>Alt</kbd> + <kbd>←</kbd> / <kbd>Alt</kbd> + <kbd>→</kbd> | 回到上一页，或再前进。 |
| <kbd>Ctrl</kbd> + <kbd>/</kbd> | 显示快捷键列表。 |
