import { expect, test, type Page } from "@playwright/test";

const composer = (page: Page) => page.getByRole("combobox", { name: "Ask about your documents" });
const dialog = (page: Page) => page.getByRole("dialog", { name: "Choose query versions" });
const log = (page: Page) => page.getByRole("log", { name: "Conversation" });

async function ask(page: Page, question: string) {
  await composer(page).fill(question);
  await page.getByRole("button", { name: "Send question" }).click();
}

test("version picker, citation, and versioned file changes work in the browser", async ({ page }) => {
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
  await expect(preview.getByRole("button", { name: "Replace file" })).toHaveCount(0);
  const returns = page.getByRole("button", { name: "returns.md", exact: true });
  const replaceShortcut = page.getByRole("button", { name: "Replace policies/returns.md", exact: true });
  await expect(replaceShortcut.locator("..")).toHaveCSS("opacity", "0");
  await returns.hover();
  await expect(replaceShortcut.locator("..")).toHaveCSS("opacity", "1");
  await log(page).hover();
  await returns.focus();
  await expect(replaceShortcut.locator("..")).toHaveCSS("opacity", "1");
  await returns.press("Tab");
  await expect(replaceShortcut).toBeFocused();
  await replaceShortcut.press("Enter");
  const replace = page.getByRole("dialog", { name: "Replace file" });
  await expect(replace.getByLabel("Version note")).toHaveCount(0);
  await replace.getByLabel("Replacement file").setInputFiles({
    name: "revised.md", mimeType: "text/markdown",
    buffer: Buffer.from("# Returns\nInternational orders can be returned within 60 days.\n"),
  });
  await replace.getByRole("button", { name: "Save as v3" }).click();
  await expect(page.getByRole("heading", { name: "Saved v3" })).toBeVisible();
  await page.getByRole("button", { name: "Compare with base version" }).click();
  await expect(log(page)).toContainText("v2 → v3 · 1 changed file");
  await expect(page.locator(".scope")).toContainText("v2");
  await page.getByRole("button", { name: "Query v3" }).click();
  await expect(page.locator(".scope")).toContainText("v3");
  await ask(page, "What is the current return window?");
  await expect(log(page)).toContainText("60 days");

  await page.getByRole("button", { name: "Add file to policies" }).click();
  const add = page.getByRole("dialog", { name: "Add file" });
  await add.getByLabel("File to add").setInputFiles({
    name: "exceptions.txt", mimeType: "text/plain", buffer: Buffer.from("No exceptions."),
  });
  await add.getByRole("button", { name: "Save as v4" }).click();
  await expect(page.getByRole("heading", { name: "Saved v4" })).toBeVisible();
  const exceptions = page.getByRole("button", { name: "exceptions.txt", exact: true });
  await exceptions.click();
  await expect(preview).toContainText("No exceptions.");
  const removeShortcut = page.getByRole("button", { name: "Remove policies/exceptions.txt", exact: true });
  await exceptions.hover();
  await removeShortcut.click();
  const remove = page.getByRole("dialog", { name: "Remove file" });
  await remove.getByRole("button", { name: "Cancel" }).click();
  await expect(exceptions).toBeVisible();
  await preview.getByRole("button", { name: "Remove file" }).click();
  await remove.getByRole("button", { name: "Save as v5" }).click();
  await expect(page.getByRole("heading", { name: "Saved v5" })).toBeVisible();
  await expect(exceptions).toHaveCount(0);
  await page.getByRole("button", { name: /^v4 / }).click();
  await exceptions.click();
  await expect(preview).toContainText("No exceptions.");
  await expect(preview.getByRole("button", { name: "Remove file" })).toHaveCount(0);
  await exceptions.hover();
  await expect(removeShortcut).toHaveCount(0);

  const chats = page.getByRole("region", { name: "Chats" });
  const newChat = chats.getByRole("button", { name: "New chat", exact: true });
  const original = chats.getByRole("button", { name: "What is the international return policy?", exact: true });
  await expect(original).toBeVisible();
  for (let count = 2; count <= 10; count++) {
    await newChat.click();
    await expect(chats.getByText(`${count}/10`, { exact: true })).toBeVisible();
  }
  await expect(log(page)).not.toContainText("60 days");
  await newChat.click();
  await expect(chats.getByRole("alert")).toContainText("already has 10 chats");
  await expect(chats.getByRole("button", { name: "Chat 10", exact: true })).toHaveAttribute("aria-current", "true");
  await original.click();
  await expect(log(page)).toContainText("60 days");
  await expect(page.locator(".scope")).toContainText("v3");
  const originalActions = chats.getByRole("button", { name: "Actions for What is the international return policy?", exact: true });
  await originalActions.click();
  await page.keyboard.press("Escape");
  await expect(originalActions).toBeFocused();
  await originalActions.click();
  await chats.getByRole("button", { name: "Rename chat", exact: true }).click();
  const rename = page.getByRole("dialog", { name: "Rename chat" });
  await rename.getByLabel("Chat name").fill("International returns");
  await rename.getByRole("button", { name: "Save name" }).click();
  const renamed = chats.getByRole("button", { name: "International returns", exact: true });
  await expect(renamed).toHaveAttribute("aria-current", "true");
  await expect(log(page)).toContainText("60 days");

  const tenth = chats.getByRole("button", { name: "Chat 10", exact: true });
  await tenth.click();
  const tenthActions = chats.getByRole("button", { name: "Actions for Chat 10", exact: true });
  await tenthActions.click();
  await chats.getByRole("button", { name: "Delete chat", exact: true }).click();
  const deleteChat = page.getByRole("dialog", { name: "Delete chat" });
  await deleteChat.getByRole("button", { name: "Cancel" }).click();
  await expect(tenth).toHaveAttribute("aria-current", "true");
  await tenthActions.click();
  await chats.getByRole("button", { name: "Delete chat", exact: true }).click();
  await deleteChat.getByRole("button", { name: "Delete chat", exact: true }).click();
  await expect(tenth).toHaveCount(0);
  await expect(chats.getByText("9/10", { exact: true })).toBeVisible();
  const rowGap = await chats.locator(".chat-list").evaluate(list => {
    const [first, second] = Array.from(list.children);
    return second.getBoundingClientRect().top - first.getBoundingClientRect().bottom;
  });
  expect(rowGap).toBeGreaterThan(0);
  await newChat.click();
  await expect(chats.getByText("10/10", { exact: true })).toBeVisible();
  await page.reload();
  await renamed.click();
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
