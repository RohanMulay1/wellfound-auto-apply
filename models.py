from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


@dataclass
class JobListing:
    job_key: str  # unique ID on Wellfound, used for dedup
    title: str
    company: str
    url: str
    easy_apply: bool = True
    description: str = ""


class ApplicationStatus(str, Enum):
    APPLIED = "applied"
    SKIPPED_EXTERNAL = "skipped_external"
    SKIPPED_FIT = "skipped_fit"
    SKIPPED_LOCATION = "skipped_location"
    SKIPPED_TITLE = "skipped_title"
    FAILED = "failed"
    NEEDS_HUMAN = "needs_human"


@dataclass
class ApplicationResult:
    job: JobListing
    status: ApplicationStatus
    notes: str = ""
