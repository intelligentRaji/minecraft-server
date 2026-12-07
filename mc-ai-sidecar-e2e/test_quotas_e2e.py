"""Quota enforcement, repeat caching, and SQLite restart-persistence E2E tests."""

from __future__ import annotations

from helpers.container import SidecarFactory
from helpers.fake_servers import FakeGeminiServer


def test_pre_ai_daily_request_limit_blocks_before_calling_gemini(
    start_sidecar: SidecarFactory,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_gemini.set_default_decision(
        {
            "decision": "NOT_AN_ISSUE",
            "player_guidance": "Please use /issue only for server bugs or improvement ideas.",
        }
    )
    sidecar = start_sidecar(
        ISSUE_ENABLE_BACKGROUND_SYNC="false",
        ISSUE_DAILY_REQUEST_LIMIT="1",
    )

    first = sidecar.post_issue(raw_message="first report reaching gemini ai triage")
    second = sidecar.post_issue(raw_message="second distinct report blocked by daily request cap")

    assert first.status_code == 200, f"First request failed: {first.status_code} {first.text}\n{sidecar.logs()}"
    assert second.status_code == 200, f"Second request failed: {second.status_code} {second.text}\n{sidecar.logs()}"
    assert second.json()["outcome"] == "rate_limited", f"Expected rate_limited, got {second.text}"
    assert fake_gemini.call_count == 1, f"Pre-AI cap must block before Gemini, saw {fake_gemini.call_count} calls"


def test_normalized_repeat_cache_skips_gemini_on_whitespace_and_case_repeat(
    start_sidecar: SidecarFactory,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_gemini.set_default_decision(
        {
            "decision": "NOT_AN_ISSUE",
            "player_guidance": "Please use /issue only for server bugs or improvement ideas.",
        }
    )
    sidecar = start_sidecar(
        ISSUE_ENABLE_BACKGROUND_SYNC="false",
        ISSUE_REPEAT_CACHE_TTL_SECONDS="1800",
    )

    first = sidecar.post_issue(raw_message="How do I craft a Twilight Forest portal?")
    second = sidecar.post_issue(raw_message="  how   do i craft a twilight forest portal?  ")

    assert first.status_code == 200, f"First request failed: {first.status_code} {first.text}\n{sidecar.logs()}"
    assert second.status_code == 200, f"Second request failed: {second.status_code} {second.text}\n{sidecar.logs()}"
    assert second.json() == first.json()
    assert fake_gemini.call_count == 1, "Repeat cache must reuse response with 0 extra Gemini calls"


def test_sqlite_quotas_persist_across_real_container_restart(
    start_sidecar: SidecarFactory,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_gemini.set_default_decision(
        {
            "decision": "NOT_AN_ISSUE",
            "player_guidance": "Please use /issue only for server bugs or improvement ideas.",
        }
    )
    sidecar = start_sidecar(
        ISSUE_ENABLE_BACKGROUND_SYNC="false",
        ISSUE_DAILY_REQUEST_LIMIT="1",
    )

    first = sidecar.post_issue(raw_message="initial request before restarting sidecar container")
    assert first.status_code == 200, f"Initial request failed: {first.status_code} {first.text}\n{sidecar.logs()}"
    assert fake_gemini.call_count == 1, f"Expected 1 Gemini call before restart, saw {fake_gemini.call_count}"

    sidecar.restart()

    after_restart = sidecar.post_issue(raw_message="second request after container restart must stay blocked")

    assert after_restart.status_code == 200, (
        f"Post-restart request failed: {after_restart.status_code} {after_restart.text}\n{sidecar.logs()}"
    )
    body = after_restart.json()
    assert body["outcome"] == "rate_limited", (
        f"Persisted SQLite quota must survive docker restart, got {after_restart.text}"
    )
    assert "1/24h" in body["message"], f"Expected daily request limit reason (not cooldown), got {body}"
    assert body["retry_after_seconds"] > 80000, f"Expected ~24h retry_after_seconds, got {body}"
    assert fake_gemini.call_count == 1, "No Gemini call allowed after restart while quota is exhausted"
