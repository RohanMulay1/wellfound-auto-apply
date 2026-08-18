from __future__ import annotations

import asyncio
import logging
import os
import random
import shutil
from pathlib import Path
from types import TracebackType
from typing import Optional

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from config import settings

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
_VIEWPORT = {"width": 1366, "height": 768}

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


class BrowserEngine:
    """Async Playwright wrapper with a persistent, human-like browser session."""

    def __init__(self) -> None:
        self._playwright: Optional[Playwright] = None
        self._context: Optional[BrowserContext] = None
        self._headless: bool = settings.headless
        self._user_data_dir: Path = settings.user_data_dir

    async def launch(self, headless: Optional[bool] = None) -> BrowserContext:
        if headless is not None:
            self._headless = headless

        self._user_data_dir.mkdir(parents=True, exist_ok=True)
        executable = _find_system_chrome()

        self._playwright = await async_playwright().start()
        self._context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self._user_data_dir),
            headless=self._headless,
            executable_path=executable,  # None → falls back to Playwright's bundled Chromium
            user_agent=_USER_AGENT,
            viewport=_VIEWPORT,
            locale="en-US",
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-service-autorun",
                "--password-store=basic",
            ],
        )
        if executable:
            logger.info("Using system browser: %s", executable)
        else:
            logger.info("System Chrome not found — using Playwright's bundled Chromium")

        logger.info("Browser launched (headless=%s, profile=%s)", self._headless, self._user_data_dir)
        return self._context

    async def new_page(self) -> Page:
        if self._context is None:
            raise RuntimeError("BrowserEngine not launched — call launch() first")
        return await self._context.new_page()

    async def close(self) -> None:
        if self._context:
            await self._context.close()
            self._context = None
            logger.info("Browser context closed")
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None

    async def __aenter__(self) -> "BrowserEngine":
        await self.launch()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.close()

    @staticmethod
    async def human_delay(min_ms: int = 500, max_ms: int = 1500) -> None:
        delay = random.randint(min_ms, max_ms) / 1000.0
        await asyncio.sleep(delay)

    @staticmethod
    async def human_type_locator(locator, text: str) -> None:
        await locator.click()
        await asyncio.sleep(random.uniform(0.1, 0.3))
        for char in text:
            await locator.press(char)
            await asyncio.sleep(random.uniform(0.03, 0.12))
