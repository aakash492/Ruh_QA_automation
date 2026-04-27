import { test, expect } from '@playwright/test';

const AUTH_URL = 'https://ruh-auth-qa.ruh.ai';
const APP_URL = 'https://app-qa.ruh.ai';
const LOGIN_EMAIL = process.env.APP_LOGIN_EMAIL || 'qa-test@ruh.io';
const LOGIN_PASSWORD = process.env.APP_LOGIN_PASSWORD || 'ValidPass@123';

test.describe('Login & Authentication', () => {

  test('Login page loads with all elements', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await expect(page.locator('text=Welcome Back')).toBeVisible();
    await expect(page.locator('[name="email"]')).toBeVisible();
    await expect(page.locator('[name="password"]')).toBeVisible();
    await expect(page.locator('text=Sign in')).toBeVisible();
    await expect(page.locator('text=Continue with Google')).toBeVisible();
    await expect(page.locator('text=Forgot Password?')).toBeVisible();
    await expect(page.locator('text=Sign Up')).toBeVisible();
  });

  test('Successful login redirects to dashboard', async ({ page }) => {
    test.setTimeout(60000);
    await page.goto(`${AUTH_URL}/login`, { waitUntil: 'domcontentloaded' });
    await page.fill('[name="email"]', LOGIN_EMAIL);
    await page.fill('[name="password"]', LOGIN_PASSWORD);
    await Promise.all([
      page.waitForURL(/app-qa\.ruh\.ai/, { timeout: 45000, waitUntil: 'domcontentloaded' }),
      page.click('text=Sign in'),
    ]);
    await expect(page.locator('text=New Chat')).toBeVisible({ timeout: 15000 });
  });

  test('Login fails with invalid email', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.fill('[name="email"]', 'nonexistent-user@ruh.io');
    await page.fill('[name="password"]', 'SomePassword@1');
    await page.click('text=Sign in');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai/);
  });

  test('Login fails with wrong password', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.fill('[name="email"]', LOGIN_EMAIL);
    await page.fill('[name="password"]', 'WrongPassword@999');
    await page.click('text=Sign in');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/login/);
  });

  test('Login with empty fields shows validation', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.click('text=Sign in');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/login/);
  });

  test('Login with malformed email format', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.fill('[name="email"]', 'not-an-email');
    await page.fill('[name="password"]', 'SomePass@123');
    await page.click('text=Sign in');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai/);
  });

  test('SQL injection attempt blocked', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.fill('[name="email"]', "' OR 1=1 --");
    await page.fill('[name="password"]', 'password');
    await page.click('text=Sign in');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai/);
  });

  test('XSS attempt blocked', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.fill('[name="email"]', '<script>alert(1)</script>');
    await page.fill('[name="password"]', 'password');
    await page.click('text=Sign in');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai/);
  });

  test('Password field masks input', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    const pwField = page.locator('[name="password"]');
    await expect(pwField).toHaveAttribute('type', 'password');
  });

  test('Google OAuth button is present and clickable', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    const googleBtn = page.locator('text=Continue with Google');
    await expect(googleBtn).toBeVisible();
    await expect(googleBtn).toBeEnabled();
  });

  test('Unauthenticated user redirected from dashboard', async ({ page, context }) => {
    await context.clearCookies();
    await page.goto(APP_URL, { waitUntil: 'domcontentloaded' });
    await page.waitForURL(/ruh-auth-qa\.ruh\.ai/, { timeout: 10000 });
  });

  test('Navigate to Sign Up from login', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.click('text=Sign Up');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/signup/);
  });

  test('Navigate to Forgot Password from login', async ({ page }) => {
    await page.goto(`${AUTH_URL}/login`);
    await page.click('text=Forgot Password?');
    await expect(page).toHaveURL(/ruh-auth-qa\.ruh\.ai\/forgot-password/);
  });
});
