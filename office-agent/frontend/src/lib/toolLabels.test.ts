import { describe, expect, it } from "vitest";
import { connectorToolLabel, toolLabel } from "./toolLabels";

describe("toolLabel", () => {
  it("uses a built-in tool's title", () => {
    expect(toolLabel("read_xlsx")).toBe("Read spreadsheet");
    expect(toolLabel("list_files")).toBe("Find files");
  });

  it("spells out any other id", () => {
    expect(toolLabel("edit_xlsx_cells")).toBe("Edit Excel cells");
    expect(toolLabel("toString")).toBe("ToString");
  });

  it("strips a connector's prefix", () => {
    expect(connectorToolLabel("gmail_search_messages")).toBe("Search messages");
  });
});
