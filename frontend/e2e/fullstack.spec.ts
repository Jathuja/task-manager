import fs from "fs";
import { expect, test, type Page } from "@playwright/test";

function readLatestEmailToken(recipientEmail?: string): string {
  const capturePath = process.env.E2E_EMAIL_CAPTURE;
  if (!capturePath) throw new Error("E2E_EMAIL_CAPTURE env var not set");
  const raw = fs.readFileSync(capturePath, "utf-8");
  const emails = JSON.parse(raw) as Array<{ to: string; token: string }>;
  const candidates = recipientEmail
    ? emails.filter((e) => e.to.toLowerCase() === recipientEmail.toLowerCase())
    : emails;
  const last = candidates[candidates.length - 1];
  if (!last?.token) {
    throw new Error(`No captured verification/reset token found for ${recipientEmail || "any user"}`);
  }
  return last.token;
}

async function registerAndVerifyUser(page: Page, uname: string, email: string, password: string) {
  await page.goto("/register");
  await page.getByLabel(/username/i).fill(uname);
  await page.getByLabel(/email/i).fill(email);
  await page.getByLabel(/^password/i).fill(password);
  await page.getByRole("button", { name: /sign up/i }).click();
  await expect(page.getByRole("heading", { name: /check your email/i })).toBeVisible();

  const verifyToken = readLatestEmailToken(email);
  await page.goto(`/verify-email?token=${encodeURIComponent(verifyToken)}`);
  await expect(page.getByRole("heading", { name: /confirm email verification/i })).toBeVisible();
  await page.getByRole("button", { name: /verify email address/i }).click();
  await expect(page.getByRole("heading", { name: /email verified/i })).toBeVisible();
}

