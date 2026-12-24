import { describe, expect, it } from "vitest";
import { chartSvg, parseChart } from "./docChart";

const block = (kind: string, rows = "| q | n |\n| --- | --- |\n| Q1 | 3 |\n| Q2 | 5 |") => `\`\`\`chart\n${kind}\n${rows}\n\`\`\``;

describe("parseChart", () => {
  it("reads the kind, the title, the categories and each series", () => {
    expect(parseChart(block("bar Sales", "| q | a | b |\n| --- | --- | --- |\n| Q1 | 3 | 1,000 |"))).toEqual({
      kind: "bar",
      title: "Sales",
      categories: ["Q1"],
      series: [
        { name: "a", values: [3] },
        { name: "b", values: [1000] },
      ],
    });
  });

  it("says why a block is not a chart", () => {
    expect(parseChart(block("radar"))).toMatch(/bar, line or pie/);
    expect(parseChart(block("bar", "| q | n |\n| --- | --- |"))).toMatch(/header row and a data row/);
    expect(parseChart(block("bar", "| q | n |\n| --- | --- |\n| Q1 | lots |"))).toMatch(/numbers/);
    expect(parseChart(block("pie", "| q | a | b |\n| --- | --- | --- |\n| Q1 | 1 | 2 |"))).toMatch(/one data column/);
  });
});

describe("a chart's data", () => {
  const one = (cell: string) => parseChart(block("bar", `| q | n |\n| --- | --- |\n| A | ${cell} |`));

  it.each(["12,5", "1,23,4", "1.234,56", "1,,5", ",5", "", "0x10", "1_000", "--"])("refuses %s, which is not one clear number", (cell) => {
    expect(one(cell)).toMatch(/numbers/);
  });

  it.each([["1,250", 1250], ["12,345,678.5", 12345678.5], ["-3", -3], [".5", 0.5], ["1e3", 1000]])("reads %s", (cell, value) => {
    expect(one(cell)).toMatchObject({ series: [{ values: [value] }] });
  });

  it("refuses a row with more cells than the header, and reads any line ending", () => {
    expect(parseChart(block("bar", "| q | n |\n| --- | --- |\n| A | 1 | note |"))).toMatch(/more cells/);
    expect(parseChart(block("bar").replace(/\n/g, "\r"))).toMatchObject({ categories: ["Q1", "Q2"] });
  });

  it("splits a row where a pipe is not escaped", () => {
    expect(parseChart(block("bar", "| q | n |\n| -- | -- |\n| A\\|B | 3 |"))).toMatchObject({ categories: ["A|B"] });
  });
});

describe("chartSvg", () => {
  it.each(["bar", "line", "pie"])("draws a %s chart and escapes what the text says", (kind) => {
    const chart = parseChart(block(`${kind} <b>x</b>`, "| q | n |\n| --- | --- |\n| A&B | 3 |\n| C | 5 |"));
    expect(typeof chart).toBe("object");
    const svg = chartSvg(chart as Exclude<typeof chart, string>);
    expect(svg.startsWith("<svg")).toBe(true);
    expect(svg).toContain("A&amp;B");
    expect(svg).not.toContain("<b>");
  });

  it("fits a line chart's axis to its values in round steps, and stands bars on zero", () => {
    const rows = "| w | n |\n| --- | --- |\n| W1 | 2480 |\n| W2 | 2710 |";
    const ticks = (kind: string) => [...chartSvg(parseChart(block(kind, rows)) as Exclude<ReturnType<typeof parseChart>, string>).matchAll(/font-size="11">([^<]+)</g)].map((m) => m[1]);
    expect(ticks("line")).toEqual(["2,400", "2,500", "2,600", "2,700", "2,800"]);
    expect(ticks("bar")[0]).toBe("0");
  });

  const drawn = (kind: string, rows: string) => chartSvg(parseChart(block(kind, `| q | n |\n| --- | --- |\n${rows}`)) as Exclude<ReturnType<typeof parseChart>, string>);
  const slices = (rows: string) => [...drawn("pie", rows).matchAll(/<path d="([^"]*)" fill="([^"]*)"/g)].map((m) => [m[2], m[1].includes("a100,100 0 1,0 200,0")]);

  it("draws a slice that is the whole pie as a full circle, and none for a zero", () => {
    expect(slices("| A | 120 |\n| B | 0 |")).toEqual([["#4f6ef7", true]]);
    expect(slices("| A | 0 |\n| B | 120 |")).toEqual([["#12a88a", true]]);
    expect(slices("| A | 0 |")).toEqual([]);
    expect(slices("| A | 85 |\n| B | 35 |")).toEqual([["#4f6ef7", false], ["#12a88a", false]]);
  });

  it("tells small values and ticks apart from zero", () => {
    const svg = drawn("line", "| A | 0.001 |\n| B | 0.004 |");
    expect(svg).toContain("<title>n: 0.001</title>");
    const ticks = [...svg.matchAll(/font-size="11">([^<]+)</g)].map((m) => m[1]);
    expect(new Set(ticks).size).toBe(ticks.length);
  });

  it("keeps a width for every bar", () => {
    const rows = Array.from({ length: 300 }, (_, i) => `| ${i} | 5 |`).join("\n");
    expect(drawn("bar", rows)).not.toContain('width="-');
  });
});
