---
title: Check a webpage in the browser
description: Pick an amount on an order page and ask Coscribe to check it. In the desktop app, you can also take over the page.
---

To check an order, open **Browser** in the conversation toolbar. Go to the order page, select the total and click **Add to chat**. Attach your order sheet and ask, “Does this amount match the total on the sheet?”

- In the Windows desktop app, you and Coscribe can use the same browser. Ask Coscribe to open pages, fill out forms, upload or download files, save tables across multiple pages as CSV or save a page as PDF. The browser keeps sign-ins between sessions, though a site may ask you to sign in again.
- In the web app, **Browser** shows a separate page you control by hand. The computer running Coscribe needs a browser such as Chrome or Edge. This panel does not show automated actions or have the desktop controls for taking over and annotating a page.

## Allow a site in the desktop app {#allow-a-site}

When the desktop app asks to use a site, check the domain before choosing.

- **Allow for this chat** gives access for this conversation only.
- **Always allow** adds the site to the current workspace so Coscribe can use it again without asking.
- **Don't allow** declines the request.

To take back a temporary permission, go to **Settings › Browser › Allowed for this chat**. Find the site and chat, then click **Revoke**. Coscribe asks again on the next visit if the workspace requires it. Other chats keep their permissions.

In **Edit workspace › Sites**, choose **Use without asking**, **Ask each time** or **Not in the browser** for each site. The most specific entry takes priority. You can allow `example.com` and block `admin.example.com`.

If your workspace lists `mail.example.com` separately with **Ask each time**, Coscribe still asks before opening it even after you allow `example.com` for a chat. A level you choose stays until you change it, whatever you later choose for `example.com`.

These levels also apply when a page leads somewhere else: a redirect, a link Coscribe clicks, or the next action of several in one step. Coscribe asks before the new site opens, or stops there and tells you why. Signing in through another site can therefore bring up a question for that site too.

A saved task opens the sites its steps name. If a page leads to another site, the run waits for you to allow it. If the step had already submitted something, the run stops instead, so nothing is submitted twice. Allow the site for the task, then run it again.

## Sign in or take over {#take-over}

In the desktop app, click **Take over** to use the page yourself. Coscribe waits until you click **Allow AI**.

When a site requires a password, a one-time code or a CAPTCHA, Coscribe asks you to handle it. Complete the check on the site and keep passwords and codes out of the chat.

## Select an item or mark up a screenshot {#point-at-something}

If the panel is narrow, open **More page actions** (⋮) beside the address bar to find these tools.

- In the desktop or web app, click **Select element**, then click the item on the page. Check the preview and click **Add to chat**.
- On desktop, choose **Annotate** to circle part of a screenshot, then click **Add to chat**. Check for unrelated personal information before sending.
