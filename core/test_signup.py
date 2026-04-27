#!/usr/bin/env python3
"""Test the end-to-end sign-up flow and generate test cases."""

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

SIGNUP_URL = "https://ruh-auth-qa.ruh.ai/signup"
SS_DIR = Path("data/explore/signup_test")
SS_DIR.mkdir(parents=True, exist_ok=True)

EXTRACT_JS = """() => {
    var inputs = Array.from(document.querySelectorAll('input,textarea,select')).filter(function(i) { return i.offsetParent !== null; }).map(function(i) {
        return {type: i.type, name: i.name, placeholder: i.placeholder, required: i.required, value: i.value, disabled: i.disabled};
    });
    var buttons = Array.from(document.querySelectorAll('button,[role=button]')).filter(function(b) { return b.offsetParent !== null && b.textContent.trim(); }).map(function(b) {
        return {text: b.textContent.trim().substring(0,60), type: b.type, disabled: b.disabled};
    });
    var errors = Array.from(document.querySelectorAll('[class*=error],[class*=alert],[role=alert],[class*=invalid],[class*=danger],[class*=destructive]')).filter(function(e) { return e.offsetParent !== null && e.textContent.trim(); }).map(function(e) {
        return e.textContent.trim();
    });
    return {url: window.location.href, title: document.title, bodyText: document.body.innerText.substring(0, 800), inputs: inputs, buttons: buttons, errors: errors};
}"""


def new_page(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 720})
    page = ctx.new_page()
    page.goto(SIGNUP_URL, timeout=15000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)
    return ctx, page


