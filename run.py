"""
run.py — Wellfound Auto Apply entry point.

Usage:
    python run.py

Prerequisites:
    1. python setup_wizard.py   (one-time — builds your profile + .env)
    2. python login.py          (one-time, or whenever your session expires)
"""

from __future__ import annotations

import asyncio
import logging
import logging.handlers
import re
import sys

from browser_engine import BrowserEngine
from config import settings
from db import JobDB
from llm_brain import evaluate_job_fit
from models import ApplicationResult, ApplicationStatus, JobListing
from profile_schema import CandidateProfile, load_profile
from agents.wellfound_agent import WellfoundAgent

logger = logging.getLogger(__name__)


def _setup_logging() -> None:
    settings.log_path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s — %(message)s")

    fh = logging.handlers.RotatingFileHandler(
        settings.log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    root.addHandler(fh)
    root.addHandler(ch)


def _build_title_matcher(target_titles: list[str]):
    """Build a matcher: job title is relevant if it shares a significant word
    with any target title, or contains a target title as a substring."""
    significant_words: set[str] = set()
    for title in target_titles:
        for word in re.findall(r"[a-zA-Z0-9+]+", title.lower()):
            if len(word) >= 3:
                significant_words.add(word)

    lowered_targets = [t.lower() for t in target_titles]

    def is_relevant(job_title: str) -> bool:
        lowered = job_title.lower()
        if any(t in lowered for t in lowered_targets):
            return True
        job_words = set(re.findall(r"[a-zA-Z0-9+]+", lowered))
        return len(job_words & significant_words) >= 2

    return is_relevant


def _is_eligible_by_location(job: JobListing, location_keywords: list[str]) -> bool:
    if not location_keywords:
        return True
    searchable = " ".join([job.title or "", job.company or "", job.url or "", job.description or ""]).lower()
    return any(kw.lower() in searchable for kw in location_keywords)


async def _run(profile: CandidateProfile) -> None:
    counters: dict[str, int] = {}
    applied = 0

    with JobDB() as db:
        async with BrowserEngine() as engine:
            agent = WellfoundAgent(engine, profile, settings.target_locations)
            apply_page = await engine.new_page()
            is_relevant_title = _build_title_matcher(settings.target_titles)

            logger.info("--- Wellfound agent starting ---")
            logger.info("Target titles: %s", settings.target_titles)
            logger.info("Target locations: %s", settings.target_locations)

            try:
                async for job in agent.search_jobs():
                    if applied >= settings.max_applications_per_run:
                        logger.info("Reached max applications for this run — stopping")
                        break

                    if db.is_already_seen(job.job_key):
                        counters["skipped_seen"] = counters.get("skipped_seen", 0) + 1
                        continue

                    if settings.target_titles and not is_relevant_title(job.title):
                        logger.info("Skipped (irrelevant title): %s", job.title)
                        db.record_seen(job)
                        continue

                    if not job.easy_apply:
                        db.record_seen(job)
                        continue

                    if not _is_eligible_by_location(job, settings.target_locations):
                        logger.info("Skipped (location): %s @ %s", job.title, job.company)
                        db.record_seen(job)
                        continue

                    logger.info("Evaluating fit: %s @ %s", job.title, job.company)
                    fit = await evaluate_job_fit(job.title, job.description or job.title, profile)
                    if not fit.match:
                        logger.info("Skipped (fit %.2f): %s", fit.score, job.title)
                        db.record_result(ApplicationResult(job=job, status=ApplicationStatus.SKIPPED_FIT, notes=fit.reason))
                        counters["skipped_fit"] = counters.get("skipped_fit", 0) + 1
                        continue

                    result = await agent.apply_to_job(apply_page, job)
                    db.record_result(result)
                    counters[result.status.value] = counters.get(result.status.value, 0) + 1

                    if result.status == ApplicationStatus.APPLIED:
                        applied += 1
                        logger.info("[✓] Applied (%d/%d): %s @ %s", applied, settings.max_applications_per_run, job.title, job.company)
                    elif result.status == ApplicationStatus.NEEDS_HUMAN:
                        logger.warning("[!] Needs human: %s @ %s — %s", job.title, job.company, result.notes)

                    await BrowserEngine.human_delay(2000, 4000)

            finally:
                await apply_page.close()

    _print_summary(counters)


def _print_summary(counters: dict[str, int]) -> None:
    total = sum(counters.values())
    print("\n" + "=" * 55)
    print("  Wellfound Auto Apply — Run Complete")
    print("=" * 55)
    print(f"  {'Applied:':<25} {counters.get('applied', 0)}")
    print(f"  {'Skipped (external ATS):':<25} {counters.get('skipped_external', 0)}")
    print(f"  {'Skipped (location):':<25} {counters.get('skipped_location', 0)}")
    print(f"  {'Skipped (poor fit):':<25} {counters.get('skipped_fit', 0)}")
    print(f"  {'Skipped (already seen):':<25} {counters.get('skipped_seen', 0)}")
    print(f"  {'Needs human review:':<25} {counters.get('needs_human', 0)}")
    print(f"  {'Failed:':<25} {counters.get('failed', 0)}")
    print(f"  {'Total processed:':<25} {total}")
    print("=" * 55)
    print(f"  Full log: {settings.log_path}")
    print(f"  Database: {settings.db_path}")
    print("=" * 55 + "\n")


def main() -> None:
    _setup_logging()

    if not settings.profile_path.exists():
        print(f"\nNo profile found at {settings.profile_path}")
        print("Run the setup wizard first:\n\n    python setup_wizard.py\n")
        sys.exit(1)

    profile = load_profile(settings.profile_path)
    logger.info("Profile loaded: %s", profile.personal_info.full_name)

    try:
        asyncio.run(_run(profile))
    except KeyboardInterrupt:
        print("\n[Interrupted] Shutting down gracefully...")
        sys.exit(0)


if __name__ == "__main__":
    main()
