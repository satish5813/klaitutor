// Draws a spec of timed scenes as a whiteboard-style video: headless Chrome (already installed for the browser tests) steps the board page frame by frame, ffmpeg encodes.
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const { chromium } = createRequire(path.resolve(here, "../../../web/package.json"))("@playwright/test");
const [specPath, out] = process.argv.slice(2);
const FPS = 15;
const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
await page.goto("file://" + path.join(here, "board.html"));
const total = await page.evaluate((s) => window.build(s), spec);
const ff = spawn("ffmpeg", ["-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", String(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", out], { stdio: ["pipe", "ignore", "ignore"] });
const done = new Promise((r) => ff.on("close", r));
for (let f = 0; f < Math.ceil(total * FPS); f++) {
  await page.evaluate((t) => window.frame(t), f / FPS);
  const buf = await page.screenshot({ type: "jpeg", quality: 85 });
  if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
}
ff.stdin.end();
await done;
await browser.close();
