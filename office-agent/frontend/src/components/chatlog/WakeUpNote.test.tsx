import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { WakeUpNote } from "./WakeUpNote";

const wakeUp = "[Scheduled wake-up reached (timer) -- write the print area of transactions.xlsx again]";

describe("a wake-up in the conversation", () => {
  it("reads as one line saying why it carried on, not as something the user wrote", () => {
    const html = renderToStaticMarkup(<WakeUpNote text={wakeUp} />);

    expect(html).toContain("Resumed at the time you set: write the print area of transactions.xlsx again");
    expect(html).not.toContain("[Scheduled wake-up reached");
    expect(html).toContain("truncate");
  });
});
