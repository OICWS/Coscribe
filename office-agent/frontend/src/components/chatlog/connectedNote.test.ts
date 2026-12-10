import { describe, expect, it } from "vitest";
import { connectedTitle } from "./connectedNote";

describe("the note a conversation gets once a connector is connected", () => {
  it("names the connector it offered", () => {
    expect(connectedTitle("[Connector connected] The user connected Notion, which you offered. Its tools are available now.")).toBe("Notion");
  });

  it("names the connectors it waited for", () => {
    expect(connectedTitle("[Connector connected] GitHub and Slack finished connecting. Their tools are available now.")).toBe("GitHub and Slack");
  });

  it("falls back to a plain name for a note it can't read", () => {
    expect(connectedTitle("[Connector connected] something else")).toBe("The connector");
  });
});
