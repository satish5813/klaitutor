import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { M, plain } from "./math";

describe("M", () => {
  it("typesets inline and display maths and leaves prices alone", () => {
    const html = renderToStaticMarkup(<M t={"Revenue \\(R = C \\times A\\) and \\[\\ln\\frac{R_1}{R_0}\\] costs $5 and $10 <b>x</b>"} />);
    expect(html).toContain("katex");
    expect(html).toContain("katex-display");
    expect(html).toContain("costs $5 and $10");
    expect(html).toContain("&lt;b&gt;x&lt;/b&gt;");
    expect(plain("a \\(x^2\\) b")).toBe("a x^2 b");
    expect(renderToStaticMarkup(<M t="use `return` here" />)).toContain("<code");
  });
});
