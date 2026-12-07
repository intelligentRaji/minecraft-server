"""Google ADK IssueReporterAgent for duplicate triage and structured report formatting."""

from __future__ import annotations

import re
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types as genai_types
from pydantic import ValidationError

from mc_ai_sidecar.issues.index import IssueSearchHits
from mc_ai_sidecar.issues.schemas import IssueReportRequest, IssueTriageDecision

ADK_APP_NAME = "mc-ai-sidecar"
ADK_AGENT_NAME = "IssueReporterAgent"
TRIAGE_PROMPT_PATH = Path(__file__).parent / "prompts" / "triage_system.md"
PLAYER_REPORT_CLOSING_TAG_RE = re.compile(r"</player_report>", re.IGNORECASE)


@lru_cache(maxsize=1)
def load_triage_instruction() -> str:
    """Load the Markdown system instruction for IssueReporterAgent once from disk."""
    return TRIAGE_PROMPT_PATH.read_text(encoding="utf-8").strip()


class IssueTriageError(RuntimeError):
    """Raised when the ADK triage agent cannot run or returns an invalid decision."""


class IssueTriager(Protocol):
    """Protocol for triaging a player issue report against top-K existing candidate issues."""

    async def triage(self, request: IssueReportRequest, candidates: IssueSearchHits) -> IssueTriageDecision: ...


def build_triage_prompt(request: IssueReportRequest, candidates: IssueSearchHits) -> str:
    """Build an injection-hardened user prompt combining untrusted player text and top-K candidates."""
    safe_report = PLAYER_REPORT_CLOSING_TAG_RE.sub("&lt;/player_report&gt;", request.raw_message)

    if candidates:
        candidate_lines = [
            (
                f"- #{hit.issue.issue_number} [{hit.issue.state}] "
                f"(labels: {', '.join(hit.issue.labels) or 'none'}) "
                f"{hit.issue.title} — {hit.issue.body_summary}"
            )
            for hit in candidates
        ]
        candidates_block = "\n".join(candidate_lines)
    else:
        candidates_block = "(none)"

    return "\n".join(
        [
            f"Category Hint: {request.category_hint or 'unspecified'}",
            "",
            "<player_report>",
            safe_report,
            "</player_report>",
            "",
            "<existing_issues>",
            candidates_block,
            "</existing_issues>",
        ]
    )


class AdkIssueReporterAgent:
    """Google ADK LlmAgent runner producing strictly typed IssueTriageDecision outputs."""

    def __init__(self, *, model_name: str, api_key: str) -> None:
        self._model_name = model_name
        self._api_key = api_key.strip()
        self._runner: InMemoryRunner | None = None

    def _ensure_api_key_configured(self) -> None:
        if not self._api_key:
            raise IssueTriageError("Gemini API key is not configured.")

    def _get_runner(self) -> InMemoryRunner:
        if self._runner is None:
            agent = LlmAgent(
                name=ADK_AGENT_NAME,
                model=self._model_name,
                instruction=load_triage_instruction(),
                output_schema=IssueTriageDecision,
                disallow_transfer_to_parent=True,
                disallow_transfer_to_peers=True,
            )
            self._runner = InMemoryRunner(agent=agent, app_name=ADK_APP_NAME)
        return self._runner

    async def triage(self, request: IssueReportRequest, candidates: IssueSearchHits) -> IssueTriageDecision:
        """Run an isolated single-turn ADK session and parse its structured IssueTriageDecision."""
        self._ensure_api_key_configured()
        runner = self._get_runner()

        user_id = f"player-{request.player_uuid}"
        session_id = f"issue-{uuid.uuid4().hex}"
        await runner.session_service.create_session(
            app_name=ADK_APP_NAME,
            user_id=user_id,
            session_id=session_id,
        )

        prompt_text = build_triage_prompt(request, candidates)
        message = genai_types.Content(role="user", parts=[genai_types.Part(text=prompt_text)])

        final_text: str | None = None
        try:
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=message,
            ):
                if event.content and event.content.parts:
                    text_parts = [part.text for part in event.content.parts if part.text]
                    if text_parts:
                        final_text = "".join(text_parts)
        except Exception as err:
            raise IssueTriageError(f"ADK triage execution failed: {err}") from err
        finally:
            await runner.session_service.delete_session(
                app_name=ADK_APP_NAME,
                user_id=user_id,
                session_id=session_id,
            )

        if not final_text:
            raise IssueTriageError("ADK triage agent returned an empty response.")

        try:
            return IssueTriageDecision.model_validate_json(final_text)
        except ValidationError as err:
            raise IssueTriageError(f"ADK triage agent returned invalid decision JSON: {err}") from err
