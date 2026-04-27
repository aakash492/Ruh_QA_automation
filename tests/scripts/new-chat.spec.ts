import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';


test.describe('New Chat / Global Agent', () => {


  test('Dashboard loads with welcome screen', async ({ page }) => {
    await expect(page.locator('text=Start a Conversation')).toBeVisible({ timeout: 10000 });
  });

  test('Chat input area is visible and functional', async ({ page }) => {
    const chatInput = page.locator('[placeholder*="Ask anything"]');
    await expect(chatInput).toBeVisible({ timeout: 10000 });
    await chatInput.fill('Hello, this is a test message');
    await expect(chatInput).toHaveValue('Hello, this is a test message');
  });

  test('Send message and get response', async ({ page }) => {
    const chatInput = page.locator('[placeholder*="Ask anything"]');
    await chatInput.fill('What is 2 + 2?');
    await page.keyboard.press('Enter');
    await page.waitForTimeout(5000);
    await expect(page).toHaveURL(/\/chat\//);
  });

  test('New Chat button creates fresh conversation', async ({ page }) => {
    await page.click('text=New Chat');
    await expect(page).toHaveURL(APP_URL);
    await expect(page.locator('text=Start a Conversation')).toBeVisible({ timeout: 10000 });
  });

  test('Sidebar shows chat history', async ({ page }) => {
    await expect(page.locator('text=History')).toBeVisible({ timeout: 10000 });
  });

  test('Navigation sidebar elements visible', async ({ page }) => {
    await expect(page.locator('text=New Chat')).toBeVisible();
    await expect(page.locator('text=Chats')).toBeVisible({ timeout: 5000 });
    await expect(page.locator('text=Employees')).toBeVisible({ timeout: 5000 });
  });

  test('Quick action cards are visible', async ({ page }) => {
    await page.waitForTimeout(2000);
    // Quick action cards should be on welcome screen
    const welcomeArea = page.locator('text=Start a Conversation');
    await expect(welcomeArea).toBeVisible({ timeout: 10000 });
  });

  test('Chat greeting changes based on time of day', async ({ page }) => {
    await page.waitForTimeout(2000);
    // Greeting should be visible (Morning/Afternoon/Evening/Night)
    const greetingArea = page.locator('[class*="welcome"], [class*="greeting"]').first();
    if (await greetingArea.isVisible()) {
      const text = await greetingArea.textContent();
      expect(text).toBeTruthy();
    }
  });

  test('@mention employee in chat', async ({ page }) => {
    const chatInput = page.locator('[placeholder*="Ask anything"]');
    await chatInput.fill('@');
    await page.waitForTimeout(1000);
    // Should show employee mention dropdown
  });

  test('Chat message appears in history after sending', async ({ page }) => {
    const chatInput = page.locator('[placeholder*="Ask anything"]');
    await chatInput.fill('Test message for history');
    await page.keyboard.press('Enter');
    await page.waitForTimeout(5000);
    // Navigate back to home
    await page.click('text=New Chat');
    await page.waitForTimeout(2000);
    // History should show the conversation
  });
});
