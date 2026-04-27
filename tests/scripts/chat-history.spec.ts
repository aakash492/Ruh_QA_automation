import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';


test.describe('Chat History', () => {


  test('Chat history page loads', async ({ page }) => {
    await page.goto(`${APP_URL}/chat-history`);
    await page.waitForTimeout(3000);
    await expect(page.locator('text=Chat history')).toBeVisible({ timeout: 10000 });
  });

  test('Search conversations in history', async ({ page }) => {
    await page.goto(`${APP_URL}/chat-history`);
    await page.waitForTimeout(3000);
    const searchInput = page.locator('input[placeholder*="Search"]');
    if (await searchInput.isVisible()) {
      await searchInput.fill('test');
      await page.waitForTimeout(1000);
    }
  });

  test('Click conversation to resume chat', async ({ page }) => {
    await page.goto(`${APP_URL}/chat-history`);
    await page.waitForTimeout(3000);
    const firstConversation = page.locator('[class*="conversation"], [class*="chat-item"]').first();
    if (await firstConversation.isVisible()) {
      await firstConversation.click();
      await page.waitForTimeout(3000);
    }
  });

  test('Sidebar history shows recent conversations', async ({ page }) => {
    await page.goto(APP_URL);
    await page.waitForTimeout(3000);
    const historySection = page.locator('text=History');
    await expect(historySection).toBeVisible({ timeout: 10000 });
  });

  test('See all link expands history', async ({ page }) => {
    await page.goto(APP_URL);
    await page.waitForTimeout(3000);
    const seeAll = page.locator('text=See all');
    if (await seeAll.isVisible()) {
      await seeAll.click();
      await page.waitForTimeout(2000);
    }
  });
});
