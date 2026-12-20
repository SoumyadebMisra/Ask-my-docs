import { expect, test, type Page } from "@playwright/test";

const composer = (page: Page) => page.getByRole("combobox", { name: "Ask about your documents" });
const dialog = (page: Page) => page.getByRole("dialog", { name: "Choose query versions" });
const log = (page: Page) => page.getByRole("log", { name: "Conversation" });

async function ask(page: Page, question: string) {
  await composer(page).fill(question);
  await page.getByRole("button", { name: "Send question" }).click();
}

test("version picker, citation, AI draft and v3 save work in the browser", async ({ page }) => {
  await page.goto("/_fixture/member");
  await expect(page.getByRole("heading", { name: "Project chat" })).toBeVisible();
  await ask(page, "What is the international return policy?");
  await expect(dialog(page)).toBeVisible();
  await expect(dialog(page).getByRole("checkbox", { name: /^v2/ })).toBeChecked();
  await dialog(page).getByRole("button", { name: "Run question" }).click();
  await expect(log(page)).toContainText("45 days");
  await ask(page, "Does that apply to overseas orders?");
  await expect(log(page)).toContainText("Does that apply to overseas orders?");
  await expect(dialog(page)).not.toBeVisible();

  await composer(page).fill("@");
  await expect(page.getByRole("listbox", { name: "Available versions" })).toBeVisible();
  await composer(page).press("ArrowDown");
  await composer(page).press("Enter");
  await expect(composer(page)).toHaveValue("@v1 ");
  await ask(page, "@v1 What is the return policy?");
  await expect(log(page)).toContainText("30 days");
  await expect(page.locator(".scope")).toContainText("v2");
  await ask(page, "@v99 when are returns due?");
  await expect(dialog(page)).toContainText("@v99 when are returns due?");
  await dialog(page).getByRole("button", { name: "Run question" }).click();
  await expect(log(page)).toContainText("@v99 when are returns due?");

  await page.getByRole("combobox", { name: "Project", exact: true }).selectOption("two");
  await expect(composer(page)).toBeEnabled();
  await ask(page, "What is the policy?");
  await expect(dialog(page)).toBeVisible();
  await dialog(page).getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("combobox", { name: "Project", exact: true }).selectOption("one");
  await expect(page.locator(".scope")).toContainText("v2");

  await ask(page, "Compare version 1 and version 2");
  await expect(log(page)).toContainText("v1 → v2 · 1 changed file");
  await log(page).locator(".comparison summary").click();
  await expect(log(page).locator(".comparison")).toContainText("overseas clearance orders");
  await log(page).locator(".comparison").getByRole("button", { name: /v1 · policies\/returns.md/ }).click();
  const preview = page.getByRole("complementary", { name: "File preview" });
  await expect(preview).toContainText("30 days");
  await expect(preview.locator(".highlight").filter({ hasText: "clearance" })).toBeVisible();
  await preview.getByRole("button", { name: "Edit this file" }).click();
  const base = page.getByRole("dialog", { name: "Choose the draft base" });
  await base.getByRole("button", { name: "Edit from v1" }).click();
  await expect(page.getByText("Base v1", { exact: true })).toBeVisible();
  await expect(page.getByText(/Cited passage · v1/)).toBeVisible();
  await page.getByRole("button", { name: "Back to chat" }).click();

  await ask(page, "@v1 Edit this document to clarify the return window");
  await base.getByRole("button", { name: "Open latest file" }).click();
  await expect(page.getByText("Base v2", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Editing instruction")).toHaveValue(/clarify the return window/);
  await page.getByRole("button", { name: "Propose change" }).click();
  await page.getByRole("button", { name: "Apply proposal" }).click();
  await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
  await expect(page.getByText("Saved v2", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Review save" }).click();
  await page.getByLabel(/Version note/).fill("Clarify international returns");
  await page.getByRole("button", { name: "Save as v3" }).click();
  await expect(page.getByRole("heading", { name: "Saved v3" })).toBeVisible();
  await page.getByRole("button", { name: "Compare with base version" }).click();
  await expect(log(page)).toContainText("v2 → v3 · 1 changed file");
  await expect(page.locator(".scope")).toContainText("v2");
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Saved v3" })).toBeVisible();
  await page.getByRole("button", { name: "Query v3" }).click();
  await expect(page.locator(".scope")).toContainText("v3");
  await ask(page, "What is the current return window?");
  await expect(log(page)).toContainText("60 days");
});

test("account menu, theme control, and navigation fit a narrow viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/_fixture/member");
  await expect(page.getByRole("heading", { name: "Project chat" })).toBeVisible();
  const avatar = page.getByRole("button", { name: "Account menu" });
  await avatar.focus();
  await avatar.press("Enter");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  const avatarBox = await avatar.boundingBox();
  expect(avatarBox?.x).toBeGreaterThan(280);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Theme: system" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Theme: light" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await avatar.click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Continue as guest" })).toBeVisible();
});
