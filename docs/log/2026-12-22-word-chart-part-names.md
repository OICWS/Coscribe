# Add a chart when a Word document numbers its charts and workbooks differently

Word relates a chart to its embedded workbook by a relationship rather than by
matching filename numbers. Adding a chart to an existing report could reuse the
first chart's workbook name even though the new chart name was free. The save
guard correctly refused the collision; the original report was not damaged.

Choose an unused chart name and an unused workbook name independently. Checked
through `AddDocumentChart` on synthetic documents with either number ahead, and
with matching numbers. Both charts link to distinct editable workbooks with the
correct series and values. The previous chart XML, its workbook and relationship
part retain their bytes. No native Word run.
