import { test as setup, expect } from '@playwright/test';
import path from 'path';

const AUTH_URL = process.env.APP_AUTH_URL || 'https://ruh-auth-qa.ruh.ai';
const LOGIN_EMAIL = process.env.APP_LOGIN_EMAIL || 'qa-test@ruh.io';
const LOGIN_PASSWORD = process.env.APP_LOGIN_PASSWORD || 'ValidPass@123';
const AUTH_FILE = path.join(__dirname, '..', '.auth', 'user.json');

setup('authenticate', async ({ page }) => {
  setup.setTimeout(120000);
  await page.goto(`${AUTH_URL}/login`, { waitUntil: 'domcontentloaded' });

  const emailInput = page.getByRole('textbox', { name: /email/i }).first();
  const pwdInput = page.locator('input[type="password"]').first();
  const signInBtn = page.getByRole('button', { name: /^sign in$/i }).first();

  await emailInput.waitFor({ state: 'visible', timeout: 15000 });
  // pressSequentially mimics real typing so React's controlled-input onChange fires
  // (plain fill() leaves the button disabled on this Next.js form).
  await emailInput.click();
  await emailInput.pressSequentially(LOGIN_EMAIL, { delay: 20 });
  await pwdInput.click();
  await pwdInput.pressSequentially(LOGIN_PASSWORD, { delay: 20 });
  await page.keyboard.press('Tab');

  await expect(signInBtn).toBeEnabled({ timeout: 15000 });
  await signInBtn.click();

  // Wait for the URL to move off /login (app may land on /onboarding or app-qa directly).
  await page.waitForURL(url => !/\/login(\?|$)/.test(url.toString()), {
    timeout: 60000,
    waitUntil: 'domcontentloaded',
  });
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.waitForTimeout(2000);
  await page.context().storageState({ path: AUTH_FILE });
});
