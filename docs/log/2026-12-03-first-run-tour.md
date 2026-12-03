# A first start walks through the app instead of a card above the message box (shipped)

Why: the "Add a model to start" card above the message box read as out of place; the maintainer
asked for a guided walk through the app that ends at Settings, with the sidebar left collapsed.

## Shipped
- `onboarding/Tour.tsx`, mounted by `main.tsx`: a welcome, then nine stops that dim the window
  and point at one control each, found by their `data-tour` attribute: the sidebar toggle, the
  sidebar's Chat and Scheduled (the tour opens the sidebar for them and closes it after), the
  message box, the model picker, Settings, then inside Settings its Workspaces, Connectors and
  Providers pages. It ends on Providers with Settings open, where the first model is added;
  skipping earlier closes what it opened. Shown once, on a first start only: the server has
  said the conversation has no model, no provider is listed and the first-start folder is
  chosen. The Getting started menu has "Take the tour" to run it again.
- The card above the message box and the block on sending are gone (`useNoModelCard` became
  `useOnboarding`, the bridge between App and the onboarding feature). A message sent with no
  model still gets the server's "Add a model to start" error.

## Not verified
- The Windows desktop app, whose title bar holds the sidebar toggle and Settings; checked in
  Chromium on Linux (light, dark, a 760 px window).

## Follow-ups
- None.
