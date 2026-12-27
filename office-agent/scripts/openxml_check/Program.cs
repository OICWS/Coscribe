// Runs Microsoft's Open XML SDK validator over Office files, for tests/openxml_check/.
// Reads one path per line from standard input and writes one JSON object per file:
//   {"path": …, "faults": [{"part", "id", "node", "text"}]}
// A file the SDK can't open has one fault with the id "open".
using System.Text;
using System.Text.Json;
using DocumentFormat.OpenXml;
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Validation;

Console.InputEncoding = Console.OutputEncoding = new UTF8Encoding(false);
// The SDK stops at 1,000 faults by default, which would hide the ones an edit added.
var validator = new OpenXmlValidator(FileFormatVersions.Microsoft365) { MaxNumberOfErrors = 0 };

while (Console.ReadLine() is { } path)
{
    var faults = new List<object>();
    try
    {
        using OpenXmlPackage package = Path.GetExtension(path).ToLowerInvariant() switch
        {
            ".docx" => WordprocessingDocument.Open(path, false),
            ".xlsx" => SpreadsheetDocument.Open(path, false),
            ".pptx" => PresentationDocument.Open(path, false),
            var other => throw new ArgumentException($"not an Office file: {other}"),
        };
        foreach (var error in validator.Validate(package))
        {
            faults.Add(new
            {
                part = error.Part?.Uri.ToString() ?? "",
                id = error.Id,
                node = error.Path?.XPath ?? "",
                text = error.Description,
            });
        }
    }
    catch (Exception error) when (error is not ArgumentException)
    {
        faults.Add(new { part = "", id = "open", node = "", text = error.Message });
    }
    Console.WriteLine(JsonSerializer.Serialize(new { path, faults }));
}
