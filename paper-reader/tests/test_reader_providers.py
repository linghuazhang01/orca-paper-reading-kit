"""Offline model discovery, argument and result checks for the reader."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import reader_agent as agent
import reader_providers as providers

OPUS = "claude-opus-5-6"
ASTRA = "gpt-6.2-astra"


def encoded(*events: dict) -> bytes:
    return b"\n".join(json.dumps(event).encode() for event in events)


def catalog() -> dict:
    return {
        "slug": ASTRA,
        "visibility": "list",
        "supported_reasoning_levels": [{"effort": "low"}, {"effort": "xhigh"}],
        "service_tiers": [{"id": "priority"}],
        "tool_mode": "code_mode_only",
        "multi_agent_version": "v2",
        "shell_type": "unified_exec",
    }


class ProviderTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.init = {
            "type": "system",
            "subtype": "init",
            "tools": [],
            "mcp_servers": [],
            "model": OPUS,
        }
        self.result = {
            "type": "result",
            "subtype": "success",
            "fast_mode_state": "off",
            "modelUsage": {OPUS: {}},
            "result": "answer",
        }

    def test_invalid_parameters_do_not_launch(self) -> None:
        payload = {"question": "test", "filename": "source.pdf", "page": 1}
        with patch.object(agent, "_run") as run:
            for invalid in [
                {"model": "--shell"},
                {"model": []},
                {"model": None},
                {"effort": "unknown"},
                {"effort": 1},
                {"fast": 1},
                {"fast": "false"},
                {"fast": None},
                {"model": OPUS, "fast": True},
                {"model": "gemini-4-carbon"},
            ]:
                with self.subTest(invalid=invalid), self.assertRaises(agent.AgentError):
                    agent.ask(self.cwd, {**payload, **invalid})
            run.assert_not_called()

    def test_local_discovery(self) -> None:
        models = [catalog(), {**catalog(), "slug": "unexpected"}]
        claude = [{"resolvedModel": OPUS, "supportedEffortLevels": ["medium"]}]
        response = {
            "type": "control_response",
            "response": {"response": {"models": claude}},
        }
        with (
            patch.object(agent, "_cli", return_value=["fake"]),
            patch.object(providers, "claude_env", return_value={}),
            patch.object(
                agent,
                "_run",
                side_effect=[
                    (0, b"", b""),
                    (0, encoded({"models": models}), b""),
                    (0, encoded({"loggedIn": True}), b""),
                    (0, encoded(response), b""),
                ],
            ) as run,
        ):
            data = agent.model_options()
        self.assertEqual(
            {"model": agent.MODEL, "effort": "high", "fast": True}, data["defaults"]
        )
        self.assertEqual(4, run.call_count)
        rows = {row["id"]: row for row in data["models"]}
        self.assertNotIn("unexpected", rows)
        self.assertEqual(["low", "xhigh"], rows[ASTRA]["efforts"])
        self.assertTrue(rows[ASTRA]["fast"])
        self.assertEqual(["medium"], rows[OPUS]["efforts"])
        self.assertFalse(rows[OPUS]["fast"])
        self.assertFalse(rows[agent.MODEL]["available"])
        self.assertFalse(rows["gemini-4-neon"]["available"])
        self.assertTrue(rows["gemini-4-neon"]["reason"])

    def test_provider_failures_are_separate_and_sanitized(self) -> None:
        with (
            patch.object(agent, "_cli", return_value=["fake"]),
            patch.object(providers, "claude_env", return_value={}),
            patch.object(
                agent,
                "_run",
                side_effect=[
                    subprocess.TimeoutExpired("private-path", 1),
                    (1, b"", b"private-path"),
                ],
            ),
        ):
            rows = {row["id"]: row for row in agent.model_options()["models"]}
        self.assertIn("超时", rows[ASTRA]["reason"])
        self.assertIn("claude auth login", rows[OPUS]["reason"])
        self.assertNotIn("private-path", str(rows))

    def test_codex_override(self) -> None:
        choice = providers.Choice(ASTRA, "low", False)
        with patch.object(agent, "codex_models", return_value={ASTRA: catalog()}):
            cmd = agent._command(["codex"], self.cwd, choice)
            with self.assertRaisesRegex(agent.AgentError, "推理强度"):
                agent._command(
                    ["codex"], self.cwd, providers.Choice(ASTRA, "medium", True)
                )
        self.assertIn('service_tier="default"', cmd)
        self.assertNotIn('service_tier="priority"', cmd)
        self.assertIn('model_reasoning_effort="low"', cmd)
        self.assertEqual(ASTRA, cmd[cmd.index("--model") + 1])
        models = json.loads((self.cwd / "models.json").read_text())["models"]
        self.assertEqual([ASTRA], [m["slug"] for m in models])
        self.assertEqual("disabled", models[0]["shell_type"])
        with self.assertRaisesRegex(agent.AgentError, "模型"):
            agent._answer(
                0, encoded({"type": "turn.started", "model": "other"}), b"", ASTRA
            )

    def test_claude_uses_only_specific_model_and_stdin(self) -> None:
        data = {
            "question": "synthetic question",
            "filename": "source.pdf",
            "page": 1,
            "model": OPUS,
            "effort": "medium",
            "fast": False,
            "note": "private",
        }
        record = {OPUS: {"supportedEffortLevels": ["medium"]}}
        with (
            patch.object(agent, "_cli", return_value=["claude"]),
            patch.object(providers, "claude_models", return_value=record),
            patch.object(agent, "claude_env", return_value={}),
            patch.object(agent, "_pages", return_value=["synthetic page"]),
            patch.object(
                agent, "_run", return_value=(0, encoded(self.init, self.result), b"")
            ) as run,
        ):
            self.assertEqual("answer", agent.ask(self.cwd, data))
        cmd = run.call_args.args[0]
        self.assertEqual(OPUS, cmd[cmd.index("--model") + 1])
        self.assertEqual("medium", cmd[cmd.index("--effort") + 1])
        self.assertEqual("", cmd[cmd.index("--tools") + 1])
        for flag in [
            "--safe-mode",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--disable-slash-commands",
            "--restricted",
        ]:
            self.assertIn(flag, cmd)
        self.assertNotIn("--fallback-model", cmd)
        self.assertNotIn(data["question"], str(cmd))
        prompt = json.loads(run.call_args.kwargs["prompt"])
        self.assertEqual(data["question"], prompt["question"])
        self.assertTrue({"note", "effort", "model", "fast"}.isdisjoint(prompt))

    def test_no_effort(self) -> None:
        with patch.object(
            providers, "claude_models", return_value={OPUS: {"resolvedModel": OPUS}}
        ):
            choice = providers.Choice(OPUS, "", False)
            cmd = providers.claude_command(
                MagicMock(), ["claude"], self.cwd, choice, "test"
            )
            self.assertNotIn("--effort", cmd)

    def test_reject_tool_or_fallback(self) -> None:
        choice = providers.Choice(OPUS, "medium", False)
        for events in [
            [{**self.init, "tools": ["Read"]}, self.result],
            [{**self.init, "mcp_servers": ["local"]}, self.result],
            [self.init, {**self.result, "modelUsage": {"other": {}}}],
            [self.init, {**self.result, "fast_mode_state": "on"}],
            [
                self.init,
                {
                    "type": "assistant",
                    "message": {"model": OPUS, "content": [{"type": "tool_use"}]},
                },
                self.result,
            ],
        ]:
            with self.assertRaises(agent.AgentError):
                providers.claude_answer(choice, 0, encoded(*events), b"")
