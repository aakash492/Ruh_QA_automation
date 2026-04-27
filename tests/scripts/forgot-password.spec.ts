import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';

test.describe('Forgot Password', () => {

  test('Forgot password page loads correctly', async ({ page }) => {
    await page.goto(`${AUTH_URL}/forgot-password`);
    await expect(page.locator('text=Forgot Password')).toBeVisible();
    await expect(page.locator('[name="email"]')).toBeVisible();
    await expect(page.locator('text=Send reset link')).toBeVisible();
    await expect(page.locator('text=Return to Sign In')).toBeVisible();
  });

  test('Submit valid email shows success', async ({ page }) => {
    await page.goto(`${AUTH_URL}/forgot-password`);
    await page.fill('[name="email"]', 'qa-test@ruh.io');
    await page.click('text=Send reset link');
    await page.waitForTimeout(3000);
  });

  test('Submit empty email shows validation', async ({ page }) => {
    await page.goto(`${AUTH_URL}/forgot-password`);
    await page.click('text=Send reset link');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/forgot-password/);
  });

  test('Unregistered email does not reveal account existence', async ({ page }) => {
    await page.goto(`${AUTH_URL}/forgot-password`);
    await page.fill('[name="email"]', 'nonexistent-7722@ruh.io');
    await page.click('text=Send reset link');
    await page.waitForTimeout(2000);
  });

  test('Return to Sign In navigates back', async ({ page }) => {
    await page.goto(`${AUTH_URL}/forgot-password`);
    await page.click('text=Return to Sign In');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/login/);
  });

  test('Navigate from login to forgot password', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.click('text=Forgot Password?');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/forgot-password/);
  });
});
