import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it } from "vitest";
import { setLocale } from "../lib/i18n";
import { PlanTaskEditor } from "./PlanTaskEditor";

afterEach(() => setLocale("en"));

it.each([
  ["en", "Move step 2 up", "Move step 1 down"],
  ["zh-CN", "上移步骤 2", "下移步骤 1"],
] as const)("names both step reordering controls in %s", (locale, up, down) => {
  setLocale(locale);
  const html = renderToStaticMarkup(
    <PlanTaskEditor
      steps={[
        { key: "a", content: "First", included: true },
        { key: "b", content: "Second", included: true },
      ]}
      onSteps={() => {}}
    />,
  );
  expect(html).toContain(`aria-label="${up}"`);
  expect(html).toContain(`aria-label="${down}"`);
});
