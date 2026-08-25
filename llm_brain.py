"""
llm_brain.py — LLM intelligence layer for the Wellfound agent.

Two public functions:
  evaluate_job_fit()      → JobFitResult  (cheap model, runs once per job card)
  generate_cover_letter() → str           (runs once per application)

Uses Groq's OpenAI-compatible API as the primary provider (free, fast), with
an optional OpenAI fallback if you supply OPENAI_API_KEY.
"""

from __future__ import annotations

import json
import logging

from openai import AsyncOpenAI
from pydantic import BaseModel, Field, ValidationError

from config import settings
from profile_schema import CandidateProfile

logger = logging.getLogger(__name__)

_client = AsyncOpenAI(
    api_key=settings.groq_api_key,
    base_url=settings.groq_base_url,
    default_headers={"X-Title": "Wellfound Auto Apply"},
)

_openai_client: AsyncOpenAI | None = (
    AsyncOpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None
)
_openai_uses = 0
_OPENAI_CAP = 25  # keep the fallback cheap even on a long run


class JobFitResult(BaseModel):
    match: bool
    score: float = Field(ge=0.0, le=1.0)
    reason: str


_JOB_FIT_SYSTEM = """\
You are a recruitment screening assistant. Given a job description and a candidate \
profile, decide whether the candidate is a reasonable match.

Rules:
- Score 0.0-1.0 where 1.0 = perfect match.
- Return match=true only if score >= {threshold}.
- Consider: required skills overlap, seniority alignment, domain fit.
- A junior candidate with strong project experience CAN match entry-level roles.
- Ignore salary, location, notice period — those are handled elsewhere.

Respond with ONLY valid JSON matching this schema (no markdown, no prose):
{{"match": bool, "score": float, "reason": "one sentence"}}
"""

_COVER_LETTER_SYSTEM = """\
Write a professional application note for a startup job. Requirements:

Length: 70-100 words. Count carefully.
Tone: direct, peer-level, confident. Not eager, not sycophantic.

Structure (no headers, flowing prose):
- Open by naming one specific, factual thing this company is actually building, drawn from the job description. No praise or adjectives.
- Name two concrete things the candidate has shipped that are directly relevant to what this role needs. Use real metrics where available.
- Close with one sentence showing genuine interest in the technical problem, not the company or the opportunity.

Hard bans: em dashes, "passionate", "excited", "leverage", "I believe", "I am writing", "great fit", "looking forward", "eager", "love to", "keen to", "thrilled", "I would", hyphens used as dashes.
Output ONLY the note. No subject line, no greeting, no sign-off.
"""


async def evaluate_job_fit(job_title: str, job_description: str, profile: CandidateProfile) -> JobFitResult:
    system_prompt = _JOB_FIT_SYSTEM.format(threshold=settings.fit_threshold)
    user_message = (
        f"JOB TITLE: {job_title}\n\n"
        f"JOB DESCRIPTION:\n{job_description[:3000]}\n\n"
        f"CANDIDATE PROFILE:\n{profile.to_llm_summary()}"
    )

    try:
        response = await _client.chat.completions.create(
            model=settings.screen_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            temperature=0.0,
            max_tokens=300,
            reasoning_effort="low",
            response_format={"type": "json_object"},
        )
        raw = (response.choices[0].message.content or "{}").strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
        result = JobFitResult.model_validate_json(raw)
        logger.info("Job fit: %s | score=%.2f | match=%s | %s", job_title, result.score, result.match, result.reason)
        return result

    except (ValidationError, json.JSONDecodeError) as exc:
        logger.warning("evaluate_job_fit parse error for '%s': %s", job_title, exc)
        return JobFitResult(match=True, score=0.5, reason="LLM parse error — defaulting to match")

    except Exception as exc:
        logger.error("evaluate_job_fit API error for '%s': %s", job_title, exc)
        return JobFitResult(match=False, score=0.0, reason=f"API error: {exc}")


async def generate_cover_letter(company: str, role: str, job_description: str, profile: CandidateProfile) -> str:
    global _openai_uses

    top_skills = ", ".join(profile.expert_skills()[:6]) or profile.to_llm_summary()[:300]
    recent_exp = ""
    if profile.work_experience:
        exp = profile.work_experience[0]
        bullets = " | ".join(exp.description[:2])
        recent_exp = f"Most recent: {exp.title} at {exp.company} — {bullets}"

    user_message = (
        f"COMPANY: {company}\n"
        f"ROLE: {role}\n\n"
        f"JOB DESCRIPTION:\n{job_description[:3000]}\n\n"
        f"CANDIDATE:\n"
        f"Name: {profile.personal_info.full_name}\n"
        f"Summary: {profile.resume_summary}\n"
        f"Expert skills: {top_skills}\n"
        f"{recent_exp}"
    )

    try:
        response = await _client.chat.completions.create(
            model=settings.form_model,
            messages=[
                {"role": "system", "content": _COVER_LETTER_SYSTEM},
                {"role": "user", "content": user_message},
            ],
            temperature=0.4,
            max_tokens=260,
            reasoning_effort="low",
        )
        text = (response.choices[0].message.content or "").strip()
        logger.info("Cover letter generated for %s @ %s (%d chars)", role, company, len(text))
        return text

    except Exception as exc:
        is_rate_limit = "429" in str(exc) or "rate_limit" in str(exc).lower()

        if is_rate_limit and _openai_client and _openai_uses < _OPENAI_CAP:
            _openai_uses += 1
            logger.warning("Groq rate-limited — using OpenAI fallback (%d/%d)", _openai_uses, _OPENAI_CAP)
            try:
                oai_response = await _openai_client.chat.completions.create(
                    model="gpt-4o",
                    messages=[
                        {"role": "system", "content": _COVER_LETTER_SYSTEM},
                        {"role": "user", "content": user_message},
                    ],
                    temperature=0.5,
                    max_tokens=150,
                )
                text = (oai_response.choices[0].message.content or "").strip()
                logger.info("Cover letter (OpenAI fallback) for %s @ %s (%d chars)", role, company, len(text))
                return text
            except Exception as oai_exc:
                logger.error("OpenAI fallback failed for %s @ %s: %s", role, company, oai_exc)

        logger.error("generate_cover_letter error for %s @ %s: %s", role, company, exc)
        return (
            f"I've been building software across {', '.join(profile.expert_skills()[:3]) or 'my core stack'} — "
            f"the {role} work at {company} maps closely to what I've shipped. Happy to share specifics."
        )
