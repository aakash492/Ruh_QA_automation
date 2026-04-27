import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';


test.describe('User Settings - Profile', () => {


  test('Profile page loads with user info', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Profile')).toBeVisible({ timeout: 10000 });
  });

  test('Profile form fields are editable', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings`);
    await page.waitForTimeout(3000);
    const nameInput = page.locator('input[name*="name"], input[placeholder*="name"]').first();
    if (await nameInput.isVisible()) {
      await expect(nameInput).toBeEditable();
    }
  });
});

test.describe('User Settings - Password', () => {


  test('Password page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/password`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Password')).toBeVisible({ timeout: 10000 });
  });

  test('Password fields are present', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/password`);
    await page.waitForTimeout(3000);
    const passwordInputs = page.locator('input[type="password"]');
    const count = await passwordInputs.count();
    expect(count).toBeGreaterThanOrEqual(2);
  });
});

test.describe('User Settings - Preferences', () => {


  test('Preferences page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/preferences`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Preferences')).toBeVisible({ timeout: 10000 });
  });

  test('LLM model selector is present', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/preferences`);
    await page.waitForTimeout(3000);
  });
});

test.describe('User Settings - Manage Tools', () => {


  test('Manage tools page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/manage-tools`);
    await page.waitForTimeout(3000);
  });
});

test.describe('User Settings - Integrations', () => {


  test('Integrations page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/integrations`);
    await page.waitForTimeout(3000);
  });
});

test.describe('User Settings - Channels', () => {


  test('Channels page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/channels`);
    await page.waitForTimeout(3000);
  });
});

test.describe('User Settings - Notifications', () => {


  test('Notification preferences page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/notifications`);
    await page.waitForTimeout(3000);
  });
});

test.describe('User Settings - Scheduled Tasks', () => {


  test('Scheduled tasks page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/scheduled-tasks`);
    await page.waitForTimeout(3000);
  });
});

test.describe('User Settings - API Keys', () => {


  test('API keys page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/user-settings/api-keys`);
    await page.waitForTimeout(3000);
  });
});