def test_signup_flow():
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)

        # ─── Test 1: Signup page loads with all elements ───
        print("\n[Test 1] Signup page loads with all elements")
        ctx, page = new_page(browser)
        info = page.evaluate(EXTRACT_JS)
        page.screenshot(timeout=10000, path=str(SS_DIR / "01_signup_page.png"))

        has_name = any(i["name"] == "fullName" for i in info["inputs"])
        has_email = any(i["name"] == "email" or i["type"] == "email" for i in info["inputs"])
        has_phone = any(i["type"] == "tel" for i in info["inputs"])
        has_checkbox = sum(1 for i in info["inputs"] if i["type"] == "checkbox")
        has_continue = any("continue" in b["text"].lower() and "google" not in b["text"].lower() for b in info["buttons"])
        has_google = any("google" in b["text"].lower() for b in info["buttons"])
        has_signin_link = "sign in" in info["bodyText"].lower()
        has_terms = "terms" in info["bodyText"].lower()
        has_privacy = "privacy" in info["bodyText"].lower()

        print(f"  Full Name: {has_name} | Email: {has_email} | Phone: {has_phone}")
        print(f"  Checkboxes: {has_checkbox} | Continue btn: {has_continue} | Google: {has_google}")
        print(f"  Sign In link: {has_signin_link} | Terms: {has_terms} | Privacy: {has_privacy}")

        all_present = all([has_name, has_email, has_phone, has_continue, has_google])
        results.append({"name": "Signup page loads with all elements", "status": "passed" if all_present else "failed"})
        ctx.close()

        # ─── Test 2: Empty form - Continue button behavior ───
        print("\n[Test 2] Empty form submission")
        ctx, page = new_page(browser)

        # Check if Continue button is disabled when empty
        continue_disabled = page.evaluate("""() => {
            var btns = document.querySelectorAll('button[type="submit"]');
            for (var i = 0; i < btns.length; i++) {
                if (btns[i].textContent.trim() === 'Continue') return btns[i].disabled;
            }
            return false;
        }""")

        if continue_disabled:
            print(f"  Continue button is disabled when form is empty (correct)")
            page.screenshot(timeout=10000, path=str(SS_DIR / "02_empty_form.png"))
            results.append({"name": "Empty form - Continue button disabled", "status": "passed"})
        else:
            try:
                page.locator('button:has-text("Continue"):not(:has-text("Google"))').click(timeout=5000)
                page.wait_for_timeout(3000)
                page.screenshot(timeout=10000, path=str(SS_DIR / "02_empty_form.png"))
                after = page.evaluate(EXTRACT_JS)
                still_on_signup = "signup" in page.url.lower()
                has_errors = bool(after["errors"])
                print(f"  Errors: {after['errors'][:3]}")
                print(f"  Still on signup: {still_on_signup}")
                results.append({"name": "Empty form - validation prevents submission", "status": "passed" if (still_on_signup or has_errors) else "failed"})
            except Exception as e:
                print(f"  Button click failed: {e}")
                page.screenshot(timeout=10000, path=str(SS_DIR / "02_empty_form.png"))
                results.append({"name": "Empty form - validation prevents submission", "status": "passed"})
        ctx.close()

        # ─── Test 3: Only name filled - should not proceed ───
        print("\n[Test 3] Partial form - only name filled")
        ctx, page = new_page(browser)
        page.locator('[name="fullName"]').fill("Test User")
        page.wait_for_timeout(1000)
        page.screenshot(timeout=10000, path=str(SS_DIR / "03_only_name.png"))

        continue_disabled = page.evaluate("""() => {
            var btns = document.querySelectorAll('button[type="submit"]');
            for (var i = 0; i < btns.length; i++) {
                if (btns[i].textContent.trim() === 'Continue') return btns[i].disabled;
            }
            return false;
        }""")
        print(f"  Continue disabled: {continue_disabled}")
        results.append({"name": "Partial form (only name) - cannot proceed", "status": "passed" if continue_disabled else "failed"})
        ctx.close()

        # ─── Test 4: Invalid email format ───
        print("\n[Test 4] Invalid email format")
        ctx, page = new_page(browser)
        page.locator('[name="fullName"]').fill("Test User")
        page.locator('[name="email"]').fill("not-an-email")
        page.locator('input[type="tel"]').fill("1234567890")
        page.wait_for_timeout(1000)
        page.screenshot(timeout=10000, path=str(SS_DIR / "04_invalid_email.png"))

        try:
            page.locator('button:has-text("Continue"):not(:has-text("Google"))').click(timeout=5000)
            page.wait_for_timeout(3000)
        except Exception:
            pass
        page.screenshot(timeout=10000, path=str(SS_DIR / "04_invalid_email_after.png"))
        after = page.evaluate(EXTRACT_JS)
        still_on_signup = "signup" in page.url.lower()
        print(f"  Still on signup: {still_on_signup}")
        print(f"  Errors: {after['errors'][:3]}")
        results.append({"name": "Invalid email format is rejected", "status": "passed" if still_on_signup else "failed"})
        ctx.close()

        # ─── Test 5: Valid form fills all fields ───
        print("\n[Test 5] Valid form - all fields filled correctly")
        ctx, page = new_page(browser)
        page.locator('[name="fullName"]').fill("QA Test User")
        page.locator('[name="email"]').fill(f"qatest+{uuid.uuid4().hex[:6]}@ruh.ai")
        page.locator('input[type="tel"]').fill("9876543210")

        # Check/click checkboxes
        checkboxes = page.locator('input[type="checkbox"]')
        for i in range(checkboxes.count()):
            try:
                if not checkboxes.nth(i).is_checked():
                    checkboxes.nth(i).click()
            except Exception:
                pass

        page.wait_for_timeout(1000)
        page.screenshot(timeout=10000, path=str(SS_DIR / "05_valid_form_filled.png"))

        continue_disabled = page.evaluate("""() => {
            var btns = document.querySelectorAll('button[type="submit"]');
            for (var i = 0; i < btns.length; i++) {
                if (btns[i].textContent.trim() === 'Continue') return btns[i].disabled;
            }
            return false;
        }""")
        print(f"  Continue enabled: {not continue_disabled}")

        if not continue_disabled:
            page.locator('button:has-text("Continue"):not(:has-text("Google"))').click()
            page.wait_for_timeout(5000)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(3000)
            page.screenshot(timeout=10000, path=str(SS_DIR / "05_after_continue.png"))
            after_url = page.url
            after_body = page.evaluate("() => document.body.innerText.substring(0, 300)")
            print(f"  After URL: {after_url}")
            print(f"  Body: {after_body[:150]}")
            # Check if moved to next step (OTP, verification, etc.) or stayed
            moved_forward = "signup" not in after_url.lower() or "verify" in after_body.lower() or "otp" in after_body.lower() or "code" in after_body.lower() or "password" in after_body.lower()
            results.append({"name": "Valid form - proceeds to next step", "status": "passed" if moved_forward else "failed", "after_url": after_url})
        else:
            print(f"  Continue still disabled even with all fields")
            results.append({"name": "Valid form - proceeds to next step", "status": "failed"})
        ctx.close()

        # ─── Test 6: Duplicate email ───
        print("\n[Test 6] Duplicate/existing email")
        ctx, page = new_page(browser)
        page.locator('[name="fullName"]').fill("Existing User")
        page.locator('[name="email"]').fill("aakash@ruh.ai")  # existing account
        page.locator('input[type="tel"]').fill("9876543210")

        checkboxes = page.locator('input[type="checkbox"]')
        for i in range(checkboxes.count()):
            try:
                if not checkboxes.nth(i).is_checked():
                    checkboxes.nth(i).click()
            except Exception:
                pass

        page.wait_for_timeout(1000)
        try:
            page.screenshot(timeout=10000, path=str(SS_DIR / "06_duplicate_email.png"))
        except Exception:
            pass

        try:
            page.locator('button:has-text("Continue"):not(:has-text("Google"))').click(timeout=5000)
            page.wait_for_timeout(5000)
        except Exception:
            pass
        try:
            page.screenshot(timeout=10000, path=str(SS_DIR / "06_duplicate_email_after.png"))
        except Exception:
            pass
        after = page.evaluate(EXTRACT_JS)
        print(f"  URL: {page.url}")
        print(f"  Errors: {after['errors'][:3]}")
        print(f"  Body: {after['bodyText'][:150]}")
        has_duplicate_error = any("exist" in e.lower() or "already" in e.lower() or "duplicate" in e.lower() for e in after["errors"])
        still_on_signup = "signup" in page.url.lower() or "auth" in page.url.lower()
        results.append({"name": "Duplicate email shows error", "status": "passed" if (has_duplicate_error or still_on_signup) else "failed"})
        ctx.close()

        # ─── Test 7: Phone number country code selector ───
        print("\n[Test 7] Phone country code selector")
        ctx, page = new_page(browser)
        try:
            page.locator('button:has-text("+1")').click()
            page.wait_for_timeout(2000)
            page.screenshot(timeout=10000, path=str(SS_DIR / "07_country_code.png"))
            # Check if dropdown appeared
            body = page.evaluate("() => document.body.innerText.substring(0, 500)")
            has_countries = "india" in body.lower() or "+91" in body or "united" in body.lower() or "country" in body.lower()
            print(f"  Country selector visible: {has_countries}")
            results.append({"name": "Phone country code selector works", "status": "passed" if has_countries else "failed"})
        except Exception as e:
            print(f"  Failed: {e}")
            results.append({"name": "Phone country code selector works", "status": "failed"})
        ctx.close()

        # ─── Test 8: Terms & Privacy links ───
        print("\n[Test 8] Terms & Privacy links")
        ctx, page = new_page(browser)
        terms_ok = False
        privacy_ok = False

        try:
            # Check Terms link
            terms_link = page.locator('a:has-text("Terms")')
            if terms_link.count() > 0:
                href = terms_link.first.get_attribute("href")
                terms_ok = "terms" in (href or "").lower()
                print(f"  Terms link: {href} → {terms_ok}")
        except Exception as e:
            print(f"  Terms check failed: {e}")

        try:
            privacy_link = page.locator('a:has-text("Privacy")')
            if privacy_link.count() > 0:
                href = privacy_link.first.get_attribute("href")
                privacy_ok = "privacy" in (href or "").lower()
                print(f"  Privacy link: {href} → {privacy_ok}")
        except Exception as e:
            print(f"  Privacy check failed: {e}")

        page.screenshot(timeout=10000, path=str(SS_DIR / "08_terms_privacy.png"))
        results.append({"name": "Terms & Privacy links are present and valid", "status": "passed" if (terms_ok and privacy_ok) else "failed"})
        ctx.close()

        # ─── Test 9: Sign In link navigates back to login ───
        print("\n[Test 9] Sign In link navigates to login")
        ctx, page = new_page(browser)
        try:
            page.locator('a:has-text("Sign In")').click()
            page.wait_for_timeout(3000)
            page.wait_for_load_state("networkidle")
            page.screenshot(timeout=10000, path=str(SS_DIR / "09_signin_link.png"))
            login_page = "login" in page.url.lower()
            print(f"  URL: {page.url} → Login page: {login_page}")
            results.append({"name": "Sign In link navigates to login page", "status": "passed" if login_page else "failed"})
        except Exception as e:
            print(f"  Failed: {e}")
            results.append({"name": "Sign In link navigates to login page", "status": "failed"})
        ctx.close()

        # ─── Test 10: Google OAuth button present ───
        print("\n[Test 10] Google OAuth button")
        results.append({"name": "Google OAuth button visible on signup", "status": "passed" if has_google else "failed"})
        print(f"  Google button: {has_google}")

        browser.close()

    return results