test("Full-stack PlanNex workflows: auth, cookie refresh, projects, milestones, tasks, alerts, settings, logout", async ({
  page,
  context,
}) => {
  const uname = `e2e_user_${Date.now().toString().slice(-6)}`;
  const email = `${uname}@example.com`;
  const password = "StrongPass123!";

  // 1. Register -> verification-pending view
  await page.goto("/register");
  await page.getByLabel(/username/i).fill(uname);
  await page.getByLabel(/email/i).fill(email);
  await page.getByLabel(/^password/i).fill(password);
  await page.getByRole("button", { name: /sign up/i }).click();

  await expect(page.getByRole("heading", { name: /check your email/i })).toBeVisible();

  // 2. Unverified login rejected with resend UI
  await page.getByRole("button", { name: /go to sign in/i }).click();
  await page.getByLabel(/username/i).fill(uname);
  await page.getByLabel(/^password/i).fill(password);
  await page.getByRole("button", { name: /sign in/i }).click();

  await expect(page.getByText(/verify your email/i)).toBeVisible();

  // 3. Verify email via explicit POST confirmation button
  const verifyToken = readLatestEmailToken(email);
  await page.goto(`/verify-email?token=${encodeURIComponent(verifyToken)}`);
  await expect(page.getByRole("heading", { name: /confirm email verification/i })).toBeVisible();
  await page.getByRole("button", { name: /verify email address/i }).click();
  await expect(page.getByRole("heading", { name: /email verified/i })).toBeVisible();
  await page.getByRole("button", { name: /continue to sign in/i }).click();

  // 4. Login -> Dashboard, HttpOnly refresh cookie set, NO token in localStorage
  await page.getByLabel(/username/i).fill(uname);
  await page.getByLabel(/^password/i).fill(password);
  await page.getByRole("button", { name: /sign in/i }).click();

  await expect(page).toHaveURL(/\/dashboard/);
  const storedToken = await page.evaluate(() => window.localStorage.getItem("token"));
  expect(storedToken).toBeNull();

  const cookies = await context.cookies();
  const refreshCookie = cookies.find((c) => c.name === "plannex_refresh_token");
  expect(refreshCookie).toBeTruthy();
  expect(refreshCookie?.httpOnly).toBe(true);

  // Reload page -> stays logged in via HttpOnly refresh cookie
  await page.reload();
  await expect(page).toHaveURL(/\/dashboard/);

  // 5. Create Project & Milestone CRUD & Linked Task
  await page.getByRole("button", { name: /^projects$/i }).click();
  await expect(page).toHaveURL(/\/projects/);
  await page.getByRole("button", { name: /new project/i }).click();
  await page.getByLabel(/project name/i).fill("E2E Launch");
  await page.getByRole("button", { name: /create project/i }).click();

  await expect(page.getByText("E2E Launch")).toBeVisible();
  await page.getByText("E2E Launch").click();
  await expect(page).toHaveURL(/\/projects\/.+/);

  // Create & edit milestone
  await page.getByRole("button", { name: /add milestone/i }).click();
  await page.getByLabel(/milestone title/i).fill("Alpha Cut");
  await page.getByRole("button", { name: /create milestone/i }).click();
  await page.getByRole("button", { name: /^milestones$/i }).click();
  await expect(page.getByText("Alpha Cut")).toBeVisible();

  await page.getByRole("button", { name: /edit milestone alpha cut/i }).click();
  await page.getByLabel(/milestone title/i).fill("Beta Cut");
  await page.getByRole("button", { name: /save milestone/i }).click();
  await expect(page.getByText("Beta Cut")).toBeVisible();

  // Delete milestone via ConfirmDialog
  await page.getByRole("button", { name: /delete milestone beta cut/i }).click();
  await page.getByRole("button", { name: /^delete milestone$/i }).click();
  await expect(page.getByRole("heading", { name: "Beta Cut", exact: true })).not.toBeVisible();

  // Create task on Dashboard & toggle completion
  await page.getByRole("button", { name: /^dashboard$/i }).click();
  await page.getByRole("button", { name: "New Task", exact: true }).click();
  await page.getByLabel(/task title/i).fill("E2E Integration Task");
  await page.getByRole("button", { name: /create task/i }).click();
  await expect(page.getByText("E2E Integration Task")).toBeVisible();

  // Toggle task done -> generates persisted notification
  await page.getByRole("button", { name: /mark "e2e integration task" as done/i }).click();

  // 6. Inbox / Messages: verify persistence & dismiss persistence across reload
  await page.getByRole("button", { name: /^messages$/i }).click();
  await expect(page).toHaveURL(/\/inbox/);
  await expect(page.getByText(/e2e integration task/i)).toBeVisible();
  const dismissBtn = page.getByRole("button", { name: /dismiss/i }).first();
  if (await dismissBtn.isVisible()) {
    await dismissBtn.click();
    await page.reload();
    await expect(page.getByText(/e2e integration task/i)).not.toBeVisible();
  }

  // 7. Navigation across My Tasks, Tracking, and Calendar (Kanban <-> Calendar)
  await page.getByRole("button", { name: /^my tasks$/i }).click();
  await expect(page).toHaveURL(/\/my-tasks/);
  await page.getByPlaceholder(/search tasks/i).fill("E2E Integration");
  await expect(page.getByText("E2E Integration Task")).toBeVisible();
  await page.getByPlaceholder(/search tasks/i).fill("NoSuchTaskXYZ");
  await expect(page.getByText("E2E Integration Task")).not.toBeVisible();

  await page.getByRole("button", { name: /^tracking$/i }).click();
  await expect(page).toHaveURL(/\/tracking/);
  await expect(page.getByRole("heading", { name: /tracking & velocity/i })).toBeVisible();

  await page.getByRole("button", { name: /^calendar$/i }).click();
  await expect(page).toHaveURL(/\/calendar/);
  await page.getByRole("button", { name: /^calendar$/i }).last().click();
  await expect(page.locator(".rbc-calendar")).toBeVisible();

  // 8. Responsive mobile layout check & mobile nav drawer
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: /open navigation menu/i }).click();
  await expect(page.getByRole("button", { name: /^settings$/i })).toBeVisible();
  const hasHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1
  );
  expect(hasHorizontalOverflow).toBe(false);
  await page.getByRole("button", { name: /^settings$/i }).click();
  await page.setViewportSize({ width: 1280, height: 800 });

  // 9. Settings profile update & sign-in method badge + persistence
  await expect(page).toHaveURL(/\/settings/);
  await expect(page.getByText(/sign-in: email & password/i)).toBeVisible();
  await page.getByLabel(/full name/i).fill("E2E Full Name");
  await page.getByRole("button", { name: /save profile/i }).click();
  await expect(page.getByText(/profile updated/i)).toBeVisible();
  await page.reload();
  await expect(page.getByLabel(/full name/i)).toHaveValue("E2E Full Name");

  // 10. 404 NotFound & Logout -> protected route redirects
  await page.goto("/this-route-does-not-exist");
  await expect(page.getByRole("heading", { name: /page not found/i })).toBeVisible();
  await page.getByRole("button", { name: /back to dashboard/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await page.getByRole("button", { name: /logout/i }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login/);
});

