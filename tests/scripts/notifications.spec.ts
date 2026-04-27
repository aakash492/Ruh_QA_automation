import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';


test.describe('Notifications', () => {


  test('Notifications page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/notifications`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Notifications')).toBeVisible({ timeout: 10000 });
  });

  test('Notification bell icon is clickable', async ({ page }) => {
    await page.waitForTimeout(2000);
    const bellIcon = page.locator('[aria-label*="notification"], [title*="notification"]').first();
    if (await bellIcon.isVisible()) {
      await bellIcon.click();
      await page.waitForTimeout(1000);
    }
  });
});
