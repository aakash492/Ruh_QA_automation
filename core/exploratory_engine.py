"""
exploratory_engine.py — Autonomous QA Intelligence Agent
Exploratory Testing Engine: discovers and generates test cases autonomously
by crawling a live URL — no pre-existing tests required.

Supports SPA (Single Page App) detection, deep element extraction,
screenshot-based analysis, and AI-powered test case generation.
"""

import base64
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import config
from database import upsert_test_case


class ExploratoryEngine:
    """
    Autonomously explores a web application and generates test cases by:
    1. Crawling visible pages/routes (SPA-aware with networkidle waits)
    2. Taking screenshots and extracting interactive elements with selectors
    3. Using AI to analyze the app and generate executable test cases
    4. Writing test cases with real CSS/text selectors to the database
    """

    # Common routes to probe on any web app
    COMMON_ROUTES = [
        "/", "/login", "/register", "/signup", "/dashboard",
        "/profile", "/settings", "/account", "/products", "/cart",
        "/checkout", "/orders", "/search", "/about", "/contact",
        "/forgot-password", "/reset-password", "/pricing", "/help",
    ]

    # Common UI patterns → test scenarios
    ELEMENT_TEST_PATTERNS = {
        "login_form": [
            ("Valid login",           "Login with correct email and password",                   "P0"),
            ("Invalid password",      "Login with correct email but wrong password",             "P0"),
            ("Empty fields",          "Submit login form with empty email and password",          "P1"),
            ("Invalid email format",  "Enter malformed email in login field",                    "P1"),
            ("SQL injection",         "Enter SQL injection string in email field",               "P1"),
            ("Lockout",               "Attempt login 5+ times with wrong password",              "P1"),
        ],
        "signup_form": [
            ("Valid registration",    "Register with all required fields filled correctly",       "P0"),
            ("Duplicate email",       "Register with an already-registered email",               "P0"),
            ("Password mismatch",     "Enter non-matching passwords in confirm field",           "P1"),
            ("Weak password",         "Enter a password below minimum strength requirements",    "P1"),
            ("Missing required field","Submit registration form with one required field empty",  "P1"),
        ],
        "search": [
            ("Valid keyword search",  "Search for an existing item by exact name",              "P1"),
            ("Partial match",         "Search using a partial keyword",                          "P1"),
            ("No results",            "Search for a term with no matching results",             "P2"),
            ("Special characters",    "Search with special characters or emojis",               "P2"),
            ("Empty search",          "Submit search with empty query",                          "P2"),
        ],
        "cart": [
            ("Add to cart",           "Add a product to the shopping cart",                     "P0"),
            ("Update quantity",       "Change item quantity in cart",                            "P1"),
            ("Remove item",           "Remove a product from the cart",                          "P1"),
            ("Empty cart",            "View cart when no items have been added",                "P2"),
            ("Cart persistence",      "Add item to cart, navigate away, return to cart",        "P2"),
        ],
        "checkout": [
            ("Complete checkout",     "Complete full checkout with valid card details",          "P0"),
            ("Invalid card",          "Enter an invalid credit card number",                    "P0"),
            ("Expired card",          "Enter an expired card date",                              "P1"),
            ("Missing address",       "Proceed to payment without entering shipping address",    "P1"),
        ],
        "profile": [
            ("Update name",           "Change first and last name in profile settings",         "P2"),
            ("Upload avatar",         "Upload a profile picture (JPG/PNG)",                     "P2"),
            ("Change password",       "Change account password from profile settings",          "P1"),
            ("Delete account",        "Initiate account deletion flow",                          "P1"),
        ],
    }

    # Known app routes to visit after login
    APP_ROUTES = [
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
        ("/notifications", "Notifications"),
        ("/admin-settings", "Admin Settings"),
        ("/user-settings", "User Settings"),
    ]

    # JS to extract all interactive elements from a page (ES5 for compat)
    EXTRACT_JS = """() => {
        function sel(el) {
            if (el.id && el.id.indexOf('r') !== 1) return '#' + el.id;
            if (el.name) return '[name="' + el.name + '"]';
            if (el.getAttribute('data-testid')) return '[data-testid="' + el.getAttribute('data-testid') + '"]';
            if (el.getAttribute('aria-label')) return '[aria-label="' + el.getAttribute('aria-label') + '"]';
            if (el.placeholder) return '[placeholder="' + el.placeholder + '"]';
            if (el.type && el.type !== 'text') return 'input[type="' + el.type + '"]';
            return null;
        }
        function btnSel(el) {
            var t = el.textContent.trim();
            if (el.id && el.id.indexOf('r') !== 1) return '#' + el.id;
            if (el.getAttribute('data-testid')) return '[data-testid="' + el.getAttribute('data-testid') + '"]';
            if (t && t.length < 40 && t.indexOf('\\n') === -1) return 'text=' + t;
            return null;
        }
        return {
            url: window.location.href,
            title: document.title,
            headings: Array.from(document.querySelectorAll('h1,h2,h3')).map(function(h) { return h.textContent.trim(); }).slice(0,10),
            inputs: Array.from(document.querySelectorAll('input,textarea,select')).filter(function(i) { return i.offsetParent !== null; }).map(function(i) {
                return { type: i.type || i.tagName.toLowerCase(), name: i.name, placeholder: i.placeholder, selector: sel(i), ariaLabel: i.getAttribute('aria-label') || '', required: i.required };
            }).slice(0,25),
            buttons: Array.from(document.querySelectorAll('button,[role=button]')).filter(function(b) { return b.offsetParent !== null && b.textContent.trim(); }).map(function(b) {
                return { text: b.textContent.trim().substring(0,60), selector: btnSel(b), visible: true };
            }).slice(0,25),
            links: Array.from(document.querySelectorAll('a[href]')).filter(function(a) { return a.offsetParent !== null && a.textContent.trim(); }).map(function(a) {
                return { text: a.textContent.trim().substring(0,60), href: a.href, isInternal: a.href.indexOf(window.location.origin) === 0 };
            }).slice(0,25),
            bodyText: (document.body && document.body.innerText) ? document.body.innerText.substring(0, 1200) : '',
            hasNav: !!document.querySelector('nav, [role=navigation]'),
            hasTable: !!document.querySelector('table, [role=grid]'),
            hasSidebar: !!document.querySelector('aside, .sidebar, [class*=sidebar]'),
            hasModal: !!document.querySelector('[role=dialog], .modal, [class*=modal]'),
            forms: document.querySelectorAll('form').length,
            errorMessages: Array.from(document.querySelectorAll('[class*=error], [class*=alert], [role=alert]')).map(function(e) { return e.textContent.trim(); }).filter(function(t) { return t; }).slice(0,5)
        };
    }"""

    def __init__(self):
        self.base_url = config.runner.base_url
        self.screenshots_dir = Path("data/explore")
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)

    def explore_and_generate(
        self,
        url: Optional[str] = None,
        depth: int = 2,
        use_playwright: bool = True,
        login_email: Optional[str] = None,
        login_password: Optional[str] = None,
    ) -> list[dict]:
        """
        Main entry point. Crawls the app and returns generated test cases.
        If login credentials are provided, performs authenticated full-app crawl.
        """
        target = url or self.base_url
        print(f"[Explorer] 🔍 Exploring: {target}")

        pages_info = []

        # Authenticated full-app crawl if credentials provided
        if login_email and login_password and use_playwright:
            print(f"[Explorer] 🔐 Authenticated crawl (all pages)")
            pages_info = self._authenticated_crawl(target, login_email, login_password)

        # Unauthenticated Playwright crawl
        if not pages_info and use_playwright:
            print(f"[Explorer] Unauthenticated crawl (depth={depth})")
            pages_info = self._crawl_with_playwright(target, depth)

        # Fallback: probe known routes with requests
        if not pages_info:
            pages_info = self._probe_routes(target)

        # Fallback: heuristic from URL structure
        if not pages_info:
            pages_info = self._heuristic_from_url(target)

        # Filter out empty/blank pages (SPA routes that didn't render)
        pages_info = [p for p in pages_info if len(p.get("inputs", [])) + len(p.get("buttons", [])) > 0 or p.get("bodyText", "").strip()]

        print(f"[Explorer] Discovered {len(pages_info)} page(s)/feature(s) with content")

        # Generate test cases
        if config.ai.api_key and pages_info:
            tests = self._ai_generate(target, pages_info)
        else:
            tests = self._heuristic_generate(pages_info)

        print(f"[Explorer] Generated {len(tests)} test case(s)")
        return tests

    # ── Authenticated Full-App Crawl ─────────────────────────────────────────

    def _authenticated_crawl(self, base_url: str, email: str, password: str) -> list[dict]:
        """Login then crawl every section of the app."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("[Explorer] Playwright not installed")
            return []

        pages_info = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=config.runner.headless)
            context = browser.new_context(viewport={"width": 1280, "height": 720})
            page = context.new_page()

            # Step 1: Login
            print("[Explorer] Step 1/5: Logging in...")
            if not self._do_login(page, base_url, email, password):
                print("[Explorer] ⚠️  Login may have failed, continuing...")

            # Step 2: Crawl pre-auth pages (login, signup, forgot-password)
            print("[Explorer] Step 2/5: Capturing pre-auth pages...")
            pre_auth_pages = self._crawl_pre_auth(p, base_url)
            pages_info.extend(pre_auth_pages)

            # Step 3: Visit all known app routes
            print("[Explorer] Step 3/5: Visiting all app sections...")
            for path, label in self.APP_ROUTES:
                try:
                    page.goto(f"{base_url}{path}", timeout=15000)
                    page.wait_for_timeout(3000)
                    try:
                        page.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                    page.wait_for_timeout(2000)

                    info = self._extract_page(page, label, path)
                    if info:
                        pages_info.append(info)
                except Exception as e:
                    print(f"  ⚠️  {label}: {e}")

            # Step 4: Discover user menu pages
            print("[Explorer] Step 4/5: Discovering menu pages...")
            menu_pages = self._discover_menu_pages(page, base_url)
            # Only add pages we haven't seen
            seen_urls = {pg.get("url") for pg in pages_info}
            for mp in menu_pages:
                if mp.get("url") not in seen_urls:
                    pages_info.append(mp)
                    seen_urls.add(mp.get("url"))

            # Step 5: Click sidebar buttons & explore dynamic sections
            print("[Explorer] Step 5/5: Exploring sidebar & dynamic sections...")
            page.goto(base_url, timeout=15000)
            page.wait_for_timeout(5000)

            sidebar_buttons = ["Chats", "Employees", "Connect Tools", "Add Knowledge"]
            for btn_text in sidebar_buttons:
                try:
                    btn = page.locator(f'button:has-text("{btn_text}")').first
                    if btn.is_visible():
                        btn.click()
                        page.wait_for_timeout(4000)
                        try:
                            page.wait_for_load_state("networkidle", timeout=5000)
                        except Exception:
                            pass

                        current_url = page.url
                        if current_url not in seen_urls:
                            info = self._extract_page(page, f"Sidebar: {btn_text}", current_url.replace(base_url, ""))
                            if info:
                                pages_info.append(info)
                                seen_urls.add(current_url)
                except Exception:
                    pass

            # Try to visit an employee detail page
            try:
                page.goto(f"{base_url}/employees", timeout=15000)
                page.wait_for_timeout(5000)
                first_employee = page.locator('[class*="card"], [class*="employee"], [class*="agent"]').first
                if first_employee.is_visible():
                    first_employee.click()
                    page.wait_for_timeout(4000)
                    current_url = page.url
                    if current_url not in seen_urls:
                        info = self._extract_page(page, "Employee Detail / Chat", current_url.replace(base_url, ""))
                        if info:
                            pages_info.append(info)
            except Exception:
                pass

            context.close()
            browser.close()

        return pages_info

    def _do_login(self, page, base_url: str, email: str, password: str) -> bool:
        """Perform login and return True if successful."""
        page.goto(base_url, timeout=20000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        try:
            page.locator('input[type="email"]').fill(email)
            page.locator('input[type="password"]').fill(password)
            page.locator('button:has-text("Sign in")').click()
            page.wait_for_timeout(10000)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(3000)
        except Exception as e:
            print(f"  Login interaction failed: {e}")
            return False

        url = page.url
        print(f"  ✅ Logged in → {url} ({page.title()})")
        return "login" not in url.lower()

    def _crawl_pre_auth(self, playwright_instance, base_url: str) -> list[dict]:
        """Crawl pre-auth pages (login, signup, forgot password) in a fresh context."""
        pages = []
        try:
            browser = playwright_instance.chromium.launch(headless=config.runner.headless)
            ctx = browser.new_context(viewport={"width": 1280, "height": 720})
            page = ctx.new_page()

            pre_auth_urls = [
                (base_url, "Login Page"),
                (base_url.replace("app-qa", "ruh-auth-qa").rstrip("/") + "/signup", "Signup Page"),
                (base_url.replace("app-qa", "ruh-auth-qa").rstrip("/") + "/forgot-password", "Forgot Password"),
            ]

            for url, label in pre_auth_urls:
                try:
                    page.goto(url, timeout=15000)
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(3000)
                    info = self._extract_page(page, label, url)
                    if info:
                        pages.append(info)
                except Exception:
                    pass

            ctx.close()
            browser.close()
        except Exception as e:
            print(f"  Pre-auth crawl error: {e}")
        return pages

    def _discover_menu_pages(self, page, base_url: str) -> list[dict]:
        """Click user profile menu and visit each menu page."""
        pages = []
        menu_items = []

        try:
            page.goto(base_url, timeout=15000)
            page.wait_for_timeout(5000)

            # Find and click profile button
            profile_btn = page.locator('button:has-text("Aakash"), button:has-text("Kumar"), button:has-text("Profile")').first
            if not profile_btn.is_visible():
                # Try the user avatar/initial button in sidebar
                profile_btn = page.locator('[class*="avatar"], [class*="user-menu"]').first

            if profile_btn.is_visible():
                profile_btn.click()
                page.wait_for_timeout(2000)

                menu_items = page.evaluate("""() => {
                    var els = document.querySelectorAll('[role=menuitem], [role=menu] button, [class*=dropdown] a, [class*=popover] button, [class*=popover] a');
                    return Array.from(els).filter(function(el) { return el.offsetParent !== null; }).map(function(el) {
                        return {text: el.textContent.trim(), href: el.href || ''};
                    }).filter(function(m) { return m.text && m.text !== 'Logout'; }).slice(0, 10);
                }""")
                page.keyboard.press("Escape")
                page.wait_for_timeout(500)
        except Exception:
            pass

        for item in menu_items:
            try:
                page.goto(base_url, timeout=15000)
                page.wait_for_timeout(5000)
                profile_btn = page.locator('button:has-text("Aakash")').first
                if profile_btn.is_visible():
                    profile_btn.click()
                    page.wait_for_timeout(1500)
                    menu_btn = page.locator(f'text={item["text"]}').first
                    if menu_btn.is_visible():
                        menu_btn.click()
                        page.wait_for_timeout(4000)
                        try:
                            page.wait_for_load_state("networkidle", timeout=5000)
                        except Exception:
                            pass

                        info = self._extract_page(page, f"Menu: {item['text']}", page.url.replace(base_url, ""))
                        if info:
                            pages.append(info)
            except Exception:
                pass

        return pages

    def _extract_page(self, page, label: str, path: str) -> Optional[dict]:
        """Extract all interactive elements from the current page."""
        try:
            info = page.evaluate(self.EXTRACT_JS)
            info["label"] = label
            info["path"] = path

            # Take screenshot
            safe_name = label.lower().replace(" ", "_").replace("/", "_").replace(":", "")[:40]
            screenshot_path = str(self.screenshots_dir / f"{safe_name}.png")
            try:
                page.screenshot(path=screenshot_path, full_page=True)
                info["screenshot"] = screenshot_path
            except Exception:
                pass

            n_el = len(info.get("inputs", [])) + len(info.get("buttons", []))
            print(f"  📄 {label:30s} → {info.get('title','?'):30s} | {n_el} elements")
            return info
        except Exception as e:
            print(f"  ⚠️  {label}: extract failed — {e}")
            return None

    # ── Crawlers ──────────────────────────────────────────────────────────────

    def _crawl_with_playwright(self, url: str, depth: int) -> list[dict]:
        """Use Playwright to visit pages and extract UI elements (SPA-aware)."""
        try:
            from playwright.sync_api import sync_playwright

            pages_info = []
            visited = set()

            def normalize_url(u: str) -> str:
                """Strip fragments and trailing slashes for dedup."""
                return u.split("#")[0].rstrip("/")

            def visit(page, page_url: str, current_depth: int):
                norm = normalize_url(page_url)
                if norm in visited or current_depth > depth:
                    return
                visited.add(norm)

                try:
                    page.goto(page_url, timeout=20000, wait_until="domcontentloaded")
                    # Wait for SPA rendering
                    try:
                        page.wait_for_load_state("networkidle", timeout=10000)
                    except Exception:
                        pass
                    page.wait_for_timeout(2000)  # extra settle time for SPAs

                    info = self._extract_page_info_deep(page, page_url)
                    if info:
                        # Capture screenshot
                        screenshot_path = str(self.screenshots_dir / f"{uuid.uuid4().hex[:8]}.png")
                        try:
                            page.screenshot(path=screenshot_path, full_page=True)
                            info["screenshot"] = screenshot_path
                        except Exception:
                            pass

                        pages_info.append(info)
                        elements_count = len(info.get("inputs", [])) + len(info.get("buttons", []))
                        print(f"  📄 {page_url} → {info['summary']} ({elements_count} elements)")

                    if current_depth < depth:
                        # Get same-origin links + links from auth-related domains
                        links = page.evaluate("""
                            () => {
                                const origin = window.location.origin;
                                return Array.from(document.querySelectorAll('a[href]'))
                                    .map(a => a.href)
                                    .filter(h => h.startsWith(origin) || h.startsWith('http'))
                                    .filter(h => !h.includes('#') || h.split('#')[0] !== window.location.href.split('#')[0])
                                    .filter((v, i, a) => a.indexOf(v) === i)
                                    .slice(0, 15)
                            }
                        """)
                        for link in links:
                            visit(page, link, current_depth + 1)
                except Exception as e:
                    print(f"  ⚠️  Failed to visit {page_url}: {e}")

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=config.runner.headless)
                context = browser.new_context(
                    viewport={"width": 1280, "height": 720},
                    user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
                )
                page = context.new_page()
                visit(page, url, 0)
                context.close()
                browser.close()

            return pages_info

        except ImportError:
            print("[Explorer] Playwright not installed, falling back to HTTP probing")
            return []

    def _extract_page_info_deep(self, page, url: str) -> Optional[dict]:
        """Extract comprehensive UI element data from a live page (SPA-aware)."""
        try:
            info = page.evaluate("""
                () => {
                    // Helper to build a useful selector for an element
                    function getSelector(el) {
                        if (el.id) return '#' + el.id;
                        if (el.name) return `[name="${el.name}"]`;
                        if (el.getAttribute('data-testid')) return `[data-testid="${el.getAttribute('data-testid')}"]`;
                        if (el.getAttribute('aria-label')) return `[aria-label="${el.getAttribute('aria-label')}"]`;
                        if (el.placeholder) return `[placeholder="${el.placeholder}"]`;
                        if (el.type && el.type !== 'text') return `input[type="${el.type}"]`;
                        return null;
                    }

                    function getButtonSelector(el) {
                        const text = el.textContent.trim();
                        if (el.id) return '#' + el.id;
                        if (el.getAttribute('data-testid')) return `[data-testid="${el.getAttribute('data-testid')}"]`;
                        if (text && text.length < 50) return `text=${text}`;
                        if (el.getAttribute('aria-label')) return `[aria-label="${el.getAttribute('aria-label')}"]`;
                        return null;
                    }

                    const forms = document.querySelectorAll('form');
                    const inputEls = document.querySelectorAll('input, textarea, select');
                    const buttonEls = document.querySelectorAll('button, [type="submit"], [role="button"], a[class*="btn"], a[class*="button"]');
                    const linkEls = document.querySelectorAll('a[href]');

                    return {
                        title: document.title,
                        url: window.location.href,
                        forms: forms.length,
                        inputs: Array.from(inputEls).map(i => ({
                            type: i.type || i.tagName.toLowerCase(),
                            name: i.name || '',
                            id: i.id || '',
                            placeholder: i.placeholder || '',
                            ariaLabel: i.getAttribute('aria-label') || '',
                            required: i.required,
                            selector: getSelector(i),
                            visible: i.offsetParent !== null
                        })).filter(i => i.visible).slice(0, 30),
                        buttons: Array.from(buttonEls).map(b => ({
                            text: b.textContent.trim().substring(0, 80),
                            type: b.type || '',
                            selector: getButtonSelector(b),
                            visible: b.offsetParent !== null
                        })).filter(b => b.visible && b.text).slice(0, 15),
                        links: Array.from(linkEls).map(a => ({
                            text: a.textContent.trim().substring(0, 60),
                            href: a.href,
                            isInternal: a.href.startsWith(window.location.origin)
                        })).filter(l => l.text).slice(0, 20),
                        headings: Array.from(document.querySelectorAll('h1,h2,h3')).map(h => h.textContent.trim()).slice(0, 8),
                        bodyText: document.body?.innerText?.substring(0, 1000) || '',
                        hasNav: !!document.querySelector('nav, [role="navigation"]'),
                        hasSidebar: !!document.querySelector('aside, [role="complementary"], .sidebar'),
                        hasModal: !!document.querySelector('[role="dialog"], .modal'),
                        hasTable: !!document.querySelector('table, [role="grid"]'),
                        errorMessages: Array.from(document.querySelectorAll('[class*="error"], [class*="alert"], [role="alert"]'))
                            .map(e => e.textContent.trim()).filter(t => t).slice(0, 5),
                    };
                }
            """)
            info["url"] = url
            info["summary"] = self._summarize_page(info)
            return info
        except Exception as e:
            print(f"  ⚠️  Extract failed for {url}: {e}")
            return None

    def _probe_routes(self, base_url: str) -> list[dict]:
        """Probe common routes with HTTP requests and infer features."""
        import requests
        pages_info = []
        for route in self.COMMON_ROUTES:
            try:
                resp = requests.get(base_url.rstrip("/") + route, timeout=5, allow_redirects=True)
                if resp.status_code == 200:
                    feature = self._route_to_feature(route)
                    if feature:
                        pages_info.append({"url": base_url + route, "feature": feature, "summary": feature})
                        print(f"  ✅ Found: {route} → {feature}")
            except Exception:
                pass
        return pages_info

    def _heuristic_from_url(self, url: str) -> list[dict]:
        """When nothing else works, infer app type from the URL itself."""
        print("[Explorer] Using heuristic inference from URL...")
        features = ["login", "registration", "dashboard", "search", "profile"]
        if "ruh" in url or "ai" in url:
            features += ["campaign", "ai_assistant", "settings", "team"]
        return [{"url": url, "feature": f, "summary": f} for f in features]

    # ── Generators ────────────────────────────────────────────────────────────

    def _ai_generate(self, base_url: str, pages_info: list[dict]) -> list[dict]:
        """Use AI to generate executable test cases from crawled page data."""
        # Build a rich context for the AI, including selectors and page structure
        pages_summary = []
        for p in pages_info:
            page_data = {
                "url": p.get("url"),
                "title": p.get("title"),
                "headings": p.get("headings", []),
                "body_text_preview": p.get("bodyText", "")[:500],
                "forms": p.get("forms", 0),
                "inputs": p.get("inputs", []),
                "buttons": p.get("buttons", []),
                "links": [{"text": l["text"], "href": l["href"]} for l in p.get("links", [])[:10]],
                "has_nav": p.get("hasNav", False),
                "has_table": p.get("hasTable", False),
                "error_messages": p.get("errorMessages", []),
            }
            pages_summary.append(page_data)

        context = json.dumps(pages_summary, indent=2)
        # Trim to fit token limits
        if len(context) > 6000:
            context = context[:6000] + "\n... (truncated)"

        prompt = f"""You are a senior QA automation engineer. I crawled the web application at {base_url} and extracted the following page structure, interactive elements, and CSS selectors.

