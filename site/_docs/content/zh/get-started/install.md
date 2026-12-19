---
title: 下载和第一次启动
description: 下载免安装版，解压后打开，选一个工作文件夹。
---

Coscribe 是免安装的：下载一个压缩包，解压到任意位置就能用，不会改动系统设置。

## 下载 {#download}

1. 打开 GitHub 上的 [Coscribe 发布页](https://github.com/OICWS/coscribe/releases/tag/beta)。
2. 在 **Assets** 下下载 `coscribe-desktop-windows-portable.zip`。**Source code (zip)** 是源码包，里面没有可直接启动的应用。
3. 把它解压到你方便找到的地方，比如 `D:\coscribe`。

> [!NOTE]
> 现在发布的是测试版（beta）。

## 第一次打开 {#first-start}

在解压出来的文件夹里双击 `Coscribe.exe`。

测试版尚未签名。如果 Windows SmartScreen 提示“Windows 已保护你的电脑”，请先确认免安装包来自上方的官方发布页，再点 **更多信息** 和 **仍要运行**。

## 选择工作区 {#choose-a-workspace}

第一次启动时，Coscribe 会请你选一个 **工作区**：你平时放工作文件的文件夹。默认建议的是 `文档\Coscribe`，你也可以点 **Browse…** 换成别的文件夹，然后点 **Use this folder**。

工作区有两个作用：

- Coscribe 做出来的文件默认保存在这里。
- 你在对话里附上的文件，会复制一份到工作区里的 `.coscribe` 文件夹。

Coscribe 可以读写工作区里的所有文件。以后需要换工作区，或者让它也能访问别的文件夹，可以在输入框下方切换，或者到 **Settings › Workspaces** 里设置。

## 下一步 {#next-step}

如果还没配置模型，选好文件夹后，Coscribe 会打开简短的界面导览。导览最后会打开 **Settings › Providers**，你可以在那里[添加一个模型服务商](providers.md)。导览可以跳过，也可以从侧栏底部的 **Getting started › … › Take the tour** 重看。
