# Microsoft's schema check

A small .NET program around the
[Open XML SDK](https://www.nuget.org/packages/DocumentFormat.OpenXml) (MIT). It names the places
where a Word, Excel or PowerPoint file breaks the file format's schema. It is a development tool:
nothing of it ships with the app. `tests/test_openxml_schema.py` runs it over what every Word,
Excel and PowerPoint tool writes. CI's Linux runs build it; elsewhere that test skips.

With the .NET 10 SDK, from `office-agent/`:

```bash
dotnet publish scripts/openxml_check -o scripts/openxml_check/out -p:RestoreLockedMode=true
export COSCRIBE_OPENXML_CHECK="$PWD/scripts/openxml_check/out/openxml_check.dll"
pytest tests/test_openxml_schema.py
```

The first run downloads the real files (about 5 MB) into `evals/runs/.fidelity-cache/`. To check
one file: `echo report.docx | dotnet "$COSCRIBE_OPENXML_CHECK"`.

When the test names a new fault, fix the tool. A fault that Office doesn't mind goes on the list in
`tests/fixtures/openxml_known_faults.json` with its reason, which raises a budget and so needs the
maintainer's label (decision 0009).
