# On/off options use the shared switch; list boxes share one style (shipped)

Why: #1501 shipped a raw checkbox where Settings uses a switch, and 17 raw checkboxes looked a
different way each (#1378, "the frontend looks like one product", task 1).

## Shipped
- An option that turns one thing on or off is a `ToggleSwitch`; outside Settings it sits in a
  `ToggleRow` (`components/ToggleSwitch.tsx`), words on the left and the switch on the right.
- A box that picks items from a list is the new `Checkbox` (`components/Checkbox.tsx`), one size
  and the accent colour everywhere.
- Switched: the connector trigger's "It only reads" option, Doc and Slides "Send to Coscribe", the
  workspace's "Scripts may reach the internet too" and "Run scripts without isolation", a slide
  table's header row, "Also move the files … to the Recycle Bin" when deleting chats, the quick
  edit's lock and "May be left blank", and the "may be left blank" column of task inputs and
  pause values.
- Kept as boxes: chats picked for deleting, plan steps to do, a workspace's secrets, a checklist
  visual's items and items picked in a paused run.

## Not verified
- Screenshots and the Playwright specs: the planner runs them. `slides-panels.spec.ts` now finds
  the header row by its switch role.
- "Allow replacing this file" (`components/workflow/StepWrite.tsx`) became a switch in #1521, in a
  row of its own rather than a `ToggleRow`.
