---
title: Summarize and reconcile data in Excel
description: Match payments to invoices, total sales by month or build an Excel budget with formulas and charts.
---

Attach the workbooks and name the sheets to compare. Say which column links the records and where you want the results.

> Match the Payments and Invoices sheets by invoice number. List missing payments and amount differences on a new sheet called Exceptions. Leave both source sheets unchanged.

## More ways to work with a spreadsheet {#what-to-ask-for}

Coscribe reads `.xlsx` files sheet by sheet. Ask for a new workbook, a new sheet or changes to the original.

- “Put orders with missing addresses on a separate sheet. Total the rest by supplier.”
- “Build a 12-month budget. Use formulas to total each department on a summary sheet.”
- “Format the sales figures as currency and add an editable Excel column chart of revenue by region.”

## Check the workbook {#preview-a-workbook}

Open the `.xlsx` in the conversation or select it in **Files**. Switch sheets with the tabs. Select a cell to see its value or formula in the formula bar. To edit the workbook yourself, choose **Open in Excel** from the file name menu.

## Keep totals up to date {#formulas-stay-formulas}

Ask for totals that refer to the source cells. When you change a number in Excel, the formula can recalculate. Coscribe also saves results for formulas it can calculate, so previews can show the values. If a formula could not be checked, recalculate it in Excel before relying on the total.

## Large or unusual jobs {#large-or-unusual-jobs}

For jobs beyond the built-in spreadsheet tools, Coscribe can write and run a Python script using libraries such as `pandas` or `openpyxl`. Your [permission mode](../use/approvals.md) determines when it asks for approval.

> [!TIP]
> Put recurring rules, such as number formats or colors for input cells, in your [instructions](../customize/instructions.md) or a [skill](../customize/skills.md).
