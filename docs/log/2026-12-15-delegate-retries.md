# Stop a delegate repeating the same failure

## Shipped

A Code task or ordinary sub-agent stops after three failures of the same operation on
the same target. Changing read options or checking whether the file exists does not
reset the failed read. A successful read of that target does. The parent gets the task
ID, first error, failure kind and recent progress. A denied removal and a successful
existence check stay distinct. A compound script or pipeline counts by its exact
text so writes to different files do not count as repeated reads of the same input.
Copies and moves count by both source and destination. Permission checks still decide each request.

## Not verified

Live providers and the original user's session. Scripted tools and a fake Code server
exercise the two delegate paths. Routing and foreground handoff remain under #1196.
