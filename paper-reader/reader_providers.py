"""Allowlisted reader models and the tool-free Claude Code adapter."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

MODEL = "gpt-6.3-astra"
EFFORTS = ("low", "medium", "high", "xhigh")
DISABLED = (
    "shell_tool",
    "unified_exec",
    "shell_snapshot",
    "browser_use",
    "computer_use",
    "view_image",
    "apps",
    "plugins",
    "hooks",
    "image_generation",
    "multi_agent",
    "multi_agent_v2",
    "goals",
    "tool_search",
    "code_mode",
    "code_mode_only",
    "memories",
    "js_repl",
    "sleep_tool",
)

CODEX = {
    MODEL: "GPT-6.3 Astra",
    "gpt-6.2-astra": "GPT-6.2 Astra",
    "gpt-6-astra": "GPT-6 Astra",
    "gpt-6.2-sol": "GPT-6.2 Sol",
}
CLAUDE = {
    "claude-opus-5-6": "Claude Opus 5.6",
    "claude-sonnet-5-6": "Claude Sonnet 5.6",
    "claude-fable-5-2": "Claude Fable 5.2",
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-haiku-5-5": "Claude Haiku 5.5",
}
GEMINI = {"gemini-4-carbon": "Gemini Carbon", "gemini-4-neon": "Gemini Neon"}
LOGIN = "Codex 需要登录或重新授权。请在终端运行 codex login 后重试。"
CLAUDE_LOGIN = "Claude 需要登录或重新授权，请在终端运行 claude auth login。"
Run = Callable[..., tuple[int, bytes, bytes]]


class AgentError(RuntimeError):
    """Only curated messages may reach the HTTP response."""


@dataclass(frozen=True)
class Choice:
    model: str = MODEL
    effort: str = "high"
    fast: bool = True

    @classmethod
    def parse(cls, payload: dict) -> Choice:
        model = payload.get("model", MODEL)
        if not isinstance(model, str) or model not in (*CODEX, *CLAUDE, *GEMINI):
            raise AgentError("未知或不允许的问答模型。")
        if model in GEMINI:
            raise AgentError(gemini_reason())
        effort = payload.get("effort", "high")
        fast = payload.get("fast", model in CODEX)
        if effort not in (*EFFORTS, ""):
            raise AgentError("无效的推理强度。")
        if type(fast) is not bool or (fast and model not in CODEX):
            raise AgentError("Fast 参数无效或模型不支持 Fast。")
        return cls(model, effort, fast)

    def validate(self, option: dict) -> None:
        if not option["available"]:
            raise AgentError(option["reason"])
        if self.effort not in (option["efforts"] or [""]):
            raise AgentError("所选模型不支持该推理强度。")
        if self.fast and not option["fast"]:
            raise AgentError("所选模型不支持 Fast。")


def gemini_reason() -> str:
    if shutil.which("agy"):
        return "Antigravity CLI 无法保证禁用所有工具和会话保存，已停用 Gemini。"
    if shutil.which("gemini"):
        return "尚未验证此 Gemini CLI 的无工具隔离和临时会话支持。"
    return "未找到 Antigravity 或 Gemini CLI。"


def option(
    provider: str,
    model: str,
    label: str,
    reason: str = "",
    levels: tuple | list = (),
    fast: bool = False,
) -> dict:
    return {
        "id": model,
        "label": label,
        "provider": provider,
        "available": not reason,
        "reason": reason,
        "efforts": [e for e in EFFORTS if e in levels],
        "fast": fast,
    }


def codex_option(model: str, record: dict) -> dict:
    if not {"tool_mode", "shell_type", "multi_agent_version"} <= record.keys():
        return option(
            "Codex", model, CODEX[model], "Codex CLI 缺少模型或工具隔离支持。"
        )
    levels = [r["effort"] for r in record["supported_reasoning_levels"]]
    fast = any(t["id"] == "priority" for t in record.get("service_tiers", []))
    return option("Codex", model, CODEX[model], levels=levels, fast=fast)


def codex_models(run: Run, cli: list[str], cwd: Path) -> dict:
    if run([*cli, "login", "status"], cwd, 5)[0]:
        raise AgentError(LOGIN)
    code, out, _ = run([*cli, "debug", "models", "--bundled"], cwd, 5)
    if code:
        raise AgentError("Codex CLI 无法读取内置模型目录，请检查版本。")
    return {
        m["slug"]: m
        for m in json.loads(out)["models"]
        if m["slug"] in CODEX and m.get("visibility") == "list"
    }


def claude_env() -> dict[str, str]:
    # macOS keychain login needs USER. Import only the user's existing proxy
    # route, never arbitrary settings, shell hooks, API endpoints or keys.
    env = {"USER": os.environ.get("USER") or Path.home().name}
    path = Path.home() / ".claude" / "settings.json"
    if path.exists():
        values = json.loads(path.read_text(encoding="utf-8")).get("env", {})
        for key in ("HTTP_PROXY", "HTTPS_PROXY"):
            if isinstance(values.get(key), str):
                env[key] = values[key]
    return env


def claude_base(cli: list[str]) -> list[str]:
    return [
        *cli,
        "--safe-mode",
        "--restricted",
        "--setting-sources",
        "",
        "-p",
        "--tools",
        "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--permission-mode",
        "dontAsk",
        "--settings",
        '{"disableAllHooks":true,"autoMemoryEnabled":false,"fastMode":false}',
        "--output-format",
        "stream-json",
        "--verbose",
    ]


def claude_models(run: Run, cli: list[str], cwd: Path) -> dict:
    env = claude_env()
    code, out, _ = run(
        [*cli, "--safe-mode", "--setting-sources", "", "auth", "status"],
        cwd,
        5,
        extra_env=env,
    )
    if code or json.loads(out).get("loggedIn") is not True:
        raise AgentError(CLAUDE_LOGIN)
    # Local control handshake only. No user turn or paper data.
    init = b'{"type":"control_request","request_id":"1","request":{"subtype":"initialize"}}\n'
    code, out, _ = run(
        [*claude_base(cli), "--input-format", "stream-json"],
        cwd,
        5,
        prompt=init,
        extra_env=env,
    )
    if not code:
        for event in map(json.loads, out.splitlines()):
            if event["type"] == "control_response":
                records = event["response"]["response"]["models"]
                return {
                    m["resolvedModel"]: m
                    for m in records
                    if m.get("resolvedModel") in CLAUDE
                }
    raise AgentError("Claude CLI 无法确认模型和隔离能力，请检查版本。")


def claude_option(model: str, record: dict) -> dict:
    # A model may advertise Fast but the CLI can silently turn it off mid-turn.
    reason = "" if record else "当前 Claude CLI 未列出此模型。"
    return option(
        "Claude", model, CLAUDE[model], reason, record.get("supportedEffortLevels", [])
    )


def options(run: Run, cli_for: Callable, cwd: Path) -> dict:
    models = []
    for provider, labels, discover, describe in (
        ("Codex", CODEX, codex_models, codex_option),
        ("Claude", CLAUDE, claude_models, claude_option),
    ):
        try:
            records = discover(
                run, cli_for(cwd / "empty" / "probe", provider.lower()), cwd
            )
            rows = [describe(key, records.get(key, {})) for key in labels]
        except AgentError as exc:
            rows = [option(provider, k, v, str(exc)) for k, v in labels.items()]
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            subprocess.TimeoutExpired,
        ):
            rows = [
                option(provider, k, v, f"{provider} CLI 状态检查失败或超时。")
                for k, v in labels.items()
            ]
        models.extend(rows)
    models.extend(option("Gemini", k, v, gemini_reason()) for k, v in GEMINI.items())
    return {
        "models": models,
        "defaults": {"model": MODEL, "effort": "high", "fast": True},
    }


def claude_command(
    run: Run, cli: list[str], cwd: Path, choice: Choice, instructions: str
) -> list[str]:
    record = claude_models(run, cli, cwd).get(choice.model, {})
    choice.validate(claude_option(choice.model, record))
    cmd = [*claude_base(cli), "--model", choice.model, "--system-prompt", instructions]
    if choice.effort:
        cmd += ["--effort", choice.effort]
    return cmd


def _claude_failure(data: bytes) -> AgentError:
    msg = data.lower()
    if any(
        s in msg
        for s in (b"401", b"unauthorized", b"login", b"sign in", b"not logged in")
    ):
        return AgentError(CLAUDE_LOGIN)
    if any(s in msg for s in (b"429", b"usage limit", b"quota", b"rate limit")):
        return AgentError("Claude 额度不足或请求过于频繁。")
    if b"403" in msg:
        return AgentError("Claude 拒绝访问，请检查网络和账户权限。")
    return AgentError("Claude 问答失败，请检查模型权限、网络与 CLI 版本。")


def claude_answer(choice: Choice, code: int, out: bytes, err: bytes) -> str:
    if code:
        raise _claude_failure(out + err)
    initialized = False
    result = {}
    for line in out.splitlines():
        event = json.loads(line)
        kind = event["type"]
        if kind == "system" and event["subtype"] == "init":
            if event.get("tools") != [] or event.get("mcp_servers") != []:
                raise AgentError("Claude 工具隔离失败，已丢弃本轮结果。")
            initialized = event.get("model") == choice.model
        elif kind == "assistant":
            message = event["message"]
            if message.get("model") != choice.model:
                raise AgentError("Claude 返回的模型与所选模型不一致。")
            if any(
                b["type"] not in ("text", "thinking", "redacted_thinking")
                for b in message["content"]
            ):
                raise AgentError("检测到非文本操作，已丢弃本轮结果。")
        elif kind == "result":
            if event.get("is_error") or event.get("subtype") != "success":
                raise _claude_failure(line)
            result = event
        elif kind not in ("system", "rate_limit_event"):
            raise AgentError("Claude 返回了意外的操作，已丢弃本轮结果。")
    if not initialized or set(result.get("modelUsage", {})) != {choice.model}:
        raise AgentError("无法确认 Claude 使用了所选模型。")
    if result.get("fast_mode_state") != "off":
        raise AgentError("Claude Fast 状态与请求不一致。")
    answer = result.get("result")
    if not isinstance(answer, str) or not answer.strip():
        raise AgentError("Claude 未返回完整答复，请重试。")
    return answer.strip()[:16000]
