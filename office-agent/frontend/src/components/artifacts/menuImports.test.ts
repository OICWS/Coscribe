// @vitest-environment jsdom
import { expect, it, vi } from "vitest";

// The Slides entry also loads the presentation editor. Opening Artifacts should not need it.
vi.mock("../slides", () => {
  throw new Error("Artifacts loaded the Slides entry");
});

it("loads the artifact menus without loading the Slides feature", async () => {
  const { PanelFileMenu, ArtifactsPage } = await import("./index");
  expect(PanelFileMenu).toBeTypeOf("function");
  expect(ArtifactsPage).toBeTypeOf("function");
});
