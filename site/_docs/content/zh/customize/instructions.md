---
title: 让 Coscribe 记住你的偏好
description: 只说一次报告用什么语言、日期怎么写，或为一个项目单独保存说明。
---

如果每份报告都要用中文，把这条要求写进全局指令。如果只有销售部把“本月”算到每月 25 日，就把这个约定写进销售项目的文件夹。

## 让新对话都遵守同一条要求 {#for-every-conversation}

1. 打开 **Settings › General**，找到 **Global instructions**。
2. 写下要求，比如“报告用中文，日期写成 2026-06-30 这样的格式”。最多可写 2,000 个字符。
3. 停止输入，等右下角出现 **Saved**。从下一个新对话起，Coscribe 会先读这些说明。

只有你能修改全局指令，Coscribe 无法自行更改。

## 只对一个项目生效 {#for-one-folder}

在项目文件夹里，把用途、专用名词和约定写进 `.coscribe/memory.md`。接受[这个文件夹的设置](../workspaces/folder-settings.md)后，每次在该文件夹里开始对话，Coscribe 都会先读这份说明。

## 先了解文件夹里有什么 {#have-coscribe-describe-a-folder}

在对话里输入 `/init`。Coscribe 会浏览工作区，在顶层创建 `OVERVIEW.md`，列出文件夹的内容和结构。以后再输入一次就能更新这份概览。

## 修改首页对你的称呼 {#your-name}

在 **Settings › General** 里找到 **What should Coscribe call you?**，填入你希望出现在首页问候语里的名字。
