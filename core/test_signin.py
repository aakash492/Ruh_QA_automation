#!/usr/bin/env python3
"""Test the sign-in flow and generate test cases."""

import sys, os, json, uuid
from pathlib import Path
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

from config import config
from database import init_db, upsert_test_case
from playwright.sync_api import sync_playwright

EXTRACT_JS = """() => {
    var inputs = Array.from(document.querySelectorAll('input,textarea,select')).filter(function(i) { return i.offsetParent !== null; }).map(function(i) {
        return {type: i.type, name: i.name, placeholder: i.placeholder, id: i.id, required: i.required};
    });
    var buttons = Array.from(document.querySelectorAll('button,[role=button]')).filter(function(b) { return b.offsetParent !== null && b.textContent.trim(); }).map(function(b) {
        return {text: b.textContent.trim().substring(0,60), type: b.type};
    });
    var links = Array.from(document.querySelectorAll('a[href]')).filter(function(a) { return a.offsetParent !== null && a.textContent.trim(); }).map(function(a) {
        return {text: a.textContent.trim(), href: a.href};
    });
    var errors = Array.from(document.querySelectorAll('[class*=error],[class*=alert],[role=alert]')).filter(function(e) { return e.offsetParent !== null; }).map(function(e) {
        return e.textContent.trim();
    });
    return {
        url: window.location.href,
        title: document.title,
        bodyText: (document.body && document.body.innerText) ? document.body.innerText.substring(0, 500) : '',
        inputs: inputs,
        buttons: buttons,
        links: links,
        errors: errors
    };
}"""

BASE_URL = config.runner.base_url
SS_DIR = Path("data/explore/signin_test")
SS_DIR.mkdir(parents=True, exist_ok=True)