test("Password recovery flow & strict multi-user isolation across UI sessions", async ({ page }) => {
  const userA = `e2e_rec_${Date.now().toString().slice(-6)}`;
  const emailA = `${userA}@example.com`;
  const passA1 = "InitialPass123";
  const passA2 = "RecoveredPass456";

  // 1. Register & verify User A, create a private project & task
  await registerAndVerifyUser(page, userA, emailA, passA1);
  await page.getByRole("button", { name: /continue to sign in/i }).click();
  await page.getByLabel(/username/i).fill(userA);
  await page.getByLabel(/^password/i).fill(passA1);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await page.getByRole("button", { name: "New Task", exact: true }).click();
  await page.getByLabel(/task title/i).fill("UserA Secret Task");
  await page.getByRole("button", { name: /create task/i }).click();
  await expect(page.getByText("UserA Secret Task")).toBeVisible();

  await page.getByRole("button", { name: /logout/i }).click();
  await expect(page).toHaveURL(/\/login/);

  // 2. Forgot password -> SMTP reset token -> Reset Password -> old fails, new succeeds
  await page.goto("/forgot-password");
  await page.getByLabel(/email address/i).fill(emailA);
  await page.getByRole("button", { name: /send reset link/i }).click();
  await expect(page.getByRole("heading", { name: /check your email/i })).toBeVisible();

  const resetToken = readLatestEmailToken(emailA);
  await page.goto(`/reset-password?token=${encodeURIComponent(resetToken)}`);
  await page.getByLabel(/^new password/i).fill(passA2);
  await page.getByLabel(/confirm new password/i).fill(passA2);
  await page.getByRole("button", { name: /reset password/i }).click();
  await expect(page.getByRole("heading", { name: /password reset complete/i })).toBeVisible();
  await page.getByRole("button", { name: /^sign in$/i }).click();

  await page.getByLabel(/username/i).fill(userA);
  await page.getByLabel(/^password/i).fill(passA1);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page.getByText(/incorrect username or password/i)).toBeVisible();

  await page.getByLabel(/^password/i).fill(passA2);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText("UserA Secret Task")).toBeVisible();
  await page.getByRole("button", { name: /logout/i }).click();

  // 3. Register & sign in as User B -> must NOT see User A's private tasks
  const userB = `e2e_iso_${Date.now().toString().slice(-6)}`;
  const emailB = `${userB}@example.com`;
  await registerAndVerifyUser(page, userB, emailB, "OtherStrongPass789");
  await page.getByRole("button", { name: /continue to sign in/i }).click();
  await page.getByLabel(/username/i).fill(userB);
  await page.getByLabel(/^password/i).fill("OtherStrongPass789");
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText("UserA Secret Task")).not.toBeVisible();
});
