import { expect, test } from "@playwright/test";

const ALL_ROUTES: Array<{ path: string; label: string }> = [
  { path: "/", label: "Executive Dashboard" },
  { path: "/products", label: "Product Portfolio" },
  { path: "/products/CORE-LEDGER/sources", label: "Sources & Eras (Legacy)" },
  { path: "/workspace", label: "Research Workspace" },
  { path: "/runs/latest", label: "Live Agent Command Centre" },
  { path: "/runs/latest/workflow", label: "Workflow Canvas" },
  { path: "/repositories", label: "Repository Explorer" },
  { path: "/evidence", label: "Evidence Explorer" },
  { path: "/versions", label: "Version Comparison" },
  { path: "/conflicts", label: "Conflict Management" },
  { path: "/gaps", label: "Gap Analysis" },
  { path: "/quality", label: "Quality Dashboard" },
  { path: "/studio/latest", label: "Document Studio" },
  { path: "/publisher", label: "Confluence Publisher" },
  { path: "/agents", label: "Agent Registry" },
  { path: "/models", label: "Models & Providers" },
  { path: "/connectors", label: "Connector Management" },
  { path: "/audit", label: "Audit History" },
  { path: "/settings", label: "System Settings" },
];

test.describe("APILA Command Centre — Full 19-Route UX, Accessibility & Theme E2E Suite", () => {
  for (const route of ALL_ROUTES) {
    test(`renders ${route.label} (${route.path}) without errors`, async ({ page }) => {
      const consoleErrors: string[] = [];
      const pageErrors: string[] = [];
      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });
      page.on("pageerror", (err) => pageErrors.push(err.message));

      const response = await page.goto(route.path, {
        waitUntil: route.path === "/runs/latest" ? "load" : "networkidle",
      });
      expect(response?.status()).toBe(200);
      await expect(page.locator("body")).toBeVisible();
      await expect(page.locator("main#main-content")).toBeVisible();
      if (route.path === "/runs/latest") {
        await page.waitForTimeout(800);
      }

      const bodyText = await page.locator("body").innerText();
      expect(bodyText.length).toBeGreaterThan(80);
      expect(pageErrors, `Page errors on ${route.path}`).toEqual([]);
      expect(consoleErrors, `Console errors on ${route.path}`).toEqual([]);
    });
  }

  test("switches cleanly between dark and light themes and persists across reload", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    await page.getByRole("button", { name: /Switch to light theme/i }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

    await page.reload({ waitUntil: "networkidle" });
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

    await page.getByRole("button", { name: /Switch to dark theme/i }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  });

  test("accessibility: skip link, accessible dialogs, and command palette (Ctrl/Cmd+K)", async ({ page }) => {
    await page.goto("/", { waitUntil: "networkidle" });
    await expect(page.locator("a[href='#main-content']")).toBeAttached();
    await expect(page.locator("main#main-content")).toBeVisible();

    await page.keyboard.press(process.platform === "darwin" ? "Meta+k" : "Control+k");
    const dialog = page.getByRole("dialog", { name: /Command palette/i });
    await expect(dialog).toBeVisible();
    await dialog.locator("input").fill("conflicts");
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  });

  test("URL-synced filters persist across reloads on /conflicts, /gaps, /evidence, and /repositories", async ({ page }) => {
    await page.goto("/conflicts?severity=critical", { waitUntil: "networkidle" });
    await expect(page.getByRole("button", { name: "critical" })).toHaveAttribute("aria-pressed", "true");

    await page.goto("/gaps?severity=high", { waitUntil: "networkidle" });
    await expect(page.getByRole("button", { name: "high" })).toHaveAttribute("aria-pressed", "true");

    await page.goto("/evidence?status=conflicting", { waitUntil: "networkidle" });
    await expect(page.getByRole("button", { name: "conflicting" })).toHaveAttribute("aria-pressed", "true");

    await page.goto("/repositories?source=github", { waitUntil: "networkidle" });
    await expect(page.getByRole("button", { name: "github" })).toHaveAttribute("aria-pressed", "true");
  });

  test("destructive unlink binding opens confirmation dialog instead of deleting immediately", async ({ page }) => {
    await page.goto("/products/CORE-LEDGER/sources", { waitUntil: "networkidle" });
    const unlinkBtn = page.getByRole("button", { name: /Unlink binding/i }).first();
    if (await unlinkBtn.count()) {
      await unlinkBtn.click();
      const alertDialog = page.getByRole("alertdialog");
      await expect(alertDialog).toBeVisible();
      await alertDialog.getByRole("button", { name: "Cancel" }).click();
      await expect(alertDialog).toBeHidden();
    }
  });

  test("document studio renders shell and content cleanly", async ({ page }) => {
    await page.goto("/studio/latest", { waitUntil: "networkidle" });
    await expect(page.locator("main#main-content").getByText(/Document Studio|No dossier/i).first()).toBeVisible();
    await expect(page.locator("main#main-content svg").first()).toBeVisible();
  });

  test("workflow canvas renders shell or React Flow graph", async ({ page }) => {
    await page.goto("/runs/latest/workflow", { waitUntil: "networkidle" });
    await expect(page.locator("main#main-content").getByText(/Workflow Graph|No run|Select a run/i).first()).toBeVisible();
  });
});
