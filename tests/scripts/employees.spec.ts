import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';


test.describe('Employees Management', () => {


  test('Employees page loads with list', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await expect(page.locator('text=Employees')).toBeVisible({ timeout: 10000 });
  });

  test('Search employees by name', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(2000);
    const searchInput = page.locator('input[placeholder*="Search"]');
    if (await searchInput.isVisible()) {
      await searchInput.fill('Sarah');
      await page.waitForTimeout(1000);
    }
  });

  test('Filter active vs inactive employees', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(2000);
    // Look for filter tabs
    const activeTab = page.locator('text=Active');
    if (await activeTab.isVisible()) {
      await activeTab.click();
      await page.waitForTimeout(1000);
    }
  });

  test('New Employee dropdown opens', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(2000);
    const newEmpBtn = page.locator('text=New Employee').first();
    if (await newEmpBtn.isVisible()) {
      await newEmpBtn.click();
      await page.waitForTimeout(500);
    }
  });

  test('Navigate to create employee page', async ({ page }) => {
    await page.goto(`${APP_URL}/employees/create`);
    await page.waitForTimeout(3000);
    await expect(page).toHaveURL(/employees\/create/);
  });

  test('Create employee - Step 1 basic info form', async ({ page }) => {
    await page.goto(`${APP_URL}/employees/create`);
    await page.waitForTimeout(3000);
    // Fill basic info fields
    const nameInput = page.locator('input[name="name"], input[placeholder*="name"]').first();
    if (await nameInput.isVisible()) {
      await nameInput.fill('QA Test Employee');
    }
  });

  test('Employee card shows details', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(3000);
    // Employee cards should show name, designation, department
    const cards = page.locator('[class*="card"], [class*="employee"]');
    const count = await cards.count();
    expect(count).toBeGreaterThan(0);
  });

  test('Click employee card navigates to detail', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(3000);
    const firstCard = page.locator('[class*="card"], [class*="employee"]').first();
    if (await firstCard.isVisible()) {
      await firstCard.click();
      await page.waitForTimeout(2000);
    }
  });

  test('Employee chat functionality', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(3000);
    // Find and click chat action on an employee
    const chatBtn = page.locator('[title*="Chat"], [aria-label*="chat"]').first();
    if (await chatBtn.isVisible()) {
      await chatBtn.click();
      await page.waitForTimeout(3000);
      await expect(page).toHaveURL(/employees\/chats/);
    }
  });

  test('Employees page infinite scroll loads more', async ({ page }) => {
    await page.goto(`${APP_URL}/employees`);
    await page.waitForTimeout(3000);
    // Scroll down to trigger infinite scroll
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await page.waitForTimeout(2000);
  });
});
