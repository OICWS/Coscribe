# A site's level holds wherever a step's page goes (shipped)

Why: a workspace's browser levels are about the sites the AI uses, so they hold for each site a step's
page goes on to, and a level the person chose stays chosen (decision 0104).

## Shipped
- In the desktop app's browser, each address a step's page goes to is checked before it is asked for:
  redirects, links, new tabs, and between the actions of one step. The panel asks, or the step stops
  with the reason, and the page stays where it was.
- A saved task that comes to a site its steps don't name waits for the person. A step that had already
  submitted something stops the run instead, so nothing is submitted twice.
- "Ask each time" is saved as chosen or shown for an added site in Edit workspace › Sites and through the browser's prompt.
- The website says what a redirect or a sign-in through another site can bring up.

## Not verified
- Windows: the packaged app. `browser-native.cjs` runs in the Windows smoke job.

## Follow-ups
- none
