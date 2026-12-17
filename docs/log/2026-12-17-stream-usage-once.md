# OpenCode usage in evaluations (#1516)

## Shipped

OpenCode can send cumulative usage with each token. The evaluation callback now counts
the last report per request before LangChain can add the reports together. It still
uses the completed response if there was no streamed report. Other providers are unchanged.

## Not verified

Live billing and historic scores. The regression test streams synthetic responses offline.

## Follow-ups

The app also adds streamed usage in the chat and turn recorder. Its accounting is outside
this evaluation change.
