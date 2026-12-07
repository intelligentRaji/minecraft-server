"""Direct unit tests for Pydantic request/decision schema validation boundaries."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mc_ai_sidecar.issues.schemas import (
    MAX_RAW_MESSAGE_LEN,
    IssueReportRequest,
    IssueTriageDecision,
    PlayerContext,
)


def _valid_context() -> PlayerContext:
    return PlayerContext(
        dimension="minecraft:overworld",
        biome="minecraft:plains",
        held_item="minecraft:air",
        health=20.0,
        game_mode="survival",
        server_version="Forge 1.20.1",
    )


@pytest.mark.parametrize(
    "bad_health",
    [
        pytest.param(float("inf"), id="inf"),
        pytest.param(float("nan"), id="nan"),
        pytest.param(-0.5, id="negative"),
    ],
)
def test_player_context_rejects_invalid_health(bad_health: float) -> None:
    with pytest.raises(ValidationError):
        PlayerContext(
            dimension="minecraft:overworld",
            biome="minecraft:plains",
            held_item="minecraft:air",
            health=bad_health,
            game_mode="survival",
            server_version="Forge 1.20.1",
        )


def test_issue_report_request_strips_valid_raw_message() -> None:
    request = IssueReportRequest(
        player_uuid="player-uuid-1",
        player_name="Wakaria",
        raw_message="   waystone teleports me underground   ",
        context=_valid_context(),
    )

    assert request.raw_message == "waystone teleports me underground"


@pytest.mark.parametrize(
    "bad_message",
    [
        pytest.param("too short", id="below-min-length"),
        pytest.param("           ", id="whitespace-only"),
        pytest.param("x" * (MAX_RAW_MESSAGE_LEN + 1), id="above-max-length"),
    ],
)
def test_issue_report_request_rejects_invalid_raw_message(bad_message: str) -> None:
    with pytest.raises(ValidationError):
        IssueReportRequest(
            player_uuid="player-uuid-1",
            player_name="Wakaria",
            raw_message=bad_message,
            context=_valid_context(),
        )


def test_issue_triage_decision_rejects_disallowed_label() -> None:
    with pytest.raises(ValidationError):
        IssueTriageDecision.model_validate(
            {
                "decision": "CREATE_NEW",
                "formatted_title": "Bug",
                "labels": ["bug", "arbitrary-label"],
            }
        )