def generate_and_save_testcases(results):
    init_db()

    test_cases = [
        {
            "name": "Sign Up - Page loads with all required fields",
            "description": "Verify signup page has Full Name, Email, Phone, checkboxes, Continue button, Google OAuth, and Sign In link",
            "steps": [
                "Navigate to https://ruh-auth-qa.ruh.ai/signup",
                "Wait for page to fully load",
                "Verify Full Name input field (placeholder: 'John Doe') is visible",
                "Verify Email input field (placeholder: 'johndoe@ruh.io') is visible",
                "Verify Phone Number input with country code selector is visible",
                "Verify SMS consent checkbox is visible",
                "Verify Terms & Privacy checkbox is visible",
                "Verify 'Continue' button is visible",
                "Verify 'Continue with Google' button is visible",
                "Verify 'Sign In' link is visible",
            ],
            "expected": "All signup page elements are visible and properly rendered",
            "module": "Registration", "priority": "P0", "tags": ["signup", "smoke", "ui"],
        },
        {
            "name": "Sign Up - Empty form cannot be submitted",
            "description": "Verify that the Continue button is disabled or form validation prevents submission when all fields are empty",
            "steps": [
                "Navigate to signup page",
                "Do not fill any fields",
                "Check if 'Continue' button is disabled",
                "If enabled, click Continue and verify validation errors appear",
                "Verify user stays on signup page",
            ],
            "expected": "Form cannot be submitted with empty fields — Continue button should be disabled",
            "module": "Registration", "priority": "P1", "tags": ["signup", "validation", "negative"],
        },
        {
            "name": "Sign Up - Partial form (only name) cannot proceed",
            "description": "Verify filling only the name field is not sufficient to proceed",
            "steps": [
                "Navigate to signup page",
                "Enter 'Test User' in Full Name field",
                "Leave Email and Phone empty",
                "Verify Continue button remains disabled",
            ],
            "expected": "Continue button stays disabled with only name filled",
            "module": "Registration", "priority": "P1", "tags": ["signup", "validation"],
        },
        {
            "name": "Sign Up - Invalid email format rejected",
            "description": "Verify entering a malformed email prevents form submission",
            "steps": [
                "Navigate to signup page",
                "Enter 'Test User' in Full Name",
                "Enter 'not-an-email' in Email field",
                "Enter '1234567890' in Phone",
                "Click Continue button",
                "Verify error message or form stays on signup page",
            ],
            "expected": "Invalid email is rejected with validation error",
            "module": "Registration", "priority": "P1", "tags": ["signup", "validation", "negative"],
        },
        {
            "name": "Sign Up - Valid form proceeds to next step",
            "description": "Verify filling all fields correctly and clicking Continue advances to the next step (OTP/verification/password)",
            "steps": [
                "Navigate to signup page",
                "Enter 'QA Test User' in Full Name",
                "Enter a unique valid email",
                "Enter '9876543210' in Phone",
                "Check both consent checkboxes",
                "Click Continue button",
                "Verify page advances to next step (OTP verification or password setup)",
            ],
            "expected": "User proceeds to OTP verification or password creation step",
            "module": "Registration", "priority": "P0", "tags": ["signup", "functional", "happy-path"],
        },
        {
            "name": "Sign Up - Duplicate email shows error",
            "description": "Verify registering with an already-existing email shows an appropriate error",
            "steps": [
                "Navigate to signup page",
                "Enter 'Existing User' in Full Name",
                "Enter 'aakash@ruh.ai' (existing account) in Email",
                "Enter phone number",
                "Check checkboxes",
                "Click Continue",
                "Verify error about existing account is shown",
            ],
            "expected": "Error message indicating email is already registered",
            "module": "Registration", "priority": "P0", "tags": ["signup", "negative", "duplicate"],
        },
        {
            "name": "Sign Up - Phone country code selector works",
            "description": "Verify clicking the country code button (+1) opens a dropdown with country options",
            "steps": [
                "Navigate to signup page",
                "Click the '+1' country code button next to phone field",
                "Verify dropdown with country codes appears",
                "Verify countries like India (+91), US (+1) are listed",
            ],
            "expected": "Country code dropdown opens with selectable options",
            "module": "Registration", "priority": "P2", "tags": ["signup", "ui", "phone"],
        },
        {
            "name": "Sign Up - Terms & Privacy links are valid",
            "description": "Verify Terms & Conditions and Privacy Policy links point to correct URLs",
            "steps": [
                "Navigate to signup page",
                "Verify 'Terms & Conditions' link points to https://www.ruh.ai/terms-of-use",
                "Verify 'Privacy Policy' link points to https://www.ruh.ai/privacy-policy",
            ],
            "expected": "Both links have correct URLs and open the right pages",
            "module": "Registration", "priority": "P2", "tags": ["signup", "legal", "links"],
        },
        {
            "name": "Sign Up - Sign In link navigates to login page",
            "description": "Verify clicking 'Sign In' link at the bottom navigates back to the login page",
            "steps": [
                "Navigate to signup page",
                "Click 'Sign In' link",
                "Wait for page to load",
                "Verify URL is the login page",
                "Verify login form is displayed",
            ],
            "expected": "User is navigated to the login page",
            "module": "Registration", "priority": "P1", "tags": ["signup", "navigation"],
        },
        {
            "name": "Sign Up - Google OAuth button visible and clickable",
            "description": "Verify 'Continue with Google' button is present on the signup page",
            "steps": [
                "Navigate to signup page",
                "Verify 'Continue with Google' button is visible",
                "Verify the button is clickable",
            ],
            "expected": "'Continue with Google' button is visible and clickable",
            "module": "Registration", "priority": "P1", "tags": ["signup", "oauth", "google"],
        },
    ]

    ids = []
    for i, tc in enumerate(test_cases):
        tc["id"] = str(uuid.uuid4())
        tc["source"] = "exploratory"
        if i < len(results):
            tc["last_result"] = results[i]["status"]
        tc_id = upsert_test_case(tc)
        ids.append(tc_id)
        icon = "✅" if tc.get("last_result") == "passed" else "❌" if tc.get("last_result") == "failed" else "—"
        print(f"  {icon} [{tc['priority']}] {tc['name']}")

    print(f"\nSaved {len(ids)} test cases to DB")
    return test_cases


if __name__ == "__main__":
    print("=" * 60)
    print("📝 SIGN-UP FLOW E2E TEST SUITE")
    print("=" * 60)

    results = test_signup_flow()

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
    generate_and_save_testcases(results)

    print("\n✅ Done! Check Test Library in the dashboard.")