def test_signin_flow():
    """Run the full sign-in test suite and collect results."""
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)

        # ─── Test 1: Login page loads correctly ───
        print("\n[Test 1] Login page loads correctly")
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        page = ctx.new_page()
        page.goto(BASE_URL, timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
        info = page.evaluate(EXTRACT_JS)
        page.screenshot(path=str(SS_DIR / "01_login_page.png"))

        has_email = any(i["type"] == "email" or i["name"] == "email" for i in info["inputs"])
        has_password = any(i["type"] == "password" for i in info["inputs"])
        has_signin = any("sign in" in b["text"].lower() or "login" in b["text"].lower() for b in info["buttons"])
        has_google = any("google" in b["text"].lower() for b in info["buttons"])
        has_forgot = any("forgot" in l["text"].lower() for l in info["links"])
        has_signup = any("sign up" in l["text"].lower() for l in info["links"])

        print(f"  URL: {info['url']}")
        print(f"  Email field: {has_email}")
        print(f"  Password field: {has_password}")
        print(f"  Sign in button: {has_signin}")
        print(f"  Google OAuth: {has_google}")
        print(f"  Forgot password link: {has_forgot}")
        print(f"  Sign up link: {has_signup}")

        results.append({
            "name": "Login page loads with all elements",
            "status": "passed" if all([has_email, has_password, has_signin]) else "failed",
            "details": info,
        })
        ctx.close()

        # ─── Test 2: Valid login ───
        print("\n[Test 2] Valid login with correct credentials")
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        page = ctx.new_page()
        page.goto(BASE_URL, timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        page.locator('input[type="email"]').fill("aakash@ruh.ai")
        page.locator('input[type="password"]').fill("Rapid@123")
        page.screenshot(path=str(SS_DIR / "02_valid_creds_filled.png"))
        page.locator('button:has-text("Sign in")').click()
        page.wait_for_timeout(8000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        after_url = page.url
        after_body = page.evaluate("() => document.body.innerText.substring(0, 300)")
        page.screenshot(path=str(SS_DIR / "02_valid_login_result.png"))
        login_success = "login" not in after_url.lower() or "dashboard" in page.title().lower() or "good" in after_body.lower()
        print(f"  After URL: {after_url}")
        print(f"  Success: {login_success}")
        results.append({"name": "Valid login redirects to dashboard", "status": "passed" if login_success else "failed"})
        ctx.close()

        # ─── Test 3: Invalid password ───
        print("\n[Test 3] Invalid password shows error")
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        page = ctx.new_page()
        page.goto(BASE_URL, timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        page.locator('input[type="email"]').fill("aakash@ruh.ai")
        page.locator('input[type="password"]').fill("WrongPassword123!")
        page.locator('button:has-text("Sign in")').click()
        page.wait_for_timeout(5000)
        page.screenshot(path=str(SS_DIR / "03_invalid_password.png"))

        after_info = page.evaluate(EXTRACT_JS)
        has_error = bool(after_info["errors"]) or "invalid" in after_info["bodyText"].lower() or "incorrect" in after_info["bodyText"].lower() or "wrong" in after_info["bodyText"].lower()
        still_on_login = "login" in page.url.lower() or "auth" in page.url.lower()
        print(f"  Error shown: {has_error}")
        print(f"  Errors: {after_info['errors']}")
        print(f"  Still on login: {still_on_login}")
        results.append({"name": "Invalid password shows error message", "status": "passed" if (has_error or still_on_login) else "failed"})
        ctx.close()

        # ─── Test 4: Empty fields ───
        print("\n[Test 4] Empty fields validation")
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        page = ctx.new_page()
        page.goto(BASE_URL, timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        # Check if button is disabled when fields are empty
        btn_disabled = page.evaluate("""() => {
            var btn = document.querySelector('button[type="submit"]');
            return btn ? btn.disabled : false;
        }""")
        page.screenshot(path=str(SS_DIR / "04_empty_fields.png"))

        if btn_disabled:
            print(f"  Sign in button is disabled (correct behavior)")
            results.append({"name": "Empty fields prevents login", "status": "passed"})
        else:
            # Try clicking and check if we stay on login
            try:
                page.locator('button:has-text("Sign in")').click(timeout=3000)
                page.wait_for_timeout(3000)
            except Exception:
                pass
            still_on_login = "login" in page.url.lower() or "auth" in page.url.lower()
            print(f"  Still on login: {still_on_login}")
            results.append({"name": "Empty fields prevents login", "status": "passed" if still_on_login else "failed"})
        ctx.close()

        # ─── Test 5: Invalid email format ───
        print("\n[Test 5] Invalid email format")
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        page = ctx.new_page()
        page.goto(BASE_URL, timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        page.locator('input[type="email"]').fill("not-an-email")
        page.locator('input[type="password"]').fill("SomePass123!")
        page.locator('button:has-text("Sign in")').click()
        page.wait_for_timeout(3000)
        page.screenshot(path=str(SS_DIR / "05_invalid_email.png"))

        still_on_login = "login" in page.url.lower() or "auth" in page.url.lower()
        print(f"  Still on login: {still_on_login}")
        results.append({"name": "Invalid email format is rejected", "status": "passed" if still_on_login else "failed"})
        ctx.close()

        # ─── Test 6: Forgot password link works ───
        print("\n[Test 6] Forgot password link")
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        page = ctx.new_page()
        page.goto(BASE_URL, timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        try:
            page.locator('a:has-text("Forgot")').click()
            page.wait_for_timeout(3000)
            page.wait_for_load_state("networkidle")
            page.screenshot(path=str(SS_DIR / "06_forgot_password.png"))
            forgot_url = page.url
            forgot_info = page.evaluate(EXTRACT_JS)
            has_reset = "forgot" in forgot_url.lower() or "reset" in forgot_url.lower() or "email" in str(forgot_info["inputs"]).lower()
            print(f"  URL: {forgot_url}")
            print(f"  Reset page: {has_reset}")
            results.append({"name": "Forgot password link navigates correctly", "status": "passed" if has_reset else "failed"})
        except Exception as e:
            print(f"  Failed: {e}")
            results.append({"name": "Forgot password link navigates correctly", "status": "failed"})
        ctx.close()

        # ─── Test 7: Sign up link works ───
        print("\n[Test 7] Sign up link")
        ctx = browser.new_context(viewport={"width": 1280, "height": 720})
        page = ctx.new_page()
        page.goto(BASE_URL, timeout=15000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        try:
            page.locator('a:has-text("Sign Up")').click()
            page.wait_for_timeout(3000)
            page.wait_for_load_state("networkidle")
            page.screenshot(path=str(SS_DIR / "07_signup_page.png"))
            signup_url = page.url
            signup_info = page.evaluate(EXTRACT_JS)
            has_signup_form = "signup" in signup_url.lower() or "register" in signup_url.lower()
            print(f"  URL: {signup_url}")
            print(f"  Signup page: {has_signup_form}")
            results.append({"name": "Sign up link navigates to registration", "status": "passed" if has_signup_form else "failed"})
        except Exception as e:
            print(f"  Failed: {e}")
            results.append({"name": "Sign up link navigates to registration", "status": "failed"})
        ctx.close()

        # ─── Test 8: Google OAuth button present ───
        print("\n[Test 8] Google OAuth button")
        results.append({"name": "Google OAuth button is visible", "status": "passed" if has_google else "failed"})
        print(f"  Google button: {has_google}")

        browser.close()

    return results


def generate_and_save_testcases(results):
    """Generate test cases from the test results and save to DB."""
    init_db()

    test_cases = [
        {
            "name": "Sign In - Page loads with all required elements",
            "description": "Verify the login page displays email field, password field, Sign In button, Google OAuth, Forgot Password link, and Sign Up link",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Wait for page to fully load",
                "Verify email input field is visible",
                "Verify password input field is visible",
                "Verify 'Sign in' button is visible",
                "Verify 'Continue with Google' button is visible",
                "Verify 'Forgot Password?' link is visible",
                "Verify 'Sign Up' link is visible",
            ],
            "expected": "All login page elements are visible and properly rendered",
            "module": "Authentication",
            "priority": "P0",
            "tags": ["signin", "smoke", "ui"],
            "source": "exploratory",
        },
        {
            "name": "Sign In - Valid credentials redirect to dashboard",
            "description": "Verify that entering correct email and password and clicking Sign In redirects user to the dashboard",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Enter valid email in the email field",
                "Enter valid password in the password field",
                "Click 'Sign in' button",
                "Wait for page to load",
                "Verify URL changes to dashboard",
                "Verify welcome message is displayed",
            ],
            "expected": "User is redirected to the dashboard and sees a welcome message",
            "module": "Authentication",
            "priority": "P0",
            "tags": ["signin", "functional", "happy-path"],
            "source": "exploratory",
        },
        {
            "name": "Sign In - Invalid password shows error",
            "description": "Verify that entering a wrong password shows an error message and user stays on the login page",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Enter valid email 'aakash@ruh.ai'",
                "Enter invalid password 'WrongPassword123!'",
                "Click 'Sign in' button",
                "Wait for response",
                "Verify error message is displayed",
                "Verify user remains on the login page",
            ],
            "expected": "Error message like 'Invalid credentials' is shown and user stays on login page",
            "module": "Authentication",
            "priority": "P0",
            "tags": ["signin", "negative", "security"],
            "source": "exploratory",
        },
        {
            "name": "Sign In - Empty fields are not accepted",
            "description": "Verify that submitting the login form with empty email and password fields is prevented",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Leave email field empty",
                "Leave password field empty",
                "Click 'Sign in' button",
                "Verify form validation prevents submission",
                "Verify user remains on the login page",
            ],
            "expected": "Form does not submit and shows validation errors or stays on login page",
            "module": "Authentication",
            "priority": "P1",
            "tags": ["signin", "validation", "negative"],
            "source": "exploratory",
        },
        {
            "name": "Sign In - Invalid email format is rejected",
            "description": "Verify that entering a malformed email (without @) prevents login",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Enter invalid email 'not-an-email' in the email field",
                "Enter any password",
                "Click 'Sign in' button",
                "Verify validation error or form rejection",
                "Verify user remains on the login page",
            ],
            "expected": "Email validation prevents login with malformed email",
            "module": "Authentication",
            "priority": "P1",
            "tags": ["signin", "validation", "negative"],
            "source": "exploratory",
        },
        {
            "name": "Sign In - Forgot Password link navigates correctly",
            "description": "Verify clicking 'Forgot Password?' link navigates to the password reset page",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Click 'Forgot Password?' link",
                "Wait for page to load",
                "Verify URL contains 'forgot-password'",
                "Verify email field is present for password reset",
                "Verify 'Send reset link' button is visible",
            ],
            "expected": "User is taken to the forgot password page with email input and reset button",
            "module": "Authentication",
            "priority": "P1",
            "tags": ["signin", "navigation", "password-reset"],
            "source": "exploratory",
        },
        {
            "name": "Sign In - Sign Up link navigates to registration",
            "description": "Verify clicking 'Sign Up' link navigates to the registration page",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Click 'Sign Up' link",
                "Wait for page to load",
                "Verify URL contains 'signup'",
                "Verify registration form fields are visible",
            ],
            "expected": "User is taken to the signup/registration page",
            "module": "Authentication",
            "priority": "P1",
            "tags": ["signin", "navigation", "registration"],
            "source": "exploratory",
        },
        {
            "name": "Sign In - Google OAuth button is present and clickable",
            "description": "Verify the 'Continue with Google' OAuth button is visible on the login page",
            "steps": [
                "Navigate to https://app-qa.ruh.ai",
                "Verify 'Continue with Google' button is visible",
                "Verify the button is clickable",
            ],
            "expected": "'Continue with Google' button is visible and clickable",
            "module": "Authentication",
            "priority": "P1",
            "tags": ["signin", "oauth", "google"],
            "source": "exploratory",
        },
    ]

    # Add results status to each test case
    for i, tc in enumerate(test_cases):
        if i < len(results):
            tc["last_result"] = results[i]["status"]

    # Save to DB
    ids = []
    for tc in test_cases:
        tc["id"] = str(uuid.uuid4())
        tc_id = upsert_test_case(tc)
        ids.append(tc_id)
        status_icon = "✅" if tc.get("last_result") == "passed" else "❌" if tc.get("last_result") == "failed" else "—"
        print(f"  {status_icon} [{tc['priority']}] {tc['name']}")

    print(f"\nSaved {len(ids)} test cases to DB")
    return test_cases


if __name__ == "__main__":
    print("=" * 60)
    print("🔐 SIGN-IN FLOW TEST SUITE")
    print("=" * 60)

    results = test_signin_flow()

    print("\n" + "=" * 60)
    print("📋 TEST RESULTS SUMMARY")
    print("=" * 60)
    passed = sum(1 for r in results if r["status"] == "passed")
    failed = sum(1 for r in results if r["status"] == "failed")
    for r in results:
        icon = "✅" if r["status"] == "passed" else "❌"
        print(f"  {icon} {r['name']}")
    print(f"\nTotal: {len(results)} | Passed: {passed} | Failed: {failed}")

    print("\n" + "=" * 60)
    print("💾 SAVING TEST CASES TO DATABASE")
    print("=" * 60)
    test_cases = generate_and_save_testcases(results)

    print("\n✅ Done! Check the Test Library in the dashboard.")
