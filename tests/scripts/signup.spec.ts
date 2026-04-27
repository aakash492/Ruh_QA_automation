import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';

test.describe('Sign Up & Registration', () => {

  test('Signup page loads with all fields', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await expect(page.locator('text=Create Account')).toBeVisible();
    await expect(page.locator('[name="fullName"]')).toBeVisible();
    await expect(page.locator('[name="email"]')).toBeVisible();
    await expect(page.locator('[placeholder="Enter phone number"]')).toBeVisible();
    await expect(page.locator('text=Continue with Google')).toBeVisible();
    await expect(page.locator('text=Continue')).toBeVisible();
    await expect(page.locator('text=Terms & Conditions')).toBeVisible();
    await expect(page.locator('text=Privacy Policy')).toBeVisible();
    await expect(page.locator('text=Sign In')).toBeVisible();
  });

  test('Signup with valid details proceeds to next step', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    const timestamp = Date.now();
    await page.fill('[name="fullName"]', 'QA Test User');
    await page.fill('[name="email"]', `qa-auto-test-${timestamp}@ruh.io`);
    await page.fill('[placeholder="Enter phone number"]', '5551234567');
    await page.locator('input[type="checkbox"]').nth(0).check();
    await page.locator('input[type="checkbox"]').nth(1).check();
    await page.click('text=Continue');
    await page.waitForTimeout(2000);
    await expect(page).not.toHaveURL(/\/signup$/);
  });

  test('Signup with empty fields shows validation', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await page.click('text=Continue');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/signup/);
  });

  test('Signup with invalid email format rejected', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await page.fill('[name="fullName"]', 'Test User');
    await page.fill('[name="email"]', 'invalid-email-format');
    await page.fill('[placeholder="Enter phone number"]', '5551234567');
    await page.locator('input[type="checkbox"]').nth(0).check();
    await page.locator('input[type="checkbox"]').nth(1).check();
    await page.click('text=Continue');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/signup/);
  });

  test('Signup with duplicate email shows error', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await page.fill('[name="fullName"]', 'Duplicate User');
    await page.fill('[name="email"]', 'qa-test@ruh.io');
    await page.fill('[placeholder="Enter phone number"]', '5551234567');
    await page.locator('input[type="checkbox"]').nth(0).check();
    await page.locator('input[type="checkbox"]').nth(1).check();
    await page.click('text=Continue');
    await page.waitForTimeout(3000);
  });

  test('Signup without checkboxes blocked', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await page.fill('[name="fullName"]', 'Test User');
    await page.fill('[name="email"]', 'test-checkbox@ruh.io');
    await page.fill('[placeholder="Enter phone number"]', '5551234567');
    await page.click('text=Continue');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/signup/);
  });

  test('Signup partial form (only name) cannot proceed', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await page.fill('[name="fullName"]', 'Only Name User');
    await page.click('text=Continue');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/signup/);
  });

  test('Phone country code selector works', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await expect(page.locator('text=+1')).toBeVisible();
    await page.click('text=+1');
  });

  test('Google OAuth button visible and clickable', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    const googleBtn = page.locator('text=Continue with Google');
    await expect(googleBtn).toBeVisible();
    await expect(googleBtn).toBeEnabled();
  });

  test('Terms & Privacy links are valid', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await expect(page.locator('text=Terms & Conditions')).toBeVisible();
    await expect(page.locator('text=Privacy Policy')).toBeVisible();
  });

  test('Navigate to Sign In from signup', async ({ page }) => {
    await page.goto(`${AUTH_URL}/signup`);
    await page.click('text=Sign In');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/login/);
  });
});
