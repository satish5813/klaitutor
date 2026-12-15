import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, type Page, test } from "@playwright/test";

const creds = JSON.parse(readFileSync(join(__dirname, "..", "..", "api", "var", "dev-credentials.json"), "utf8")) as Record<string, string | { password: string }>;
const pw = (email: string) => { const v = creds[email]; return typeof v === "string" ? v : v.password; };

async function login(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(pw(email));
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

/** Basic accessibility and layout checks: language, a page heading, names for controls, images and links,
 *  and no sideways scrolling on small screens. */
async function a11y(page: Page) {
  await page.waitForLoadState("networkidle");
  const problems = await page.evaluate(() => {
    const out: string[] = [];
    if (!document.documentElement.lang) out.push("html has no lang");
    if (!document.querySelector("h1")) out.push("no h1");
    const named = (el: Element) => {
      const aria = el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || el.getAttribute("title");
      const id = el.getAttribute("id");
      const label = id && document.querySelector(`label[for="${CSS.escape(id)}"]`);
      return !!(aria || label || el.closest("label") || (el.textContent ?? "").trim() || (el as HTMLInputElement).type === "hidden");
    };
    document.querySelectorAll("input, select, textarea").forEach((el) => { if ((el as HTMLInputElement).type !== "hidden" && !named(el)) out.push(`unlabelled ${el.tagName.toLowerCase()} ${el.getAttribute("name") ?? ""}`); });
    document.querySelectorAll("button, a[href]").forEach((el) => { if (!named(el) && !el.querySelector("img[alt]:not([alt=''])")) out.push(`unnamed ${el.tagName.toLowerCase()} ${el.getAttribute("href") ?? ""}`); });
    document.querySelectorAll("img").forEach((el) => { if (!el.hasAttribute("alt")) out.push(`img without alt ${el.getAttribute("src")}`); });
    if (document.documentElement.scrollWidth > window.innerWidth + 1) out.push(`sideways scroll ${document.documentElement.scrollWidth}>${window.innerWidth}`);
    return out;
  });
  expect(problems, page.url()).toEqual([]);
}

test("health is reachable", async ({ request }) => {
  const r = await request.get("/api/v1/health");
  expect(r.ok()).toBeTruthy();
  expect((await r.json()).checks.database).toBe("ok");
});

test("learner: sign in, map, lesson, practice and revise", async ({ page }) => {
  await login(page, "learner2@demo.example.org");
  await a11y(page);
  await page.goto("/learn");
  await a11y(page);
  const enr = await (await page.request.get("/api/v1/me/enrollments")).json();
  const o = enr[0].offering_id ?? enr[0].offering?.id ?? enr[0].id;
  await page.goto(`/study/${o}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await a11y(page);
  await page.goto(`/study/${o}/lesson/W3.1`);
  await expect(page.getByText(/join/i).first()).toBeVisible();
  await a11y(page);
  for (const path of ["/practice", "/progress", "/revise", "/ask"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await a11y(page);
  }
});

test("staff: faculty desk, class evidence and attainment", async ({ page }) => {
  await login(page, "faculty@demo.example.org");
  await page.goto("/faculty");
  await expect(page.getByRole("heading", { name: "Your classes" })).toBeVisible();
  await a11y(page);
  await page.getByRole("link", { name: /Business Analytics Essentials/ }).first().click();
  await expect(page.getByRole("heading", { name: /Concept heatmap/ })).toBeVisible();
  await a11y(page);
  await page.goto("/reports/attainment");
  await expect(page.getByText("How this is calculated")).toBeVisible();
  await a11y(page);
});

test("admin: six-item menu, course steps and AI setup", async ({ page }) => {
  await login(page, "admin@demo.example.org");
  await page.goto("/admin");
  const nav = page.getByRole("navigation", { name: "Staff" });
  await expect(nav.getByRole("link")).toHaveText(["Home", "Courses", "People & classes", "Teaching", "Reports", "Settings"]);
  await a11y(page);
  await nav.getByRole("link", { name: "Courses" }).click();
  await page.getByRole("link", { name: /26BB1314E/ }).first().click();
  await expect(page.getByText(/of 6 steps done/)).toBeVisible();
  await a11y(page);
  await page.getByRole("link", { name: /Outcomes \(CO \/ PO, levels\)/ }).first().click();
  await expect(page.getByRole("heading", { name: "CO / PO mapping" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Course steps" }).locator("[aria-current=step]")).toContainText("Outcomes");
  await page.goto("/admin/settings");
  await expect(page.getByRole("heading", { name: "AI setup" })).toBeVisible();
  await expect(page.getByRole("radio", { name: /Off/ })).toBeVisible();
  await a11y(page);
});

test("admin: costs, management and ERP preview pages", async ({ page }) => {
  await login(page, "admin@demo.example.org");
  for (const [path, heading] of [["/admin/costs", "Costs and budgets"], ["/management", "Spending, workload and retention"], ["/integrations/erp/preview", "ERP sync preview"]]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
    await a11y(page);
  }
});

test("admin: student sheet, enrolment, temporary password, first sign-in", async ({ page, browser }) => {
  const roll = `E2E${Date.now().toString(36).toUpperCase()}`;
  const email = `${roll.toLowerCase()}@e2e.example.org`;
  await login(page, "admin@demo.example.org");
  await page.goto("/admin/directory");
  await expect(page.getByRole("heading", { name: "Students & classes" })).toBeVisible();
  await a11y(page);
  await page.getByRole("tab", { name: "4 · Students" }).click();
  await page.locator("input[type=file]").setInputFiles({ name: "students.csv", mimeType: "text/csv",
    buffer: Buffer.from(`Roll No,Name,Email ID,Branch,Year,Section\n${roll},E2E Student,${email},BBA-2026,1,A\n${roll}X,,x@e2e.example.org,BBA-2026,1,A\n`) });
  await expect(page.getByText("1 with problems")).toBeVisible();
  await page.getByRole("button", { name: "Apply 1 change" }).click();
  await expect(page.getByText("Saved: 1 created")).toBeVisible();
  await expect(page.getByRole("region", { name: "Departments and programmes" }).getByText("BBA-2026")).toBeVisible();
  const cls = page.getByRole("row").filter({ hasText: "26BB1314E" }).first();
  await cls.getByRole("button").first().click();
  await page.getByLabel("Roll numbers to enrol").fill(roll);
  await page.getByRole("button", { name: "Preview" }).click();
  await page.getByRole("button", { name: "Apply 1 change" }).click();
  await expect(page.getByText("Saved: 1 created")).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await page.getByRole("row").filter({ hasText: "26BB1314E" }).first().getByRole("button", { name: "Temporary passwords" }).click();
  await expect(page.getByText(`${roll} · E2E Student`)).toBeVisible();
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: /Download 1 as CSV/ }).click()]);
  const temp = (await import("node:fs")).readFileSync(await dl.path(), "utf8").split("\n")[1].split(",")[3].replace(/"/g, "");

  const learner = await (await browser.newContext()).newPage();
  await learner.goto("/login");
  await learner.getByLabel("Email").fill(email);
  await learner.getByLabel("Password").fill(temp);
  await learner.getByRole("button", { name: "Sign in" }).click();
  await expect(learner.getByRole("heading", { name: "Choose your password" })).toBeVisible();
  await a11y(learner);
  await learner.getByLabel("Temporary password").fill(temp);
  await learner.getByLabel("New password", { exact: true }).fill("e2e-chosen-pass-1");
  await learner.getByLabel("New password again").fill("e2e-chosen-pass-1");
  await learner.getByRole("button", { name: "Save and continue" }).click();
  await expect(learner.getByRole("heading", { name: "Choose your password" })).toBeHidden();
  expect((await learner.request.get("/api/v1/me/enrollments")).status()).toBe(200);

  // leave the dev database tidy: the e2e student is withdrawn and can no longer sign in
  const me = (await (await page.request.get(`/api/v1/admin/people?q=${roll}`)).json()) as { id: string }[];
  const csrf = (await page.context().cookies()).find((c) => c.name === "csrf")!.value;
  const off = ((await (await page.request.get("/api/v1/admin/classes")).json()) as { id: string; course_code: string }[]).find((c) => c.course_code === "26BB1314E")!;
  expect((await page.request.post("/api/v1/admin/enrollments/withdraw", { data: { user_id: me[0].id, offering_id: off.id }, headers: { "x-csrf-token": decodeURIComponent(csrf) } })).status()).toBe(200);
  expect((await page.request.put(`/api/v1/admin/people/${me[0].id}`, { data: { active: false }, headers: { "x-csrf-token": decodeURIComponent(csrf) } })).status()).toBe(200);
});

test("a learner cannot open staff pages", async ({ page }) => {
  await login(page, "learner2@demo.example.org");
  const r = await page.request.get("/api/v1/admin/costs");
  expect(r.status()).toBe(403);
});
