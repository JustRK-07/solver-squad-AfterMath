import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page, request }) => {
  expect((await request.post("/api/reset", { data: {} })).ok()).toBe(true);
  await page.goto("/");
  await expect(page.getByTestId("memory-size")).toHaveText("11 incidents in memory");
});

test("a recorded success raises confidence in the next diagnosis", async ({ page }) => {
  await page.getByRole("button", { name: "Login 429s" }).click();
  await expect(page.getByTestId("verdict")).toContainText("Untested idea");
  await expect(page.getByTestId("option-shed-legacy-gateway")).toContainText("Vetoed");
  await expect(page.getByTestId("confidence")).toHaveText("33%");

  await page.getByLabel("Yes").check();
  await page.getByLabel("Minutes spent").fill("12");
  await page.getByRole("button", { name: "Save outcome" }).click();
  await expect(page.getByTestId("learned")).toContainText("Saved as INC-012");
  await expect(page.getByTestId("memory-size")).toHaveText("12 incidents in memory");

  const download = page.waitForEvent("download");
  await page.getByText("Download postmortem draft").click();
  expect(await readFile(await (await download).path(), "utf8")).toContain("Shed load at Envoy");

  await page.getByRole("button", { name: "Diagnose it again" }).click();
  await expect(page.getByTestId("confidence")).toHaveText("60%");
});

test("a fix that just failed is not offered again", async ({ page }) => {
  await page.getByRole("button", { name: "Worker out of memory" }).click();
  await page.getByLabel("No", { exact: true }).check();
  await page.getByLabel("Minutes spent").fill("40");
  await page.getByRole("button", { name: "Save outcome" }).click();
  await page.getByRole("button", { name: "What should I try next?" }).click();
  await expect(page.getByTestId("option-bound-cache-lru")).toContainText("already failed during this incident");
});

test("a new kind of incident is admitted, then remembered", async ({ page }) => {
  await page.getByRole("button", { name: "Never seen before" }).click();
  await expect(page.getByTestId("verdict")).toContainText("New kind of incident");
  await page.getByLabel("Describe the fix").fill("Roll back the broker");
  await page.getByLabel("Yes").check();
  await page.getByLabel("Minutes spent").fill("30");
  await page.getByRole("button", { name: "Save outcome" }).click();
  await page.getByRole("button", { name: "Diagnose it again" }).click();
  await expect(page.getByTestId("verdict")).toContainText("Roll back the broker");
});

test("a logged change lowers trust in older results", async ({ page }) => {
  await page.getByRole("tab", { name: "Memory" }).click();
  const card = page.getByTestId("pattern-cert-expiry");
  await expect(card).toContainText("54%");
  await page.getByLabel("Component").fill("tls");
  await page.getByLabel("What changed?").fill("New certificate authority");
  await page.getByRole("button", { name: "Add change" }).click();
  await expect(page.getByText("CHG-002")).toBeVisible();
  await expect(card).not.toContainText("54%");
});

test("results and errors are shown as they are", async ({ page }) => {
  await page.getByRole("tab", { name: "Evaluation" }).click();
  await expect(page.getByTestId("simulation")).toContainText("Copy the latest success");
  await page.route("**/api/diagnose", (r) => r.fulfill({ status: 502, json: { detail: "The backend is not reachable." } }));
  await page.getByRole("tab", { name: "Diagnose" }).click();
  await page.getByRole("button", { name: "Login 429s" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "not reachable" })).toBeVisible();
  await expect(page.getByTestId("verdict")).toHaveCount(0);
});
