// Draws Mermaid text to a PNG with headless Chrome (already installed for the browser tests). node render.mjs diagram.mmd out.png mermaid.min.js
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const { chromium } = createRequire(path.resolve(here, "../../../web/package.json"))("@playwright/test");
const [src, out, lib] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 2 });
await page.setContent('<body style="margin:0;background:#fbf8f1"><div id="d" style="display:inline-block;padding:28px"></div></body>');
await page.addScriptTag({ content: fs.readFileSync(lib, "utf8") });
await page.evaluate(async (text) => {
  window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "base", flowchart: { htmlLabels: true, wrappingWidth: 300, padding: 14, curve: "basis", nodeSpacing: 28, rankSpacing: 46 },
    themeVariables: { fontFamily: "Helvetica, Arial, sans-serif", fontSize: "17px", lineColor: "#55627a", clusterBkg: "#f4efe3", clusterBorder: "#cfc7b2" } });
  const { svg } = await window.mermaid.render("g", text);
  document.getElementById("d").innerHTML = svg;
}, fs.readFileSync(src, "utf8"));
await page.locator("#d").screenshot({ path: out });
await browser.close();
