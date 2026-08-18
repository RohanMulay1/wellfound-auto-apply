"""
setup_wizard.py — interactive onboarding.

Run this once after cloning:
    python setup_wizard.py

Walks you through your personal details, resume, skills, and job search
preferences, then writes:
    .env               — API keys + search config
    data/profile.json  — your candidate profile
    data/resume.pdf     — a copy of your resume (for reference)
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, FloatPrompt, IntPrompt, Prompt

ROOT_DIR = Path(__file__).parent
DATA_DIR = ROOT_DIR / "data"

console = Console()


def _ask_list(prompt: str, example: str = "") -> list[str]:
    hint = f" (comma-separated{f', e.g. {example}' if example else ''})"
    raw = Prompt.ask(f"[bold]{prompt}[/bold]{hint}", default="")
    return [item.strip() for item in raw.split(",") if item.strip()]


def _collect_personal_info() -> dict:
    console.print(Panel("Step 1 of 7 — Personal info", style="cyan"))
    return {
        "full_name": Prompt.ask("Full name"),
        "email": Prompt.ask("Email"),
        "phone": Prompt.ask("Phone (with country code)"),
        "location": Prompt.ask("Current location (e.g. 'Bengaluru, India')"),
        "linkedin_url": Prompt.ask("LinkedIn URL", default="") or None,
        "github_url": Prompt.ask("GitHub URL", default="") or None,
        "portfolio_url": Prompt.ask("Portfolio URL", default="") or None,
    }


def _collect_resume() -> str | None:
    console.print(Panel("Step 2 of 7 — Resume", style="cyan"))
    while True:
        raw_path = Prompt.ask("Path to your resume PDF (drag & drop the file here, or paste the path)")
        src = Path(raw_path.strip('"').strip("'")).expanduser()
        if not src.exists():
            console.print(f"[red]File not found: {src}[/red]")
            if not Confirm.ask("Try again?", default=True):
                return None
            continue
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        dest = DATA_DIR / f"resume{src.suffix}"
        shutil.copy(src, dest)
        console.print(f"[green]Resume copied to {dest}[/green]")
        return str(dest)


def _collect_preferences() -> dict:
    console.print(Panel("Step 3 of 7 — Experience & preferences", style="cyan"))
    resume_summary = Prompt.ask("2-3 sentence professional summary (used in your job-fit screening)")
    years_experience = FloatPrompt.ask("Total years of professional experience", default=0.0)
    work_authorization = Prompt.ask(
        "Work authorization (e.g. 'Indian Citizen — no sponsorship needed', 'US Citizen', 'OPT', 'H1B')"
    )
    willing_to_relocate = Confirm.ask("Willing to relocate?", default=False)
    preferred_work_type = Prompt.ask(
        "Preferred work type", choices=["remote", "hybrid", "onsite", "any"], default="any"
    )
    salary_currency = Prompt.ask("Salary currency", default="INR")
    salary_min = IntPrompt.ask("Desired minimum salary (annual)", default=0)
    salary_max = IntPrompt.ask("Desired maximum salary (annual)", default=0)
    notice_period = IntPrompt.ask("Notice period (days)", default=0)
    return {
        "resume_summary": resume_summary,
        "years_total_experience": years_experience,
        "work_authorization": work_authorization,
        "willing_to_relocate": willing_to_relocate,
        "preferred_work_type": preferred_work_type,
        "desired_salary_currency": salary_currency,
        "desired_salary_min": salary_min or None,
        "desired_salary_max": salary_max or None,
        "notice_period_days": notice_period,
    }


def _collect_skills() -> list[dict]:
    console.print(Panel("Step 4 of 7 — Skills", style="cyan"))
    expert = _ask_list("Your strongest / expert-level skills", "Python, React, PostgreSQL")
    other = _ask_list("Other relevant skills", "Docker, AWS, GraphQL")
    skills = [{"name": s, "category": "technical", "proficiency": "expert"} for s in expert]
    skills += [{"name": s, "category": "technical", "proficiency": "intermediate"} for s in other]
    return skills


def _collect_experience() -> list[dict]:
    console.print(Panel("Step 5 of 7 — Work experience (leave company blank to stop)", style="cyan"))
    entries = []
    while True:
        company = Prompt.ask(f"Company #{len(entries) + 1} name", default="")
        if not company:
            break
        title = Prompt.ask("  Job title")
        start_date = Prompt.ask("  Start date (YYYY-MM)")
        is_current = Confirm.ask("  Is this your current role?", default=False)
        end_date = None if is_current else Prompt.ask("  End date (YYYY-MM)")
        console.print("  Enter achievement bullets, one per line. Empty line to finish.")
        bullets = []
        while True:
            bullet = Prompt.ask(f"    Bullet #{len(bullets) + 1}", default="")
            if not bullet:
                break
            bullets.append(bullet)
        technologies = _ask_list("  Technologies used", "LangGraph, FastAPI, Redis")
        entries.append({
            "company": company,
            "title": title,
            "start_date": start_date,
            "end_date": end_date,
            "is_current": is_current,
            "description": bullets,
            "technologies": technologies,
        })
        if not Confirm.ask("Add another role?", default=False):
            break
    return entries


def _collect_education() -> list[dict]:
    console.print(Panel("Step 6 of 7 — Education (leave institution blank to stop)", style="cyan"))
    entries = []
    while True:
        institution = Prompt.ask(f"Institution #{len(entries) + 1}", default="")
        if not institution:
            break
        degree = Prompt.ask("  Degree (e.g. Bachelor of Technology)")
        field = Prompt.ask("  Field of study")
        start_year = IntPrompt.ask("  Start year")
        is_current = Confirm.ask("  Currently enrolled?", default=False)
        end_year = None if is_current else IntPrompt.ask("  End year")
        entries.append({
            "institution": institution,
            "degree": degree,
            "field_of_study": field,
            "start_year": start_year,
            "end_year": end_year,
            "is_current": is_current,
        })
        if not Confirm.ask("Add another?", default=False):
            break
    return entries


def _collect_search_config() -> dict:
    console.print(Panel("Step 7 of 7 — Job search & API keys", style="cyan"))
    target_titles = _ask_list("Job titles you're targeting", "Software Engineer, Backend Engineer, AI Engineer")
    console.print(
        "[dim]Locations should match Wellfound's format, e.g. 'Bengaluru, India' or 'San Francisco, CA'. "
        "Leave blank to search everywhere.[/dim]"
    )
    target_locations = _ask_list("Locations you're eligible/willing to work in", "Bengaluru, India")
    max_applications = IntPrompt.ask("Max applications per run", default=50)

    console.print(
        "\n[bold]LLM setup[/bold] — this agent screens jobs and writes cover letters with Groq "
        "(free, fast). Get a free key at [link]https://console.groq.com/keys[/link]"
    )
    groq_api_key = Prompt.ask("Groq API key")
    openai_api_key = Prompt.ask(
        "OpenAI API key (optional — used only as a fallback if Groq rate-limits)", default=""
    )
    headless = Confirm.ask(
        "Run headless after the first login? (recommended: No, so you can watch/solve CAPTCHAs)",
        default=False,
    )

    return {
        "target_titles": target_titles,
        "target_locations": target_locations,
        "max_applications": max_applications,
        "groq_api_key": groq_api_key,
        "openai_api_key": openai_api_key,
        "headless": headless,
    }


def _write_env(search_config: dict) -> None:
    lines = [
        f"GROQ_API_KEY={search_config['groq_api_key']}",
        "GROQ_BASE_URL=https://api.groq.com/openai/v1",
        f"OPENAI_API_KEY={search_config['openai_api_key']}",
        "SCREEN_MODEL=llama-3.1-8b-instant",
        "FORM_MODEL=llama-3.3-70b-versatile",
        "",
        f"TARGET_TITLES={json.dumps(search_config['target_titles'])}",
        f"TARGET_LOCATIONS={json.dumps(search_config['target_locations'])}",
        f"MAX_APPLICATIONS_PER_RUN={search_config['max_applications']}",
        f"HEADLESS={search_config['headless']}",
        "FIT_THRESHOLD=0.65",
    ]
    (ROOT_DIR / ".env").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    console.print(Panel.fit(
        "[bold cyan]Wellfound Auto Apply — Setup Wizard[/bold cyan]\n"
        "This builds your personal profile and config. Nothing leaves your machine\n"
        "except calls to Groq/OpenAI (for job screening) and Wellfound (to apply).",
        border_style="cyan",
    ))

    personal_info = _collect_personal_info()
    resume_path = _collect_resume()
    preferences = _collect_preferences()
    skills = _collect_skills()
    work_experience = _collect_experience()
    education = _collect_education()
    search_config = _collect_search_config()

    profile = {
        "personal_info": personal_info,
        "resume_path": resume_path,
        "skills": skills,
        "work_experience": work_experience,
        "education": education,
        "certifications": [],
        "languages": [],
        **preferences,
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    _write_env(search_config)

    console.print(Panel.fit(
        "[bold green]Setup complete![/bold green]\n\n"
        f"  Profile saved to: {DATA_DIR / 'profile.json'}\n"
        f"  Config saved to:  {ROOT_DIR / '.env'}\n\n"
        "[bold]Next steps:[/bold]\n"
        "  1. python login.py   — log into Wellfound once\n"
        "  2. python run.py     — start applying",
        border_style="green",
    ))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[yellow]Setup cancelled.[/yellow]")
        sys.exit(1)
