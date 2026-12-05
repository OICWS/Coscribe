import { describe, expect, it } from "vitest";
import { connectorToolLabel, originalToolId, toolLabel } from "./toolLabels";

describe("toolLabel", () => {
  it("uses a built-in tool's title", () => {
    expect(toolLabel("read_pdf")).toBe("ReadPdf");
    expect(toolLabel("list_files")).toBe("Glob");
  });

  it("spells out any other id", () => {
    expect(toolLabel("edit_xlsx_cells")).toBe("Edit Excel cells");
    expect(toolLabel("toString")).toBe("ToString");
  });

  it("strips a connector's prefix", () => {
    expect(connectorToolLabel("gmail_search_messages")).toBe("Search messages");
  });
});

describe("originalToolId", () => {
  it("gives a renamed tool its snake_case id, and any other id itself", () => {
    expect(originalToolId("Grep")).toBe("search_files");
    expect(originalToolId("Read")).toBe("read_file");
    expect(originalToolId("ReadSpreadsheet")).toBe("read_xlsx");
    expect(originalToolId("read_pdf")).toBe("read_pdf");
    expect(originalToolId("gmail_search")).toBe("gmail_search");
  });
});
