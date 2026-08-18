"""
login.py — One-time manual Wellfound login.

Run this once (and again whenever your session expires):
    python login.py

A visible Chrome window opens on Wellfound's login page. Log in manually,
solve any CAPTCHA, then close the window. Your session is saved to the
local browser profile directory and reused by run.py automatically.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).parent))
from config import settings  # noqa: E402

_COMMON_CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def _find_system_chrome() -> str | None:
    found = shutil.which("google-chrome") or shutil.which("chrome") or shutil.which("chromium-browser")
    if found:
        return found
    for path in _COMMON_CHROME_PATHS:
        if os.path.exists(path):
            return path
    return None


INSTRUCTIONS = """
╔══════════════════════════════════════════════════════════════════════╗
║                 WELLFOUND LOGIN — please read carefully              ║
╠══════════════════════════════════════════════════════════════════════╣
║  A browser window is opening on wellfound.com/login.                 ║
║                                                                      ║
║    1. Log in with your email/password (or Google/LinkedIn SSO)       ║
║    2. Solve any CAPTCHA if one appears                               ║
║    3. Make sure you land on the logged-in jobs feed                  ║
║    4. CLOSE the browser window — your session saves automatically    ║
║                                                                      ║
║  Profile directory: {user_data_dir}
╚══════════════════════════════════════════════════════════════════════╝
"""


async def run() -> None:
    print(INSTRUCTIONS.format(user_data_dir=settings.user_data_dir))
    settings.user_data_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(settings.user_data_dir),
            headless=False,  # always visible — you must interact
            executable_path=_find_system_chrome(),
            viewport={"width": 1366, "height": 768},
            args=["--disable-blink-features=AutomationControlled"],
        )

        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://wellfound.com/login", wait_until="domcontentloaded")

        print("Waiting for you to log in and close the browser window...")
        try:
            while not page.is_closed():
                await asyncio.sleep(1)
        except Exception:
            pass

        await context.close()

    print("\n✓ Session saved.")
    print(f"  Profile stored at: {settings.user_data_dir}")
    print("\nYou can now run the agent:\n\n    python run.py\n")


if __name__ == "__main__":
    asyncio.run(run())
