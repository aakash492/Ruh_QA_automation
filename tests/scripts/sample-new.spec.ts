import { test, expect } from '@playwright/test';

// Template spec — copy this file, rename it to <your-feature>.spec.ts,
// and fill in your test cases. The suite picks it up automatically.
//
// This file is AUTH-REQUIRED (relies on storageState from tests/.auth/user.json).
// If your feature is auth-free (login / signup / forgot-password screens), follow
// the pattern in login.spec.ts instead so the filename is matched by the
// *-noauth projects in tests/playwright.config.ts.

const APP_URL = 'https://app-qa.ruh.ai';

test.describe('Sample New Feature', () => {

  test.beforeEach(async ({ page }) => {
    // Land on the feature's route before every test.
    await page.goto(`${APP_URL}/`);
    await page.waitForLoadState('domcontentloaded');
  });

  test('Page loads with expected heading', async ({ page }) => {
    // Replace with the real heading / role / test-id of your screen.
    await expect(page.getByRole('heading', { name: /dashboard|welcome/i }))
      .toBeVisible({ timeout: 10000 });
  });

  test('Primary action button is visible and clickable', async ({ page }) => {
    const btn = page.getByRole('button', { name: /your action/i }).first();
    if (await btn.isVisible({ timeout: 5000 }).catch(() => false)) {
      await btn.click();
      await page.waitForTimeout(1000);
      // TODO: assert the result of the click (dialog opens, navigation, etc.)
    }
  });

  test('Form input accepts value', async ({ page }) => {
    const input = page.locator('input[placeholder*="Search"], input[name="query"]').first();
    if (await input.isVisible({ timeout: 5000 }).catch(() => false)) {
      await input.fill('example');
      await expect(input).toHaveValue('example');
    }
  });

  test('Error state shows for invalid input', async ({ page }) => {
    // TODO: trigger the invalid-input condition and assert the error toast /
    // inline validation message is visible.
    // Example:
    // await page.getByRole('button', { name: /submit/i }).click();
    // await expect(page.getByText(/required|invalid/i)).toBeVisible();
  });

});
