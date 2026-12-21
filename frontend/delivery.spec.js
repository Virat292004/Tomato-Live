import { test, expect } from "@playwright/test";
test("Full handoff across four roles", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (res) => {
    if (res.url().includes("/api/") && res.status() >= 400)
      console.log(res.url(), res.status());
  });
  const click = (name) =>
    page
      .getByRole("button", { name, exact: true })
      .first()
      .click({ timeout: 12000 });
  await page.goto("/");
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "test-results/restaurants.png" });
  await page.getByRole("link", { name: /Park Street Kitchen/ }).click();
  await page.screenshot({ path: "test-results/menu.png" });
  await click("Add Chicken Biryani");
  await click("Add Mishti Doi");
  await click("Place order");
  await click("Pay ₹380 · Mock payment");
  await click("Open restaurant");
  await click("Accept order");
  await click("Mark food ready");
  await click("Open rider view");
  await page.getByText(/Accept offer ·/).click({ timeout: 16000 });
  await click("Pick up food");
  await click("Start simulated ride");
  await click("Track as customer");
  await expect(page.getByText(/Road route via OSRM/)).toBeVisible();
  await expect(page.getByText(/min · .* km/)).toBeVisible();
  await page.getByPlaceholder("Where is my order?").fill("Where is my order?");
  await click("Ask support");
  await expect(page.getByText(/Order status is/i)).toBeVisible();
  await expect(page.locator(".map-symbol.bike")).toBeVisible();
  const length = () =>
    page.locator(".road-left").evaluate((el) => el.getTotalLength());
  const initial = await length();
  await expect.poll(length).toBeLessThan(initial - 15);
  await page.screenshot({ path: "test-results/trip.png" });
  await click("Admin");
  await expect(page.getByText("Paid value")).toBeVisible();
  await click("Rider");
  await page.reload();
  await click("Rider");
  await page
    .getByRole("button", { name: "Confirm delivery" })
    .click({ timeout: 55000 });
  await expect(page.getByRole("heading", { name: "Delivered" })).toBeVisible();
  expect(errors).toEqual([]);
});
test("Mobile menu and cancellation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.screenshot({ path: "test-results/mobile.png" });
  await page.getByRole("link", { name: /Tangra Wok/ }).click();
  await page.getByRole("button", { name: "Veg only" }).click();
  await expect(page.getByText("Chicken Momos")).toHaveCount(0);
  await page.getByRole("button", { name: "Add Mishti Doi" }).click();
  await page.getByText("View bag", { exact: false }).click();
  await page.getByText("Place order").click();
  await page.getByText("Cancel order").click();
  await expect(page.getByRole("heading", { name: "Cancelled" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
});

test("Platform requires sign-in", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Admin", exact: true }).click();
  await page.getByRole("button", { name: "Platform", exact: true }).click();
  await expect(page.getByLabel("Email")).toBeVisible();
  await expect(page.getByText("Latest orders")).toHaveCount(0);
});

test("Fleet UI follows an order and pages history with fixture responses", async ({
  page,
  request,
}) => {
  const { road, fixes } = await (await request.get("/api/demo-route")).json();
  const order = {
    id: "abc123",
    status: "PICKED_UP",
    total: 9500,
    delivery: road.at(-1),
    rider_id: "r1",
    ...road[0],
  };
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const payload = {
      "/api/auth/login": { token: "test-only" },
      "/api/auth/me": { role: "ADMIN" },
      "/api/admin/dashboard": { orders: 51, paid: 51, riders: 1, waiting: 0 },
      "/api/admin/delays": [],
      "/api/admin/live": {
        road,
        orders: [order],
        riders: [
          { rider_id: "r1", location: fixes[20], occupied: 1, capacity: 1 },
        ],
      },
      "/api/admin/orders":
        url.searchParams.get("offset") === "50"
          ? [{ ...order, id: "end123" }]
          : Array.from({ length: 51 }, (_, i) => ({ ...order, id: String(i) })),
    };
    await route.fulfill({ json: payload[url.pathname] });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Admin", exact: true }).click();
  await page.getByRole("button", { name: "Platform", exact: true }).click();
  await page.getByLabel("Email").fill("operator@example.test");
  await page.getByLabel("Password").fill("fixture-only");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByLabel("Follow order").selectOption("abc123");
  await expect(page.locator(".map-symbol.bike")).toBeVisible();
  await expect(page.locator(".map-symbol.home")).toBeVisible();
  await expect(page.locator(".road-left")).toBeVisible();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("#END123")).toBeVisible();
});

test("Restaurant search and separate bags", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("searchbox").fill("pizza");
  await expect(page.locator(".restaurant")).toHaveCount(1);
  await page.getByRole("link", { name: /Corner Oven/ }).click();
  await page.getByRole("button", { name: "Add Margherita Pizza" }).click();
  await page.getByText("All restaurants").click();
  await page.getByRole("searchbox").clear();
  await page.getByRole("link", { name: /Kathi & Co/ }).click();
  await expect(page.getByText("Your bag is empty")).toBeVisible();
  await expect(page.getByText("Margherita Pizza")).toHaveCount(0);
  await page.goBack();
  await page.getByRole("link", { name: /Corner Oven/ }).click();
  await expect(page.getByText("1 item")).toBeVisible();
});
