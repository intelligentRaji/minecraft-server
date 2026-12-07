"""Hermetic local HTTP mock servers for GitHub REST API and Gemini generateContent API."""

from __future__ import annotations

import json
import re
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Literal
from urllib.parse import urlparse

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUE_LIST_RE = re.compile(r"^/repos/[^/]+/[^/]+/issues$")
ISSUE_ITEM_RE = re.compile(r"^/repos/[^/]+/[^/]+/issues/(\d+)$")
ISSUE_COMMENTS_RE = re.compile(r"^/repos/[^/]+/[^/]+/issues/(\d+)/comments$")
INSTALLATION_TOKEN_RE = re.compile(r"^/app/installations/(\d+)/access_tokens$")

type GitHubRouteKind = Literal["list", "item", "comments"]

DEFAULT_GITHUB_APP_ID = "123456"
DEFAULT_GITHUB_APP_INSTALLATION_ID = "987654"


def generate_ephemeral_github_app_keypair() -> tuple[bytes, bytes]:
    """Generate an ephemeral RSA-2048 PEM keypair for E2E GitHub App JWT signing."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class _GitHubState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    next_number: int = 100
    etag_version: int = 1
    issues: dict[int, dict[str, Any]] = field(default_factory=dict)
    comments: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    deleted_numbers: set[int] = field(default_factory=set)
    created_issues: list[dict[str, Any]] = field(default_factory=list)
    created_comments: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    list_requests: list[dict[str, str | None]] = field(default_factory=list)
    token_requests: list[dict[str, Any]] = field(default_factory=list)
    valid_tokens: set[str] = field(default_factory=set)
    token_counter: int = 0
    route_errors: dict[tuple[str, GitHubRouteKind], tuple[int, dict[str, Any]]] = field(default_factory=dict)


class FakeGitHubServer:
    """In-process HTTP server emulating GitHub App auth and Issues REST endpoints."""

    def __init__(
        self,
        *,
        repo: str = "test-org/test-repo",
        app_id: str = DEFAULT_GITHUB_APP_ID,
        installation_id: str = DEFAULT_GITHUB_APP_INSTALLATION_ID,
        app_public_key_pem: bytes | None = None,
    ) -> None:
        self._repo = repo
        self._app_id = app_id
        self._installation_id = installation_id
        self._app_public_key_pem = app_public_key_pem
        self._state = _GitHubState()
        self._server = ThreadingHTTPServer(("0.0.0.0", 0), self._make_handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._started = False

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def container_base_url(self) -> str:
        return f"http://host.docker.internal:{self.port}"

    def start(self) -> None:
        self._thread.start()
        self._started = True

    def close(self) -> None:
        try:
            if self._started:
                self._server.shutdown()
                self._thread.join(timeout=5.0)
        finally:
            self._server.server_close()

    def reset(self) -> None:
        with self._state.lock:
            self._state.next_number = 100
            self._state.etag_version = 1
            self._state.issues.clear()
            self._state.comments.clear()
            self._state.deleted_numbers.clear()
            self._state.created_issues.clear()
            self._state.created_comments.clear()
            self._state.list_requests.clear()
            self._state.token_requests.clear()
            self._state.route_errors.clear()

    def set_route_error(
        self,
        method: str,
        route: GitHubRouteKind,
        status_code: int,
        payload: dict[str, Any],
    ) -> None:
        with self._state.lock:
            self._state.route_errors[(method.upper(), route)] = (status_code, payload)

    def seed_issue(
        self,
        number: int,
        *,
        title: str,
        body: str = "",
        state: str = "open",
        state_reason: str | None = None,
        labels: tuple[str, ...] = ("bug",),
        updated_at: str | None = None,
    ) -> None:
        resolved_updated_at = _utc_now_iso() if updated_at is None else updated_at
        with self._state.lock:
            self._state.deleted_numbers.discard(number)
            self._state.issues[number] = {
                "number": number,
                "title": title,
                "body": body,
                "state": state,
                "state_reason": state_reason,
                "labels": [{"name": label} for label in labels],
                "html_url": f"https://github.com/{self._repo}/issues/{number}",
                "updated_at": resolved_updated_at,
            }
            self._state.next_number = max(self._state.next_number, number + 1)
            self._state.etag_version += 1

    def seed_comment(
        self,
        issue_number: int,
        *,
        author: str,
        body: str,
        created_at: str | None = None,
    ) -> None:
        resolved_created_at = _utc_now_iso() if created_at is None else created_at
        with self._state.lock:
            self._state.comments.setdefault(issue_number, []).append(
                {
                    "id": len(self._state.comments.get(issue_number, [])) + 1,
                    "user": {"login": author},
                    "body": body,
                    "created_at": resolved_created_at,
                }
            )

    def delete_issue(self, issue_number: int) -> None:
        with self._state.lock:
            self._state.issues.pop(issue_number, None)
            self._state.deleted_numbers.add(issue_number)
            self._state.etag_version += 1

    @property
    def created_issues(self) -> list[dict[str, Any]]:
        with self._state.lock:
            return list(self._state.created_issues)

    @property
    def created_comments(self) -> list[tuple[int, dict[str, Any]]]:
        with self._state.lock:
            return list(self._state.created_comments)

    @property
    def list_requests(self) -> list[dict[str, str | None]]:
        with self._state.lock:
            return list(self._state.list_requests)

    @property
    def token_requests(self) -> list[dict[str, Any]]:
        with self._state.lock:
            return list(self._state.token_requests)

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        state = self._state
        repo = self._repo
        app_id = self._app_id
        installation_id = self._installation_id
        app_public_key_pem = self._app_public_key_pem

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                _ = (format, args)

            def _send_json(
                self,
                status: int,
                payload: object | None,
                *,
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                body = b"" if payload is None else json.dumps(payload).encode("utf-8")
                self.send_response(status)
                if payload is not None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for key, value in (extra_headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def _read_json_body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                parsed: dict[str, Any] = json.loads(raw.decode("utf-8"))
                return parsed

            def _require_installation_token(self) -> bool:
                if app_public_key_pem is None:
                    return True
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer "):
                    self._send_json(401, {"message": "Missing installation bearer token"})
                    return False
                token = auth.removeprefix("Bearer ").strip()
                with state.lock:
                    is_valid = token in state.valid_tokens
                if not is_valid:
                    self._send_json(401, {"message": "Invalid or unminted installation token"})
                    return False
                return True

            def do_GET(self) -> None:
                path = urlparse(self.path).path
                if not self._require_installation_token():
                    return
                if ISSUE_LIST_RE.match(path):
                    with state.lock:
                        if_none_match = self.headers.get("If-None-Match")
                        state.list_requests.append({"if_none_match": if_none_match, "path": self.path})
                        injected_error = state.route_errors.get(("GET", "list"))
                        if injected_error is not None:
                            self._send_json(injected_error[0], injected_error[1])
                            return
                        current_etag = f'W/"v{state.etag_version}"'
                        if if_none_match == current_etag:
                            self._send_json(304, None, extra_headers={"ETag": current_etag})
                            return
                        items = [state.issues[num] for num in sorted(state.issues)]
                    self._send_json(200, items, extra_headers={"ETag": current_etag})
                    return

                item_match = ISSUE_ITEM_RE.match(path)
                if item_match:
                    number = int(item_match.group(1))
                    with state.lock:
                        injected_error = state.route_errors.get(("GET", "item"))
                        if injected_error is not None:
                            self._send_json(injected_error[0], injected_error[1])
                            return
                        if number in state.deleted_numbers:
                            self._send_json(410, {"message": "This issue was deleted", "status": "410"})
                            return
                        issue = state.issues.get(number)
                    if issue is None:
                        self._send_json(404, {"message": "Not Found"})
                        return
                    self._send_json(200, issue)
                    return

                comments_match = ISSUE_COMMENTS_RE.match(path)
                if comments_match:
                    number = int(comments_match.group(1))
                    with state.lock:
                        injected_error = state.route_errors.get(("GET", "comments"))
                        if injected_error is not None:
                            self._send_json(injected_error[0], injected_error[1])
                            return
                        comments = list(state.comments.get(number, []))
                    self._send_json(200, comments)
                    return

                self._send_json(404, {"message": "Unknown mock GitHub route"})

            def do_POST(self) -> None:
                path = urlparse(self.path).path
                payload = self._read_json_body()

                token_match = INSTALLATION_TOKEN_RE.match(path)
                if token_match:
                    requested_installation_id = token_match.group(1)
                    if requested_installation_id != installation_id:
                        self._send_json(404, {"message": "Unknown installation ID"})
                        return
                    auth = self.headers.get("Authorization", "")
                    if not auth.startswith("Bearer "):
                        self._send_json(401, {"message": "Missing GitHub App JWT"})
                        return
                    raw_jwt = auth.removeprefix("Bearer ").strip()
                    if app_public_key_pem is not None:
                        try:
                            claims = jwt.decode(raw_jwt, app_public_key_pem, algorithms=["RS256"])
                        except jwt.InvalidTokenError as err:
                            self._send_json(401, {"message": f"Invalid GitHub App JWT: {err}"})
                            return
                        if str(claims.get("iss")) != app_id:
                            self._send_json(401, {"message": "GitHub App JWT issuer mismatch"})
                            return
                    with state.lock:
                        state.token_counter += 1
                        minted_token = f"ghs_e2e_{state.token_counter}"
                        state.valid_tokens.add(minted_token)
                        state.token_requests.append(payload)
                    expires_at = (datetime.now(UTC) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    self._send_json(201, {"token": minted_token, "expires_at": expires_at})
                    return

                if not self._require_installation_token():
                    return

                if ISSUE_LIST_RE.match(path):
                    with state.lock:
                        injected_error = state.route_errors.get(("POST", "list"))
                        if injected_error is not None:
                            self._send_json(injected_error[0], injected_error[1])
                            return
                        number = state.next_number
                        state.next_number += 1
                        labels = [{"name": str(lbl)} for lbl in payload.get("labels", [])]
                        created = {
                            "number": number,
                            "title": str(payload.get("title", "")),
                            "body": str(payload.get("body", "")),
                            "state": "open",
                            "state_reason": None,
                            "labels": labels,
                            "html_url": f"https://github.com/{repo}/issues/{number}",
                            "updated_at": _utc_now_iso(),
                        }
                        state.issues[number] = created
                        state.created_issues.append(payload)
                        state.etag_version += 1
                    self._send_json(201, created)
                    return

                comments_match = ISSUE_COMMENTS_RE.match(path)
                if comments_match:
                    number = int(comments_match.group(1))
                    with state.lock:
                        injected_error = state.route_errors.get(("POST", "comments"))
                        if injected_error is not None:
                            self._send_json(injected_error[0], injected_error[1])
                            return
                        comment_id = len(state.comments.get(number, [])) + 1
                        comment = {
                            "id": comment_id,
                            "user": {"login": "sidecar-bot"},
                            "body": str(payload.get("body", "")),
                            "created_at": _utc_now_iso(),
                        }
                        state.comments.setdefault(number, []).append(comment)
                        state.created_comments.append((number, payload))
                    self._send_json(201, comment)
                    return

                self._send_json(404, {"message": "Unknown mock GitHub POST route"})

        return _Handler


@dataclass
class _GeminiState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    queued_responses: deque[tuple[int, dict[str, Any], bool]] = field(default_factory=deque)
    default_decision: dict[str, Any] = field(
        default_factory=lambda: {
            "decision": "NOT_AN_ISSUE",
            "player_guidance": "Please use /issue only for server bugs or improvement ideas.",
        }
    )
    received_prompts: list[str] = field(default_factory=list)
    received_payloads: list[dict[str, Any]] = field(default_factory=list)


class FakeGeminiServer:
    """In-process HTTP server emulating Gemini generateContent for real google-adk + google-genai."""

    def __init__(self) -> None:
        self._state = _GeminiState()
        self._server = ThreadingHTTPServer(("0.0.0.0", 0), self._make_handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._started = False

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def container_base_url(self) -> str:
        return f"http://host.docker.internal:{self.port}"

    def start(self) -> None:
        self._thread.start()
        self._started = True

    def close(self) -> None:
        try:
            if self._started:
                self._server.shutdown()
                self._thread.join(timeout=5.0)
        finally:
            self._server.server_close()

    def reset(self) -> None:
        with self._state.lock:
            self._state.queued_responses.clear()
            self._state.received_prompts.clear()
            self._state.received_payloads.clear()

    def enqueue_decision(self, decision: dict[str, Any]) -> None:
        with self._state.lock:
            self._state.queued_responses.append((200, decision, True))

    def enqueue_error(self, status_code: int, payload: dict[str, Any]) -> None:
        with self._state.lock:
            self._state.queued_responses.append((status_code, payload, False))

    def set_default_decision(self, decision: dict[str, Any]) -> None:
        with self._state.lock:
            self._state.default_decision = decision

    @property
    def received_prompts(self) -> list[str]:
        with self._state.lock:
            return list(self._state.received_prompts)

    @property
    def received_payloads(self) -> list[dict[str, Any]]:
        with self._state.lock:
            return list(self._state.received_payloads)

    @property
    def call_count(self) -> int:
        with self._state.lock:
            return len(self._state.received_prompts)

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        state = self._state

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                _ = (format, args)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload: dict[str, Any] = json.loads(raw.decode("utf-8"))

                prompt_parts: list[str] = []
                for content in payload.get("contents", []):
                    for part in content.get("parts", []):
                        text = part.get("text")
                        if isinstance(text, str):
                            prompt_parts.append(text)
                joined_prompt = "\n".join(prompt_parts)

                with state.lock:
                    state.received_prompts.append(joined_prompt)
                    state.received_payloads.append(payload)
                    if state.queued_responses:
                        status_code, body_data, is_decision = state.queued_responses.popleft()
                    else:
                        status_code, body_data, is_decision = 200, dict(state.default_decision), True

                if is_decision:
                    response_payload: dict[str, Any] = {
                        "candidates": [
                            {
                                "content": {
                                    "role": "model",
                                    "parts": [{"text": json.dumps(body_data)}],
                                },
                                "finishReason": "STOP",
                            }
                        ],
                        "usageMetadata": {
                            "promptTokenCount": 50,
                            "candidatesTokenCount": 25,
                            "totalTokenCount": 75,
                        },
                    }
                else:
                    response_payload = body_data

                encoded = json.dumps(response_payload).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        return _Handler
