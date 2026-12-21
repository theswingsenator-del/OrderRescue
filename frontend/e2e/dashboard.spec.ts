import { test, expect } from "@playwright/test";

const API_BASE = "http://localhost:8000/api";

test.describe("Dashboard", () => {
  test("trace viewer opens and shows run details", async ({ page }) => {
    // Mock incidents list
    await page.route(`${API_BASE}/incidents`, (route) =>
      route.fulfill({
        json: [
          {
            id: "aaaa-1111",
            order_id: "bbbb-2222",
            incident_type: "stuck_order",
            status: "investigating",
            summary: "Order stuck for 72 hours",
            created_at: new Date().toISOString(),
            resolved_at: null,
          },
        ],
      })
    );

    // Mock incident detail
    await page.route(`${API_BASE}/incidents/aaaa-1111`, (route) =>
      route.fulfill({
        json: {
          id: "aaaa-1111",
          order_id: "bbbb-2222",
          incident_type: "stuck_order",
          status: "investigating",
          summary: "Order stuck for 72 hours",
          created_at: new Date().toISOString(),
          resolved_at: null,
        },
      })
    );

    // Mock runs with tool calls and guard result
    await page.route(`${API_BASE}/incidents/aaaa-1111/runs`, (route) =>
      route.fulfill({
        json: [
          {
            id: "run-001",
            incident_id: "aaaa-1111",
            trigger: "incident:stuck_order",
            tool_calls: [
              { name: "get_order", input: { order_id: "bbbb-2222" }, output: { reference: "ORD-0001" }, duration_ms: 15 },
              { name: "get_payments", input: { order_id: "bbbb-2222" }, output: [{ status: "success" }], duration_ms: 12 },
            ],
            retrieved_chunks: [
              { chunk_id: "c1", source_file: "shipping_delays.md", heading: "Shipping Delays", content: "Policy text here" },
            ],
            model_output: '{"action":"open_ticket"}',
            action: "open_ticket",
            action_payload: { draft: "Ticket opened for stuck order" },
            guard_passed: true,
            guard_reason: "",
            is_retry: false,
            cost_usd: 0.001,
            input_tokens: 500,
            output_tokens: 100,
            latency_ms: 2000,
            created_at: new Date().toISOString(),
          },
        ],
      })
    );

    await page.goto("/");
    await expect(page.getByText("Stuck Order")).toBeVisible();
    await page.getByText("Stuck Order").click();

    // Trace viewer elements
    await expect(page.getByText("Run Trace")).toBeVisible();
    await expect(page.getByText("get_order")).toBeVisible();
    await expect(page.getByText("get_payments")).toBeVisible();
    await expect(page.getByText("shipping_delays.md")).toBeVisible();
    await expect(page.getByText("Guard Passed")).toBeVisible();
    await expect(page.getByText("$0.0010")).toBeVisible();
  });

  test("approval requires admin key — rejects without it", async ({ page }) => {
    // Mock approvals list — match any /approvals path
    await page.route(`${API_BASE}/approvals**`, (route) => {
      const url = route.request().url();
      if (url.includes("/review")) {
        const headers = route.request().headers();
        if (!headers["x-admin-key"] || headers["x-admin-key"] !== "orderrescue-admin-dev") {
          return route.fulfill({
            status: 403,
            contentType: "application/json",
            body: JSON.stringify({ detail: "Invalid admin key" }),
          });
        }
        return route.fulfill({
          contentType: "application/json",
          body: JSON.stringify({ id: "appr-001", status: "approved" }),
        });
      }
      return route.fulfill({
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "appr-001",
            incident_id: "aaaa-1111",
            agent_run_id: "run-001",
            action: "draft_customer_message",
            draft: "Dear customer, your order is on the way.",
            edited_draft: null,
            status: "pending",
            created_at: new Date().toISOString(),
            reviewed_at: null,
          },
        ]),
      });
    });

    await page.goto("/approvals");
    await expect(page.getByText("Draft Message")).toBeVisible();

    // Click approve without entering admin key — should show error
    await page.getByRole("button", { name: /^Approve$/ }).click();
    await expect(page.getByText(/403/)).toBeVisible({ timeout: 5000 });
  });

  test("simulate page blocked without admin key", async ({ page }) => {
    // Mock simulate endpoint to require key
    await page.route(`${API_BASE}/simulate*`, (route) => {
      const headers = route.request().headers();
      if (!headers["x-admin-key"] || headers["x-admin-key"] === "") {
        return route.fulfill({ status: 403, json: { detail: "Invalid admin key" } });
      }
      return route.fulfill({ json: { incident_id: "new-inc" } });
    });

    await page.goto("/simulate");
    await expect(page.getByRole("heading", { name: "Simulate" })).toBeVisible();

    // Try to simulate without admin key
    await page.getByRole("button", { name: /Simulate Problem/ }).click();
    await expect(page.getByText("Admin key required")).toBeVisible();
  });
});
