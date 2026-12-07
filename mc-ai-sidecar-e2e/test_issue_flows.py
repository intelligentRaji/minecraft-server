"""End-to-end /api/v1/issues flows inside the real mc-ai-sidecar Docker container."""

from __future__ import annotations

from helpers.container import SidecarFactory
from helpers.fake_servers import FakeGeminiServer, FakeGitHubServer


def test_create_new_issue_formats_body_and_writes_through_to_index(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_gemini.enqueue_decision(
        {
            "decision": "CREATE_NEW",
            "formatted_title": "Waystone teleport places player underground",
            "summary": "Using a warp stone in Twilight Forest drops the player under solid blocks.",
            "details": ["Occurred in firefly forest biome.", "Player suffocated in survival mode."],
            "labels": ["bug"],
        }
    )
    sidecar = start_sidecar()

    resp = sidecar.post_issue()

    assert resp.status_code == 200, f"POST /api/v1/issues failed: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    body = resp.json()
    assert body["outcome"] == "created", f"Expected created outcome, got {body}"
    assert body["issue_number"] == 100
    assert body["url"] == "https://github.com/test-org/test-repo/issues/100"
    assert len(fake_github.created_issues) == 1
    created = fake_github.created_issues[0]
    assert set(created["labels"]) == {"bug", "player-report"}
    assert "## Server & Player Data" in created["body"]
    assert "Coordinates" not in created["body"]
    assert sidecar.get("/health").json()["indexed_issues"] == 1


def test_semantic_duplicate_retrieves_indexed_issue_verifies_live_status_and_posts_comment(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_github.seed_issue(
        14,
        title="Waystone teleport in Twilight Forest drops player underground",
        body="Warping to a Twilight Forest waystone suffocates the player inside terrain.",
        labels=("bug", "in-progress"),
    )
    fake_github.seed_comment(14, author="server-admin", body="Fix scheduled for next restart.")
    fake_gemini.enqueue_decision(
        {
            "decision": "DUPLICATE_FOUND",
            "duplicate_issue_number": 14,
            "duplicate_explanation": "This matches existing Twilight Forest waystone bug #14.",
        }
    )
    sidecar = start_sidecar()

    resp = sidecar.post_issue(raw_message="teleporting with warp stone in twilight forest puts me inside blocks")

    assert resp.status_code == 200, f"POST /api/v1/issues failed: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    body = resp.json()
    assert body["outcome"] == "duplicate", f"Expected duplicate outcome, got {body}"
    assert body["issue_number"] == 14
    assert "Fix scheduled for next restart." in body["status_summary"]
    assert fake_gemini.call_count == 1
    assert "#14" in fake_gemini.received_prompts[0], "Real FastEmbed + sqlite-vec must retrieve #14 for ADK prompt"
    assert len(fake_github.created_comments) == 1
    assert fake_github.created_comments[0][0] == 14
    assert fake_github.created_issues == []


def test_duplicate_comment_deduplicated_for_same_player(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_github.seed_issue(14, title="Waystone underground bug", body="Suffocating on warp.")
    fake_gemini.set_default_decision(
        {
            "decision": "DUPLICATE_FOUND",
            "duplicate_issue_number": 14,
            "duplicate_explanation": "Already tracked in #14.",
        }
    )
    sidecar = start_sidecar()

    first = sidecar.post_issue(raw_message="waystone teleport underground bug first report")
    second = sidecar.post_issue(raw_message="waystone teleport underground bug second phrasing")

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["outcome"] == "duplicate"
    assert len(fake_github.created_comments) == 1, "Same player must only post 1 occurrence comment per issue"


def test_deleted_github_issue_410_prunes_index_and_falls_back_to_create_new(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_github.seed_issue(33, title="Deleted waystone issue", body="Old deleted report.")
    sidecar = start_sidecar()
    fake_github.delete_issue(33)
    fake_gemini.enqueue_decision(
        {
            "decision": "DUPLICATE_FOUND",
            "duplicate_issue_number": 33,
            "formatted_title": "Recreated waystone bug",
            "summary": "Waystone drops player underground.",
            "details": ["Reproduced after #33 was deleted."],
            "labels": ["bug"],
        }
    )

    resp = sidecar.post_issue(raw_message="waystone drops me underground after deleting old issue")

    assert resp.status_code == 200, f"410 fallback failed: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    body = resp.json()
    assert body["outcome"] == "created", f"410 Gone must fall back to CREATE_NEW, got {body}"
    assert len(fake_github.created_issues) == 1
    # Deleted #33 pruned and replaced by the newly created issue -> count stays 1.
    assert sidecar.get("/health").json()["indexed_issues"] == 1


def test_not_an_issue_returns_guidance_without_github_writes(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_gemini.enqueue_decision(
        {
            "decision": "NOT_AN_ISSUE",
            "player_guidance": "Please use /issue only for server bugs or improvement ideas.",
        }
    )
    sidecar = start_sidecar()

    resp = sidecar.post_issue(raw_message="how do I defeat the twilight lich boss in this modpack?")

    assert resp.status_code == 200, f"Unexpected status: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    body = resp.json()
    assert body["outcome"] == "not_an_issue"
    assert "/ask" not in body["message"]
    assert fake_github.created_issues == []
    assert fake_github.created_comments == []


def test_fast_path_duplicate_bypasses_gemini_for_close_open_match(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> None:
    fake_github.seed_issue(
        14,
        title="Waystone teleport in Twilight Forest drops player underground",
        body="Waystone teleport in Twilight Forest drops player underground and causes suffocation.",
    )
    sidecar = start_sidecar(ISSUE_FAST_DUPLICATE_MAX_DISTANCE="0.25")

    resp = sidecar.post_issue(
        raw_message="Waystone teleport in Twilight Forest drops player underground and causes suffocation"
    )

    assert resp.status_code == 200, f"Fast-path duplicate failed: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    body = resp.json()
    assert body["outcome"] == "duplicate", f"Expected fast-path duplicate, got {body}"
    assert body["issue_number"] == 14
    assert fake_gemini.call_count == 0, f"Fast-path duplicate must spend 0 Gemini calls, saw {fake_gemini.call_count}"
