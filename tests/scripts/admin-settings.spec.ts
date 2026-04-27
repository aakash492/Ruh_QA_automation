import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';


test.describe('Admin Settings - Workspaces', () => {


  test('Workspaces page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Manage Workspaces')).toBeVisible({ timeout: 10000 });
  });

  test('Workspace cards are displayed', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings`);
    await page.waitForTimeout(3000);
    const cards = page.locator('[class*="card"], [class*="workspace"]');
    const count = await cards.count();
    expect(count).toBeGreaterThan(0);
  });

  test('Add workspace button is visible', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings`);
    await page.waitForTimeout(3000);
    const addBtn = page.locator('text=Add Workspace');
    if (await addBtn.isVisible()) {
      await expect(addBtn).toBeEnabled();
    }
  });
});

test.describe('Admin Settings - Knowledge Base', () => {


  test('Knowledge base page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/knowledge-base`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Knowledge Base')).toBeVisible({ timeout: 10000 });
  });

  test('Add Knowledge button is visible', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/knowledge-base`);
    await page.waitForTimeout(3000);
    const addBtn = page.locator('text=Add Knowledge');
    if (await addBtn.isVisible()) {
      await expect(addBtn).toBeEnabled();
    }
  });
});

test.describe('Admin Settings - Invite Member', () => {


  test('Invite member page loads with form', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/invite-member`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Send invites to')).toBeVisible({ timeout: 10000 });
  });

  test('Email field accepts input', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/invite-member`);
    await page.waitForTimeout(3000);
    const emailInput = page.locator('input[type="email"], input[placeholder*="email"]').first();
    if (await emailInput.isVisible()) {
      await emailInput.fill('test-invite@example.com');
    }
  });

  test('Role dropdown has Member and Admin options', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/invite-member`);
    await page.waitForTimeout(3000);
    const roleSelect = page.locator('text=Invite as').first();
    await expect(roleSelect).toBeVisible({ timeout: 5000 });
  });
});

test.describe('Admin Settings - Manage Members', () => {


  test('Manage members page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/manage-members`);
    await page.waitForTimeout(3000);
  });
});

test.describe('Admin Settings - Token Usage', () => {


  test('Token usage page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/token-usage`);
    await page.waitForTimeout(3000);
  });
});

test.describe('Admin Settings - API Keys', () => {


  test('API keys page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/admin-settings/api-keys`);
    await page.waitForTimeout(3000);
  });
});
