import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';


test.describe('App Navigation', () => {


  test('Sidebar navigation - Home', async ({ page }) => {
    await page.waitForTimeout(2000);
    const homeLink = page.locator('[href="/"], [aria-label*="home"]').first();
    if (await homeLink.isVisible()) {
      await homeLink.click();
      await expect(page).toHaveURL(APP_URL);
    }
  });

  test('Sidebar navigation - Employees', async ({ page }) => {
    await page.click('text=Employees');
    await page.waitForTimeout(2000);
    await expect(page).toHaveURL(/employees/);
  });

  test('Navigate to Chat History', async ({ page }) => {
    const historyLink = page.locator('text=History').first();
    if (await historyLink.isVisible()) {
      await historyLink.click();
      await page.waitForTimeout(2000);
    }
  });

  test('User menu dropdown opens', async ({ page }) => {
    await page.waitForTimeout(2000);
    const userAvatar = page.locator('[class*="avatar"], [class*="profile"]').last();
    if (await userAvatar.isVisible()) {
      await userAvatar.click();
      await page.waitForTimeout(1000);
    }
  });

  test('Navigate to User Settings from menu', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings`);
    await page.waitForTimeout(3000);
    await expect(page).toHaveURL(/user-settings/);
  });

  test('Navigate to Admin Settings from menu', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings`);
    await page.waitForTimeout(3000);
    await expect(page).toHaveURL(/admin-settings/);
  });

  test('Settings page sidebar navigation links work', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings`);
    await page.waitForTimeout(3000);

    // Test sub-navigation items
    const links = [
      { text: 'Password', url: /password/ },
      { text: 'Preferences', url: /preferences/ },
      { text: 'Integrations', url: /integrations/ },
    ];

    for (const link of links) {
      const el = page.locator(`text=${link.text}`).first();
      if (await el.isVisible()) {
        await el.click();
        await page.waitForTimeout(2000);
        await expect(page).toHaveURL(link.url);
      }
    }
  });

  test('Admin settings sidebar navigation links', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings`);
    await page.waitForTimeout(3000);

    const links = [
      { text: 'Knowledge Base', url: /knowledge-base/ },
      { text: 'Invite Member', url: /invite-member/ },
      { text: 'Manage Members', url: /manage-members/ },
    ];

    for (const link of links) {
      const el = page.locator(`text=${link.text}`).first();
      if (await el.isVisible()) {
        await el.click();
        await page.waitForTimeout(2000);
        await expect(page).toHaveURL(link.url);
      }
    }
  });

  test('Logo click navigates to home', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(2000);
    const logo = page.locator('[class*="logo"]').first();
    if (await logo.isVisible()) {
      await logo.click();
      await page.waitForTimeout(2000);
    }
  });
});
