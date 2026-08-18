"""
agents/wellfound_agent.py — Wellfound (AngelList Talent) native apply agent.

Apply flow:
  1. Navigate to job page (/jobs/{id}-{slug})
  2. Click "Apply now" button
  3. [role='dialog'] opens with a textarea[name='userNote'] + "Send application" button
  4. Fill the textarea with an LLM-generated cover letter
  5. Click "Send application"
  6. Detect modal closure = success

Skip conditions:
  - "Apply on company site" button → external ATS, skip
  - Location restriction text in dialog → skip
  - Dialog does not open → skip
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import AsyncIterator
from urllib.parse import quote

from playwright.async_api import Page, TimeoutError as PlaywrightTimeout

from browser_engine import BrowserEngine
from llm_brain import generate_cover_letter
from models import ApplicationResult, ApplicationStatus, JobListing
from profile_schema import CandidateProfile

logger = logging.getLogger(__name__)

_BASE = "https://wellfound.com"

_LOCATION_BLOCK_PHRASES = [
    "not accepting applications from your current location",
    "timezone or relocation constraints",
]


class WellfoundAgent:
    def __init__(self, engine: BrowserEngine, profile: CandidateProfile, locations: list[str]) -> None:
        self.engine = engine
        self.profile = profile
        self.locations = locations

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def _search_url(self) -> str:
        if not self.locations:
            return f"{_BASE}/jobs"
        params = "&".join(f"location%5B%5D={quote(loc)}" for loc in self.locations)
        return f"{_BASE}/jobs?{params}"

    async def search_jobs(self) -> AsyncIterator[JobListing]:
        page = await self.engine.new_page()
        yielded_keys: set[str] = set()
        try:
            async for job in self._scrape_jobs_page(page):
                if job.job_key not in yielded_keys:
                    yielded_keys.add(job.job_key)
                    yield job
        finally:
            await page.close()

    async def _scrape_jobs_page(self, page: Page) -> AsyncIterator[JobListing]:
        url = self._search_url()
        logger.info("[Wellfound] Loading %s", url)

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        except PlaywrightTimeout:
            logger.warning("[Wellfound] Page load timeout")
            return

        await BrowserEngine.human_delay(2500, 3500)

        if await self._is_blocked(page):
            logger.error("[Wellfound] CAPTCHA detected — waiting 35s for manual solve...")
            for remaining in range(35, 0, -5):
                print(f"  Solve the CAPTCHA in the browser window — {remaining}s remaining...")
                await asyncio.sleep(5)
            if await self._is_blocked(page):
                logger.error("[Wellfound] Still blocked — aborting this run")
                return

        try:
            await page.wait_for_selector("a[href^='/jobs/']", timeout=15_000)
        except PlaywrightTimeout:
            logger.info("[Wellfound] No job cards found — is your saved search / filters set up?")
            return

        logger.info("[Wellfound] Page loaded — scraping and scrolling for more jobs...")
        no_new_count = 0

        while True:
            jobs = await self._extract_job_cards(page)
            for job in jobs:
                yield job

            prev_count = await page.locator("a[href^='/jobs/']").count()
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await BrowserEngine.human_delay(2500, 3500)
            new_count = await page.locator("a[href^='/jobs/']").count()

            if new_count <= prev_count:
                no_new_count += 1
                if no_new_count >= 3:
                    logger.info("[Wellfound] No more jobs loading — done scrolling")
                    break
            else:
                no_new_count = 0
                logger.info("[Wellfound] Scrolled — %d job links visible", new_count)

    async def _extract_job_cards(self, page: Page) -> list[JobListing]:
        jobs: list[JobListing] = []
        seen: set[str] = set()

        links = await page.locator("a[href^='/jobs/']").all()
        for link in links:
            try:
                href = (await link.get_attribute("href") or "").strip()
                if not href or not re.match(r"^/jobs/\d+", href):
                    continue

                job_key = href.split("/jobs/")[-1].split("?")[0].strip("/")
                if job_key in seen:
                    continue
                seen.add(job_key)

                title = (await link.text_content() or "").strip()
                if not title:
                    continue

                company = ""
                try:
                    parent = page.locator(f"a[href='{href}']").locator(
                        "xpath=ancestor::div[.//a[contains(@href,'/company/') or contains(@href,'/startups/')]][1]"
                    )
                    co_link = parent.locator("a[href*='/company/'], a[href*='/startups/']").first
                    if await co_link.count():
                        company = (await co_link.text_content() or "").strip()
                except Exception:
                    pass

                jobs.append(JobListing(
                    job_key=job_key,
                    title=title,
                    company=company,
                    url=_BASE + href,
                    easy_apply=True,
                ))
            except Exception as exc:
                logger.debug("[Wellfound] Card parse error: %s", exc)

        return jobs

    # ------------------------------------------------------------------
    # Apply
    # ------------------------------------------------------------------

    async def apply_to_job(self, page: Page, job: JobListing) -> ApplicationResult:
        logger.info("[Wellfound] Applying → %s @ %s | url=%s", job.title, job.company, job.url)

        try:
            await page.goto(job.url, wait_until="domcontentloaded", timeout=30_000)
            await BrowserEngine.human_delay(2000, 3000)
        except PlaywrightTimeout:
            return ApplicationResult(job=job, status=ApplicationStatus.FAILED, notes="Page load timeout")

        if await self._is_blocked(page):
            return ApplicationResult(job=job, status=ApplicationStatus.FAILED, notes="CAPTCHA block on job page")

        try:
            desc_el = page.locator(
                "[class*='description'], .prose, [class*='jobDescription'], [class*='content']"
            ).first
            job.description = (await desc_el.text_content() or "")[:3000]
        except Exception:
            pass

        external_btn = page.locator("a:has-text('Apply on company site'), button:has-text('Apply on company site')")
        if await external_btn.count():
            logger.info("[Wellfound] External-only — skipping %s", job.title)
            return ApplicationResult(job=job, status=ApplicationStatus.SKIPPED_EXTERNAL, notes="External apply only")

        apply_btn = page.locator("button:has-text('Apply now'), button:has-text('Apply')").first
        if not await apply_btn.count():
            return ApplicationResult(job=job, status=ApplicationStatus.SKIPPED_EXTERNAL, notes="No Apply button")

        try:
            await BrowserEngine.human_delay(400, 800)
            await apply_btn.click(force=True, timeout=8000)
        except Exception as exc:
            return ApplicationResult(job=job, status=ApplicationStatus.FAILED, notes=f"Apply click failed: {exc}")

        dialog_sel = "[role='dialog']:not([aria-label*='Beacon']):not([aria-label*='Scout'])"
        try:
            await page.wait_for_selector(dialog_sel, timeout=12_000)
        except PlaywrightTimeout:
            return ApplicationResult(job=job, status=ApplicationStatus.FAILED, notes="Apply dialog did not open")

        await BrowserEngine.human_delay(800, 1200)

        dialog_text = ""
        try:
            dialog_text = (await page.locator(dialog_sel).first.text_content() or "").lower()
        except Exception:
            pass

        if any(phrase in dialog_text for phrase in _LOCATION_BLOCK_PHRASES):
            logger.info("[Wellfound] Location-blocked — skipping %s", job.title)
            cancel = page.locator(f"{dialog_sel} button:has-text('Cancel')").first
            if await cancel.count():
                await cancel.click()
            return ApplicationResult(job=job, status=ApplicationStatus.SKIPPED_LOCATION, notes="Location restriction")

        textarea = page.locator(f"{dialog_sel} textarea[name='userNote']").first
        if not await textarea.count():
            textarea = page.locator(f"{dialog_sel} textarea").first
        if not await textarea.count():
            return ApplicationResult(job=job, status=ApplicationStatus.NEEDS_HUMAN, notes="No textarea found in dialog")

        cover_letter = await generate_cover_letter(
            company=job.company or "the company",
            role=job.title,
            job_description=job.description or job.title,
            profile=self.profile,
        )
        logger.info("[Wellfound] Cover letter: %s…", cover_letter[:80])

        try:
            await textarea.scroll_into_view_if_needed(timeout=5000)
            await textarea.click(force=True, timeout=5000)
        except Exception:
            pass
        try:
            await textarea.fill(cover_letter, timeout=10_000)
        except Exception:
            await textarea.dispatch_event("click")
            await page.keyboard.type(cover_letter, delay=30)
        await BrowserEngine.human_delay(500, 800)

        send_btn = page.locator(f"{dialog_sel} button:has-text('Send application')").first
        if not await send_btn.count():
            return ApplicationResult(job=job, status=ApplicationStatus.NEEDS_HUMAN, notes="Send button not found")

        try:
            await send_btn.wait_for(state="enabled", timeout=5000)
            await send_btn.click(timeout=10_000)
        except Exception:
            await send_btn.dispatch_event("click")

        await BrowserEngine.human_delay(2000, 3000)

        if await self._check_sent(page):
            logger.info("[Wellfound] Application sent: %s @ %s", job.title, job.company)
            return ApplicationResult(job=job, status=ApplicationStatus.APPLIED)

        logger.warning("[Wellfound] Sent but could not confirm: %s", job.title)
        return ApplicationResult(job=job, status=ApplicationStatus.APPLIED, notes="Sent (unconfirmed)")

    async def _check_sent(self, page: Page) -> bool:
        try:
            dialog_sel = "[role='dialog']:not([aria-label*='Beacon']):not([aria-label*='Scout']):visible"
            if await page.locator(dialog_sel).count() == 0:
                return True
            body = (await page.locator(dialog_sel).first.text_content() or "").lower()
            return any(w in body for w in ("application sent", "applied", "thank you", "we'll be in touch"))
        except Exception:
            return False

    @staticmethod
    async def _is_blocked(page: Page) -> bool:
        title = (await page.title()).lower()
        if any(s in title for s in ["captcha", "robot", "blocked", "verification"]):
            return True
        try:
            srcs = await page.evaluate("Array.from(document.querySelectorAll('iframe')).map(f => f.src)")
            return any("captcha-delivery.com" in s for s in srcs)
        except Exception:
            return False