DISCOVERED PAGES AND ELEMENTS:
{context}

Based on this real data, generate comprehensive, EXECUTABLE test cases. Each test case must have:
- Specific Playwright-compatible steps using the REAL selectors found above
- Steps should use action verbs: "Navigate to <url>", "Click '<selector>'", "Fill '<selector>' with '<value>'", "Assert '<text>' is visible", "Wait for page load"
- Cover: smoke tests, happy paths, negative cases, validation, edge cases, and security basics

IMPORTANT RULES:
- Use the exact selectors from the crawl data (e.g. [name="email"], input[type="password"], text=Sign in)
- Use the actual URLs found during crawling
- Make steps specific and actionable, not vague
- Each test should be independently runnable

Return a JSON array of test case objects:
[{{
  "name": "Short descriptive name",
  "description": "What this test verifies",
  "steps": ["Navigate to {base_url}", "Fill '[name=email]' with 'test@example.com'", ...],
  "expected": "Clear expected outcome",
  "module": "Feature area",
  "priority": "P0|P1|P2|P3",
  "tags": ["tag1", "tag2"]
}}]

Generate 15-25 test cases. Return ONLY valid JSON, no markdown fences."""

        try:
            raw = self._call_ai(prompt)

            # Parse response — handle markdown fences if AI ignores the instruction
            match = re.search(r'```(?:json)?\s*([\s\S]+?)\s*```', raw)
            if match:
                raw = match.group(1)

            # Try to find JSON array in the response
            raw = raw.strip()
            if not raw.startswith("["):
                # Try to find the array start
                idx = raw.find("[")
                if idx >= 0:
                    raw = raw[idx:]

            tests = json.loads(raw)
            if isinstance(tests, list):
                for t in tests:
                    t["id"] = str(uuid.uuid4())
                    t["source"] = "exploratory"
                    # Ensure steps is a list
                    if isinstance(t.get("steps"), str):
                        t["steps"] = [s.strip() for s in t["steps"].split("\n") if s.strip()]
                print(f"[Explorer] AI generated {len(tests)} test cases with real selectors")
                return tests
        except Exception as e:
            print(f"[Explorer] AI generation failed: {e}, falling back to heuristics")

        return self._heuristic_generate(pages_info)

    def _call_ai(self, prompt: str) -> str:
        """Call AI via Claude CLI or API."""
        from ai_client import call_ai
        return call_ai(prompt)

    def _heuristic_generate(self, pages_info: list[dict]) -> list[dict]:
        """Generate tests for ALL discovered pages — pattern-matched + page-specific."""
        tests = []
        detected_features = set()

        # Phase 1: Pattern-based tests for recognized features (login, signup, etc.)
        for page in pages_info:
            feature = page.get("feature") or page.get("summary", "")
            url = page.get("url", "")
            inputs = page.get("inputs", [])

            detected = self._detect_feature(url, feature, inputs)
            for feat in detected:
                if feat not in detected_features:
                    detected_features.add(feat)
                    patterns = self.ELEMENT_TEST_PATTERNS.get(feat, [])
                    module = feat.replace("_", " ").title()
                    for name, desc, priority in patterns:
                        steps = self._build_steps_from_page(feat, name, page)
                        tests.append({
                            "id": str(uuid.uuid4()),
                            "name": name,
                            "description": desc,
                            "steps": steps,
                            "expected": "Feature works as expected per acceptance criteria",
                            "module": module,
                            "priority": priority,
                            "tags": [feat, "exploratory"],
                            "source": "exploratory",
                        })

        # Phase 2: Generate tests for EVERY page that has interactive elements
        for page in pages_info:
            label = page.get("label", "")
            url = page.get("url", "")
            buttons = page.get("buttons", [])
            inputs = page.get("inputs", [])
            title = page.get("title", "")
            body = page.get("bodyText", "")

            # Skip pages already covered by pattern-based tests
            if not buttons and not inputs:
                continue

            module = label.split(":")[1].strip() if ":" in label else label
            module = module.replace(" / ", " - ")

            # Generate page-level smoke test
            tests.append({
                "id": str(uuid.uuid4()),
                "name": f"{module} — Page loads correctly",
                "description": f"Verify the {module} page loads and displays expected content",
                "steps": [
                    f"Navigate to {url}",
                    "Wait for page load",
                    f"Assert page title contains '{title}'" if title else "Assert page content is visible",
                ],
                "expected": f"{module} page loads with all elements visible and no errors",
                "module": module,
                "priority": "P0",
                "tags": ["smoke", "exploratory", module.lower().replace(" ", "_")],
                "source": "exploratory",
            })

            # Generate tests for each button
            for btn in buttons:
                btn_text = btn.get("text", "")
                btn_sel = btn.get("selector", "")
                if not btn_text or not btn_sel:
                    continue
                # Skip generic sidebar buttons that appear on every page
                if btn_text in ("New Chat", "Chats", "Employees", "See all") and module not in ("Dashboard", "Chat History"):
                    continue

                tests.append({
                    "id": str(uuid.uuid4()),
                    "name": f"{module} — Click '{btn_text}' button",
                    "description": f"Verify the '{btn_text}' button on {module} page is clickable and responds correctly",
                    "steps": [
                        f"Navigate to {url}",
                        "Wait for page load",
                        f"Click '{btn_sel}'",
                        "Wait for page load",
                        "Assert no error messages appear",
                    ],
                    "expected": f"'{btn_text}' action completes without errors",
                    "module": module,
                    "priority": "P1",
                    "tags": ["functional", "exploratory", module.lower().replace(" ", "_")],
                    "source": "exploratory",
                })

            # Generate tests for input fields
            for inp in inputs:
                inp_type = inp.get("type", "")
                placeholder = inp.get("placeholder", "")
                selector = inp.get("selector", "")
                if not selector:
                    continue

                field_name = (placeholder or "") or inp.get("name", "") or inp_type
                if not field_name or field_name in ("text", "textarea"):
                    continue

                # Input validation test
                tests.append({
                    "id": str(uuid.uuid4()),
                    "name": f"{module} — Input field '{field_name[:30]}' validation",
                    "description": f"Verify input field '{field_name}' handles valid and empty input correctly",
                    "steps": [
                        f"Navigate to {url}",
                        "Wait for page load",
                        f"Fill '{selector}' with ''",
                        "Assert validation message or no crash",
                        f"Fill '{selector}' with 'test input value'",
                        "Assert field accepts the value",
                    ],
                    "expected": "Input field validates correctly and accepts valid input",
                    "module": module,
                    "priority": "P2",
                    "tags": ["validation", "exploratory", module.lower().replace(" ", "_")],
                    "source": "exploratory",
                })

                # If it's a search field, add search-specific tests
                if "search" in field_name.lower() or "search" in (inp.get("name", "") + (placeholder or "")).lower():
                    tests.append({
                        "id": str(uuid.uuid4()),
                        "name": f"{module} — Search with valid query",
                        "description": f"Verify search returns results for a valid query",
                        "steps": [
                            f"Navigate to {url}",
                            f"Fill '{selector}' with 'test'",
                            "Press Enter or click search",
                            "Wait for page load",
                            "Assert results are displayed",
                        ],
                        "expected": "Search returns relevant results",
                        "module": module,
                        "priority": "P1",
                        "tags": ["search", "exploratory"],
                        "source": "exploratory",
                    })
                    tests.append({
                        "id": str(uuid.uuid4()),
                        "name": f"{module} — Search with no results",
                        "description": f"Verify search handles no-results gracefully",
                        "steps": [
                            f"Navigate to {url}",
                            f"Fill '{selector}' with 'xyznonexistent12345'",
                            "Press Enter or click search",
                            "Wait for page load",
                            "Assert 'no results' or empty state is shown",
                        ],
                        "expected": "Empty state or 'no results' message displayed",
                        "module": module,
                        "priority": "P2",
                        "tags": ["search", "negative", "exploratory"],
                        "source": "exploratory",
                    })

            # If the page has a chat/textarea input, add chat-specific tests
            if any("ask anything" in (i.get("placeholder") or "").lower() for i in inputs):
                textarea_sel = next(
                    (i["selector"] for i in inputs if "ask anything" in (i.get("placeholder") or "").lower()),
                    '[placeholder*="Ask anything"]'
                )
                tests.append({
                    "id": str(uuid.uuid4()),
                    "name": f"{module} — Send a chat message",
                    "description": "Verify user can type and send a message in the chat",
                    "steps": [
                        f"Navigate to {url}",
                        f"Fill '{textarea_sel}' with 'Hello, how are you?'",
                        "Press Enter or click send button",
                        "Wait for page load",
                        "Assert message appears in chat",
                    ],
                    "expected": "Message is sent and a response appears",
                    "module": module,
                    "priority": "P0",
                    "tags": ["chat", "core", "exploratory"],
                    "source": "exploratory",
                })
                tests.append({
                    "id": str(uuid.uuid4()),
                    "name": f"{module} — Send empty message",
                    "description": "Verify empty message is handled gracefully",
                    "steps": [
                        f"Navigate to {url}",
                        f"Click '{textarea_sel}'",
                        "Press Enter without typing anything",
                        "Assert no message is sent or error shown",
                    ],
                    "expected": "Empty message is prevented or handled gracefully",
                    "module": module,
                    "priority": "P2",
                    "tags": ["chat", "negative", "exploratory"],
                    "source": "exploratory",
                })

        # Phase 3: Universal tests
        tests += self._universal_tests()
        return tests

    def _build_steps_from_page(self, feature: str, test_name: str, page: dict) -> list[str]:
        """Build test steps using actual selectors from crawled page data."""
        url = page.get("url", self.base_url)
        inputs = page.get("inputs", [])
        buttons = page.get("buttons", [])

        # Find relevant selectors — prefer name/id/placeholder over generated IDs
        def best_selector(candidates, keywords):
            for i in candidates:
                sel = i.get("selector", "")
                combined = (i.get("type","") + i.get("name","") + i.get("placeholder","") + i.get("ariaLabel","")).lower()
                if any(k in combined for k in keywords) and sel and not sel.startswith("#«"):
                    return sel
            # Fallback: accept any matching selector
            for i in candidates:
                sel = i.get("selector", "")
                combined = (i.get("type","") + i.get("name","") + i.get("placeholder","") + i.get("ariaLabel","")).lower()
                if any(k in combined for k in keywords) and sel:
                    return sel
            return None

        email_sel = best_selector(inputs, ["email"]) or "input[type=\"email\"]"
        password_sel = best_selector(inputs, ["password"]) or "input[type=\"password\"]"

        # Find submit button — prefer Sign in/Login over Google auth
        submit_keywords = ["sign in", "login", "submit", "log in"]
        signup_keywords = ["sign up", "register", "create account", "continue"]
        submit_sel = None
        for b in buttons:
            text = b.get("text", "").lower()
            sel = b.get("selector", "")
            if sel and any(k in text for k in submit_keywords) and "google" not in text:
                submit_sel = sel
                break
        if not submit_sel:
            for b in buttons:
                text = b.get("text", "").lower()
                sel = b.get("selector", "")
                if sel and any(k in text for k in signup_keywords) and "google" not in text:
                    submit_sel = sel
                    break
        submit_sel = submit_sel or "text=Sign in"

        test_lower = test_name.lower()
        is_valid = "valid" in test_lower and "invalid" not in test_lower
        is_empty = "empty" in test_lower
        is_sql = "sql" in test_lower
        is_invalid_email = "invalid email" in test_lower

        if feature == "login_form":
            # Determine input values based on test scenario
            if is_empty:
                email_val, pwd_val = "", ""
            elif is_sql:
                email_val, pwd_val = "' OR 1=1 --", "password"
            elif is_invalid_email:
                email_val, pwd_val = "not-an-email", "TestPass123!"
            elif is_valid:
                email_val, pwd_val = "test@example.com", "TestPass123!"
            elif "lockout" in test_lower:
                return [
                    f"Navigate to {url}",
                    f"Fill '{email_sel}' with 'test@example.com'",
                    f"Fill '{password_sel}' with 'WrongPass1'",
                    f"Click '{submit_sel}'", "Wait for page load",
                    f"Fill '{password_sel}' with 'WrongPass2'",
                    f"Click '{submit_sel}'", "Wait for page load",
                    f"Fill '{password_sel}' with 'WrongPass3'",
                    f"Click '{submit_sel}'", "Wait for page load",
                    f"Fill '{password_sel}' with 'WrongPass4'",
                    f"Click '{submit_sel}'", "Wait for page load",
                    f"Fill '{password_sel}' with 'WrongPass5'",
                    f"Click '{submit_sel}'", "Wait for page load",
                    "Assert 'locked' or 'too many attempts' message is visible",
                ]
            else:
                email_val, pwd_val = "test@example.com", "WrongPassword!"

            return [
                f"Navigate to {url}",
                f"Fill '{email_sel}' with '{email_val}'",
                f"Fill '{password_sel}' with '{pwd_val}'",
                f"Click '{submit_sel}'",
                "Wait for page load",
            ]

        elif feature == "signup_form":
            signup_btn = submit_sel
            for b in buttons:
                text = b.get("text", "").lower()
                if b.get("selector") and any(k in text for k in ["sign up", "register", "continue"]) and "google" not in text:
                    signup_btn = b["selector"]
                    break

            name_sel = best_selector(inputs, ["name", "first"]) or "input[name=\"name\"]"
            phone_sel = best_selector(inputs, ["phone", "mobile"]) or "input[type=\"tel\"]"

            return [
                f"Navigate to {url}",
                f"Fill '{email_sel}' with 'newuser@example.com'",
                f"Fill '{password_sel}' with 'SecurePass123!'" if password_sel != "input[type=\"password\"]" else "Fill 'input[type=\"password\"]' with 'SecurePass123!'",
                f"Click '{signup_btn}'",
                "Wait for page load",
            ]

        elif feature == "search":
            search_sel = best_selector(inputs, ["search", "q", "query"]) or "input[name=\"search\"]"
            return [f"Navigate to {url}", f"Fill '{search_sel}' with 'test query'", "Click 'text=Search'", "Wait for page load"]

        elif feature == "cart":
            return [f"Navigate to {url}", "Click 'text=Add to Cart'", "Wait for page load"]

        elif feature == "checkout":
            return [f"Navigate to {url}", "Fill '[name=address]' with '123 Test St'", "Click 'text=Place Order'", "Wait for page load"]

        elif feature == "profile":
            return [f"Navigate to {url}", "Click 'text=Edit'", "Fill '[name=name]' with 'Test User'", "Click 'text=Save'"]

        return [f"Navigate to {url}", "Verify page loads"]

    def _detect_feature(self, url: str, feature: str, inputs: list) -> list[str]:
        combined = (url + feature).lower()
        detected = []
        if any(k in combined for k in ["login", "signin", "sign-in", "auth"]):
            detected.append("login_form")
        if any(k in combined for k in ["signup", "register", "sign-up", "create.*account"]):
            detected.append("signup_form")
        if any(k in combined for k in ["search", "find", "query"]):
            detected.append("search")
        if any(k in combined for k in ["cart", "basket", "bag"]):
            detected.append("cart")
        if any(k in combined for k in ["checkout", "payment", "pay", "order"]):
            detected.append("checkout")
        if any(k in combined for k in ["profile", "account", "settings", "user"]):
            detected.append("profile")

        # Infer from inputs
        input_types = {i.get("type","") for i in inputs}
        input_names = " ".join(i.get("name","").lower() for i in inputs)
        if "password" in input_names or "password" in input_types:
            if "login_form" not in detected:
                detected.append("login_form")
        if "email" in input_names and "search" not in detected:
            if "login_form" not in detected:
                detected.append("signup_form")
        if "search" in input_names or "q" in input_names:
            if "search" not in detected:
                detected.append("search")

        return detected or ["login_form"]  # default

    def _universal_tests(self) -> list[dict]:
        return [
            {
                "id": str(uuid.uuid4()),
                "name": "Page loads without errors",
                "description": "Verify the main page loads without JS console errors",
                "steps": [f"Navigate to {self.base_url}", "Wait for page load", "Assert no console errors"],
                "expected": "No console errors or broken resources",
                "module": "General", "priority": "P0",
                "tags": ["smoke", "exploratory", "universal"],
                "source": "exploratory",
            },
            {
                "id": str(uuid.uuid4()),
                "name": "Responsive layout on mobile",
                "description": "Verify the layout is usable at 375px width",
                "steps": [f"Navigate to {self.base_url}", "Resize viewport to 375x812", "Assert all key elements are visible"],
                "expected": "Layout adapts to mobile, no horizontal scroll, no overlapping elements",
                "module": "General", "priority": "P2",
                "tags": ["responsive", "mobile", "exploratory"],
                "source": "exploratory",
            },
            {
                "id": str(uuid.uuid4()),
                "name": "HTTPS and security headers",
                "description": "Verify the app enforces HTTPS and has basic security headers",
                "steps": [f"Navigate to {self.base_url}", "Assert URL starts with https://", "Inspect response headers"],
                "expected": "HTTPS enforced, X-Frame-Options and CSP headers present",
                "module": "Security", "priority": "P1",
                "tags": ["security", "exploratory"],
                "source": "exploratory",
            },
        ]

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _route_to_feature(self, route: str) -> Optional[str]:
        mapping = {
            "/login": "Login / Auth", "/signin": "Login / Auth",
            "/register": "Registration", "/signup": "Registration",
            "/dashboard": "Dashboard", "/": "Home",
            "/products": "Products", "/cart": "Cart",
            "/checkout": "Checkout", "/orders": "Orders",
            "/profile": "Profile", "/settings": "Settings / Profile",
            "/search": "Search", "/account": "Account",
        }
        return mapping.get(route)

    def _summarize_page(self, info: dict) -> str:
        parts = []
        if info.get("title"):
            parts.append(info["title"])
        if info.get("forms"):
            parts.append(f"{info['forms']} form(s)")
        if info.get("buttons"):
            btn_texts = [b["text"] if isinstance(b, dict) else b for b in info["buttons"][:3]]
            parts.append(f"buttons: {', '.join(btn_texts)}")
        return " | ".join(parts) if parts else "page"

    def save_to_db(self, tests: list[dict]) -> list[str]:
        """Deduplicate and save generated tests to the repository."""
        from database import get_all_test_cases
        existing_names = {tc["name"].lower() for tc in get_all_test_cases()}
        unique = [t for t in tests if t["name"].lower() not in existing_names]
        ids = [upsert_test_case(t) for t in unique]
        print(f"[Explorer] Saved {len(ids)} new test cases to repository (skipped {len(tests)-len(ids)} duplicates)")
        return ids

    def export_to_csv(self, tests: list[dict], output_path: str = "data/generated_tests.csv") -> str:
        """Export generated test cases to CSV for review."""
        import csv
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["test_name", "description", "steps", "expected_result", "module", "priority", "tags"])
            for t in tests:
                steps = "; ".join(t.get("steps", [])) if isinstance(t.get("steps"), list) else t.get("steps", "")
                tags = ", ".join(t.get("tags", [])) if isinstance(t.get("tags"), list) else t.get("tags", "")
                writer.writerow([
                    t.get("name", ""),
                    t.get("description", ""),
                    steps,
                    t.get("expected", ""),
                    t.get("module", ""),
                    t.get("priority", "P2"),
                    tags,
                ])
        print(f"[Explorer] Exported {len(tests)} test cases to {output_path}")
        return output_path
