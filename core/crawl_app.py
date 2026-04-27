#!/usr/bin/env python3
"""
crawl_app.py — Full authenticated crawl of the target application.
Logs in, visits every discoverable page, extracts elements + selectors, takes screenshots.
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

from config import config
from playwright.sync_api import sync_playwright

EXTRACT_JS = """() => {
    function sel(el) {
        if (el.id) return '#' + el.id;
        if (el.name) return '[name="' + el.name + '"]';
        if (el.getAttribute('data-testid')) return '[data-testid="' + el.getAttribute('data-testid') + '"]';
        if (el.getAttribute('aria-label')) return '[aria-label="' + el.getAttribute('aria-label') + '"]';
        if (el.placeholder) return '[placeholder="' + el.placeholder + '"]';
        return null;
    }
    function btnSel(el) {
        var t = el.textContent.trim();
        if (el.id) return '#' + el.id;
        if (el.getAttribute('data-testid')) return '[data-testid="' + el.getAttribute('data-testid') + '"]';
        if (t && t.length < 40 && !t.includes('\\n')) return 'text=' + t;
        return null;
    }
    return {
        url: window.location.href,
        title: document.title,
        headings: Array.from(document.querySelectorAll('h1,h2,h3')).map(function(h) { return h.textContent.trim(); }).slice(0,10),
        inputs: Array.from(document.querySelectorAll('input,textarea,select')).filter(function(i) { return i.offsetParent !== null; }).map(function(i) {
            return {
                type: i.type || i.tagName.toLowerCase(), name: i.name, placeholder: i.placeholder,
                selector: sel(i), ariaLabel: i.getAttribute('aria-label') || ''
            };
        }).slice(0,20),
        buttons: Array.from(document.querySelectorAll('button,[role=button]')).filter(function(b) { return b.offsetParent !== null && b.textContent.trim(); }).map(function(b) {
            return { text: b.textContent.trim().substring(0,60), selector: btnSel(b) };
        }).slice(0,20),
        links: Array.from(document.querySelectorAll('a[href]')).filter(function(a) { return a.offsetParent !== null && a.textContent.trim(); }).map(function(a) {
            return { text: a.textContent.trim().substring(0,60), href: a.href };
        }).slice(0,20),
        bodyText: (document.body && document.body.innerText) ? document.body.innerText.substring(0, 1000) : '',
        hasNav: !!document.querySelector('nav, [role=navigation]'),
        hasTable: !!document.querySelector('table, [role=grid]'),
        hasSidebar: !!document.querySelector('aside, .sidebar, [class*=sidebar]'),
        hasModal: !!document.querySelector('[role=dialog], .modal, [class*=modal]'),
        forms: document.querySelectorAll('form').length
    };
}"""


def login(page, base_url, email, password):
    """Login to the app and return True if successful."""
    page.goto(base_url, timeout=20000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    page.locator('input[type="email"]').fill(email)
    page.locator('input[type="password"]').fill(password)
    page.locator('button:has-text("Sign in")').click()
    page.wait_for_timeout(10000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(3000)

    url = page.url
    title = page.title()
    print(f"  After login: {url} — {title}")
    return "login" not in url.lower() or "dashboard" in title.lower()


def extract_page(page, label, path, screenshots_dir):
    """Extract all interactive elements from current page."""
    try:
        info = page.evaluate(EXTRACT_JS)
        info["label"] = label
        info["path"] = path

        safe_name = label.lower().replace(" ", "_").replace("/", "_")
        screenshot_path = str(screenshots_dir / f"{safe_name}.png")
        page.screenshot(path=screenshot_path, full_page=True)
        info["screenshot"] = screenshot_path

        n = len(info["inputs"]) + len(info["buttons"])
        print(f"  {label:25s} {path:25s} → {info['title']:35s} | {len(info['inputs'])} inputs, {len(info['buttons'])} buttons")
        return info
    except Exception as e:
        print(f"  {label:25s} → ERROR: {e}")
        return None


def discover_menu_items(page):
    """Click user profile button and discover menu items."""
    items = []
    try:
        profile_btn = page.locator('button:has-text("Aakash")').first
        if profile_btn.is_visible():
            profile_btn.click()
            page.wait_for_timeout(2000)
            items = page.evaluate("""() => {
                var els = document.querySelectorAll('[role=menuitem], [role=menu] button, [class*=dropdown] a, [class*=dropdown] button, [class*=popover] button, [class*=popover] a');
                return Array.from(els).filter(function(el) { return el.offsetParent !== null; }).map(function(el) {
                    return {text: el.textContent.trim(), href: el.href || ''};
                }).slice(0, 15);
            }""")
            # Close menu
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
    except Exception as e:
        print(f"  Menu discovery error: {e}")
    return items


def discover_sidebar_nav(page):
    """Click through sidebar buttons and discover navigable sections."""
    sections = []
    try:
        btns = page.evaluate("""() => {
            var sidebar = document.querySelector('aside, nav, [class*=sidebar], [class*=side]');
            if (!sidebar) sidebar = document;
            var buttons = sidebar.querySelectorAll('button, a');
            return Array.from(buttons).filter(function(b) { return b.offsetParent !== null && b.textContent.trim(); }).map(function(b) {
                return b.textContent.trim().substring(0,40);
            }).slice(0, 20);
        }""")
        sections = btns
    except Exception:
        pass
    return sections


def full_crawl(base_url, email, password):
    """Perform full authenticated crawl of the application."""
    screenshots_dir = Path("data/explore")
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    all_pages = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 720})
        page = context.new_page()

        # Step 1: Login
        print("[Crawl] Logging in...")
        if not login(page, base_url, email, password):
            print("[Crawl] Login may have failed, continuing anyway...")

        # Step 2: Discover sidebar navigation
        print("\n[Crawl] Discovering sidebar navigation...")
        sidebar_items = discover_sidebar_nav(page)
        print(f"  Found sidebar items: {sidebar_items}")

        # Step 3: Discover user menu
        print("\n[Crawl] Discovering user menu...")
        menu_items = discover_menu_items(page)
        print(f"  Menu items: {[m['text'] for m in menu_items]}")

        # Step 4: Visit all known pages via URL
        print("\n[Crawl] Visiting all app sections...")
        pages_to_visit = [
            ("/", "Dashboard / New Chat"),
            ("/chat-history", "Chat History"),
            ("/employees", "Employees"),
            ("/settings", "Settings"),
            ("/profile", "Profile"),
            ("/store", "Store"),
            ("/knowledge", "Knowledge Base"),
            ("/tools", "Tools / Connect"),
            ("/integrations", "Integrations"),
            ("/analytics", "Analytics"),
            ("/billing", "Billing"),
            ("/workflow", "Workflow"),
            ("/history", "History"),
        ]

        for path, label in pages_to_visit:
            try:
                page.goto(f"{base_url}{path}", timeout=15000)
                page.wait_for_timeout(3000)
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass
                page.wait_for_timeout(2000)

                info = extract_page(page, label, path, screenshots_dir)
                if info:
                    all_pages.append(info)
            except Exception as e:
                print(f"  {label:25s} → NAVIGATION ERROR: {e}")

        # Step 5: Click sidebar buttons to discover pages that don't have URLs
        print("\n[Crawl] Clicking sidebar buttons to find hidden sections...")
        page.goto(base_url, timeout=15000)
        page.wait_for_timeout(5000)

        button_labels = ["Chats", "Employees", "Connect Tools", "Add Knowledge", "Store", "Workflow"]
        for btn_text in button_labels:
            try:
                btn = page.locator(f'button:has-text("{btn_text}")').first
                if btn.is_visible():
                    btn.click()
                    page.wait_for_timeout(4000)
                    try:
                        page.wait_for_load_state("networkidle", timeout=5000)
                    except Exception:
                        pass
                    page.wait_for_timeout(1000)

                    current_url = page.url
                    # Only extract if we haven't already visited this URL
                    already = any(pg.get("url") == current_url for pg in all_pages)
                    if not already:
                        info = extract_page(page, f"Button: {btn_text}", current_url.replace(base_url, ""), screenshots_dir)
                        if info:
                            all_pages.append(info)
                    else:
                        print(f"  Button: {btn_text:20s} → already visited {current_url}")
            except Exception as e:
                print(f"  Button: {btn_text} → ERROR: {e}")

        # Step 6: Discover profile/account menu pages
        print("\n[Crawl] Exploring user menu pages...")
        for item in menu_items:
            if item["text"] in ("Logout",):
                continue
            try:
                # Re-open menu
                page.goto(base_url, timeout=15000)
                page.wait_for_timeout(5000)
                profile_btn = page.locator('button:has-text("Aakash")').first
                if profile_btn.is_visible():
                    profile_btn.click()
                    page.wait_for_timeout(1500)

                    menu_btn = page.locator(f'button:has-text("{item["text"]}")').first
                    if not menu_btn.is_visible():
                        menu_btn = page.locator(f'text={item["text"]}').first
                    if menu_btn.is_visible():
                        menu_btn.click()
                        page.wait_for_timeout(4000)
                        try:
                            page.wait_for_load_state("networkidle", timeout=5000)
                        except Exception:
                            pass
                        page.wait_for_timeout(1000)

                        current_url = page.url
                        already = any(pg.get("url") == current_url for pg in all_pages)
                        if not already:
                            info = extract_page(page, f"Menu: {item['text']}", current_url.replace(base_url, ""), screenshots_dir)
                            if info:
                                all_pages.append(info)
                        else:
                            print(f"  Menu: {item['text']:20s} → already visited")
            except Exception as e:
                print(f"  Menu: {item['text']} → ERROR: {e}")

        # Step 7: Try clicking on an employee to discover employee detail page
        print("\n[Crawl] Exploring employee detail page...")
        try:
            page.goto(f"{base_url}/employees", timeout=15000)
            page.wait_for_timeout(5000)
            # Click first employee card/row
            employee_els = page.evaluate("""() => {
                var cards = document.querySelectorAll('[class*=card], [class*=employee], [class*=agent], tr, li');
                return Array.from(cards).filter(function(c) {
                    return c.offsetParent !== null && c.textContent.includes('Rohan') || c.textContent.includes('sarah') || c.textContent.includes('jarvish');
                }).map(function(c) { return c.textContent.trim().substring(0,60); }).slice(0,5);
            }""")
            print(f"  Found employee elements: {employee_els}")

            # Try clicking the first employee-like clickable
            clickable = page.locator('text=Rohan').first
            if clickable.is_visible():
                clickable.click()
                page.wait_for_timeout(4000)
                try:
                    page.wait_for_load_state("networkidle", timeout=5000)
                except Exception:
                    pass
                info = extract_page(page, "Employee Detail", page.url.replace(base_url, ""), screenshots_dir)
                if info:
                    all_pages.append(info)
        except Exception as e:
            print(f"  Employee detail error: {e}")

        context.close()
        browser.close()

    # Save results
    output_path = "data/explore/full_crawl.json"
    with open(output_path, "w") as f:
        json.dump(all_pages, f, indent=2)
    print(f"\n[Crawl] Saved {len(all_pages)} pages to {output_path}")

    # Summary
    print(f"\n{'='*60}")
    print(f"CRAWL SUMMARY: {len(all_pages)} unique pages discovered")
    print(f"{'='*60}")
    total_inputs = sum(len(pg.get("inputs", [])) for pg in all_pages)
    total_buttons = sum(len(pg.get("buttons", [])) for pg in all_pages)
    for pg in all_pages:
        print(f"  {pg.get('label','?'):30s} | {len(pg.get('inputs',[]))} inputs, {len(pg.get('buttons',[]))} buttons")
    print(f"\nTotal: {total_inputs} inputs, {total_buttons} buttons across {len(all_pages)} pages")

    return all_pages


if __name__ == "__main__":
    full_crawl(config.runner.base_url, "aakash@ruh.ai", "Rapid@123")
