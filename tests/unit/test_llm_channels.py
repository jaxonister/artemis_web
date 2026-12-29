"""LLM 渠道与 OpenCode Go 会话标头单元测试。"""

import json
import uuid

import httpx
import pytest
from openai import AsyncOpenAI as RealAsyncOpenAI
from pydantic import ValidationError

from artemis_web.agents.flash.finish_checker import FinishChecker
from artemis_web.config.settings import Settings, settings
from artemis_web.llm.channels import (
    OpenAIChannel,
    OpenCodeGoChannel,
    build_llm_channel,
    create_llm_client,
)
from artemis_web.llm.client import LLMClient
from artemis_web.perception.ocr import build_ocr_handler
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore


def _chat_completion_response(*, response_format: bool) -> dict:
    content = (
        '{"completed": true, "reason": "ok", "missing": []}'
        if response_format
        else "识别结果"
    )
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 1,
            "completion_tokens": 1,
            "total_tokens": 2,
        },
    }


def _install_mock_openai(
    monkeypatch,
    *,
    fail_first_vision: bool = False,
) -> tuple[dict, list[dict], list[dict]]:
    """把 AsyncOpenAI 替换为使用 MockTransport 的本地客户端。"""
    captured_init: dict = {}
    seen_headers: list[dict] = []
    seen_bodies: list[dict] = []
    state = {"failed_vision": False}

    def handler(request: httpx.Request) -> httpx.Response:
        headers = {key.lower(): value for key, value in request.headers.items()}
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        seen_headers.append(headers)
        seen_bodies.append(body)
        messages = body.get("messages") or []
        has_image = any(
            isinstance(message.get("content"), list)
            for message in messages
            if isinstance(message, dict)
        )
        if fail_first_vision and has_image and not state["failed_vision"]:
            state["failed_vision"] = True
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "image input is not supported",
                        "type": "invalid_request_error",
                        "code": "bad_request",
                    }
                },
            )
        return httpx.Response(
            200,
            json=_chat_completion_response(
                response_format="response_format" in body,
            ),
        )

    def fake_async_openai(**kwargs):
        captured_init.clear()
        captured_init.update(kwargs)
        transport = httpx.MockTransport(handler)
        return RealAsyncOpenAI(
            api_key=kwargs["api_key"],
            base_url=kwargs.get("base_url"),
            timeout=kwargs.get("timeout", 60.0),
            default_headers=kwargs.get("default_headers"),
            http_client=httpx.AsyncClient(transport=transport),
        )

    monkeypatch.setattr(
        "artemis_web.llm.client.AsyncOpenAI",
        fake_async_openai,
    )
    return captured_init, seen_headers, seen_bodies


def _opencode_settings(**overrides) -> Settings:
    values = {
        "LLM_CHANNEL": "opencode_go",
        "OPENAI_API_KEY": "shared-key",
        "OPENAI_MODEL": "shared-model",
        "OPENAI_BASE_URL": "http://opencode.mock/v1",
        "OPENAI_TEMPERATURE": 0.0,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _openai_settings(**overrides) -> Settings:
    values = {
        "OPENAI_API_KEY": "openai-key",
        "OPENAI_BASE_URL": "http://openai.mock/v1",
        "OPENAI_MODEL": "openai-model",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_settings_channel_defaults(monkeypatch) -> None:
    """未设置 LLM_CHANNEL 时保持默认 openai 渠道，且不存在独立渠道配置。"""
    for name in (
        "LLM_CHANNEL",
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_MODEL",
        "OPENAI_TEMPERATURE",
    ):
        monkeypatch.delenv(name, raising=False)
    loaded = Settings(_env_file=None)
    assert loaded.LLM_CHANNEL == "openai"
    assert loaded.OPENAI_MODEL == "gpt-4o-mini"
    assert not hasattr(loaded, "OPENCODE_GO_API_KEY")
    assert not hasattr(loaded, "OPENCODE_GO_BASE_URL")
    assert not hasattr(loaded, "OPENCODE_GO_MODEL")
    assert not hasattr(loaded, "OPENCODE_GO_TEMPERATURE")


def test_settings_invalid_channel_rejected() -> None:
    """非法 LLM_CHANNEL 应在配置校验阶段报错。"""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, LLM_CHANNEL="invalid_channel")


def test_settings_channel_env_override(monkeypatch) -> None:
    """环境变量可切换渠道，两个渠道共用 OPENAI_* 配置。"""
    monkeypatch.setenv("LLM_CHANNEL", "opencode_go")
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    monkeypatch.setenv("OPENAI_MODEL", "go-model")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://opencode.mock/v1")
    loaded = Settings(_env_file=None)
    assert loaded.LLM_CHANNEL == "opencode_go"
    assert loaded.OPENAI_API_KEY is not None
    assert loaded.OPENAI_API_KEY.get_secret_value() == "secret"
    assert loaded.OPENAI_MODEL == "go-model"
    assert loaded.OPENAI_BASE_URL == "http://opencode.mock/v1"


@pytest.mark.asyncio
async def test_openai_channel_keeps_existing_behavior(monkeypatch) -> None:
    """默认 openai 渠道使用 OPENAI_* 且不发送 x-opencode-session。"""
    captured, seen_headers, _ = _install_mock_openai(monkeypatch)
    client = create_llm_client(_openai_settings())
    assert isinstance(client, LLMClient)
    assert client.channel == "openai"
    assert client.model == "openai-model"
    assert client.session_id is None
    assert captured["api_key"] == "openai-key"
    assert captured["base_url"] == "http://openai.mock/v1"
    assert "default_headers" not in captured

    await client.complete_json(system="s", user="u")
    await client.complete_text(system="s", user="u")
    assert seen_headers
    for headers in seen_headers:
        assert "x-opencode-session" not in headers


@pytest.mark.asyncio
async def test_opencode_go_channel_injects_uuid_v4_session(monkeypatch) -> None:
    """opencode_go 渠道共用 OPENAI_* 配置并注入合法 UUID v4 会话标头。"""
    captured, seen_headers, _ = _install_mock_openai(monkeypatch)
    client = create_llm_client(_opencode_settings())
    assert client.channel == "opencode_go"
    assert client.model == "shared-model"
    session_id = client.session_id
    assert session_id is not None
    assert uuid.UUID(session_id).version == 4
    assert captured["api_key"] == "shared-key"
    assert captured["base_url"] == "http://opencode.mock/v1"
    assert captured["default_headers"] == {
        "x-opencode-session": session_id,
    }

    await client.complete_json(system="s", user="u")
    await client.complete_text(system="s", user="u")
    assert seen_headers
    for headers in seen_headers:
        assert headers["x-opencode-session"] == session_id


@pytest.mark.asyncio
async def test_opencode_go_uses_shared_openai_temperature(monkeypatch) -> None:
    """opencode_go 渠道沿用共用 OPENAI_TEMPERATURE 配置。"""
    _, _, seen_bodies = _install_mock_openai(monkeypatch)
    client = create_llm_client(_opencode_settings(OPENAI_TEMPERATURE=0.4))
    await client.complete_text(system="s", user="u")
    assert seen_bodies[-1]["temperature"] == 0.4


@pytest.mark.asyncio
async def test_opencode_go_session_shared_across_calls_and_retries(
    monkeypatch,
) -> None:
    """同一任务内主请求、视觉回退重试与完成校验共享同一 session。"""
    _, seen_headers, _ = _install_mock_openai(
        monkeypatch,
        fail_first_vision=True,
    )
    client = create_llm_client(_opencode_settings())
    session_id = client.session_id
    assert session_id is not None

    await client.complete_json(system="s", user="u", images=["img"])
    await client.complete_json(system="s", user="u", images=["img"])
    await client.complete_text(system="s", user="u")
    verdict = await FinishChecker(client).check(
        goal="g",
        summary="s",
        steps=[],
        url="http://example.test",
        title="t",
        page_text="p",
    )
    assert verdict.completed is True
    assert len(seen_headers) >= 4
    for headers in seen_headers:
        assert headers["x-opencode-session"] == session_id


def test_opencode_go_each_task_gets_different_session(monkeypatch) -> None:
    """两次任务创建应生成不同任务级 session。"""
    _install_mock_openai(monkeypatch)
    first = create_llm_client(_opencode_settings())
    second = create_llm_client(_opencode_settings())
    assert first.session_id != second.session_id
    assert uuid.UUID(str(first.session_id)).version == 4
    assert uuid.UUID(str(second.session_id)).version == 4


@pytest.mark.asyncio
async def test_opencode_go_missing_key_or_model_raises(monkeypatch) -> None:
    """opencode_go 缺少共用 Key/Model 时报清晰错误。"""
    _install_mock_openai(monkeypatch)
    no_key = _opencode_settings(OPENAI_API_KEY=None)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        create_llm_client(no_key)

    no_model = _opencode_settings(OPENAI_MODEL="")
    with pytest.raises(ValueError, match="OPENAI_MODEL"):
        create_llm_client(no_model)

    with pytest.raises(ValueError, match="不支持的 LLM_CHANNEL"):
        build_llm_channel(
            Settings.model_construct(
                LLM_CHANNEL="unknown",
                OPENAI_API_KEY=None,
                OPENAI_BASE_URL=None,
                OPENAI_MODEL="m",
                OPENAI_TEMPERATURE=0.0,
            )
        )


def test_opencode_go_rejects_non_v4_session_id() -> None:
    """显式传入的会话 ID 必须是 UUID v4。"""
    channel = OpenCodeGoChannel(
        api_key="k",
        base_url="http://mock/v1",
        model="m",
    )
    assert uuid.UUID(channel.session_id).version == 4
    with pytest.raises(ValueError):
        OpenCodeGoChannel(
            api_key="k",
            base_url="http://mock/v1",
            model="m",
            session_id=uuid.uuid1(),
        )


def test_openai_channel_constructor_matches_client(monkeypatch) -> None:
    """OpenAIChannel 不应给客户端附加任何默认请求头。"""
    captured, _, _ = _install_mock_openai(monkeypatch)
    channel = OpenAIChannel(
        api_key="k",
        base_url="http://openai.mock/v1",
        model="m",
        temperature=0.0,
    )
    client = channel.create_client()
    assert client.session_id is None
    assert "default_headers" not in captured


@pytest.mark.asyncio
async def test_cli_and_mcp_create_llm_use_channel(monkeypatch) -> None:
    """CLI 与 MCP 的 _create_llm 均走渠道工厂并生成独立 session。"""
    from artemis_web.cli import main as cli_main
    from artemis_web.mcp.tools import task as mcp_task

    _, seen_headers, _ = _install_mock_openai(monkeypatch)
    for key, value in {
        "LLM_CHANNEL": "opencode_go",
        "OPENAI_API_KEY": "shared-key",
        "OPENAI_MODEL": "shared-model",
        "OPENAI_BASE_URL": "http://opencode.mock/v1",
    }.items():
        monkeypatch.setattr(settings, key, value)

    cli_client = cli_main._create_llm()
    mcp_client = mcp_task._create_llm()
    assert cli_client.channel == "opencode_go"
    assert mcp_client.channel == "opencode_go"
    assert cli_client.session_id != mcp_client.session_id

    await cli_client.complete_json(system="s", user="u")
    await mcp_client.complete_json(system="s", user="u")
    assert seen_headers[0]["x-opencode-session"] == cli_client.session_id
    assert seen_headers[1]["x-opencode-session"] == mcp_client.session_id


@pytest.mark.asyncio
async def test_ocr_reuses_task_llm_and_session(monkeypatch) -> None:
    """opencode_go 下 OCR 默认复用任务模型与会话。"""
    from artemis_web.agents.flash.runner import FlashRunner

    _, seen_headers, _ = _install_mock_openai(monkeypatch)
    for name in ("OCR_MODEL", "OCR_BASE_URL", "OCR_API_KEY"):
        monkeypatch.setattr(settings, name, "")
    client = create_llm_client(_opencode_settings())

    handler = FlashRunner._build_default_ocr_handler(client)
    assert handler is not None
    assert handler._client is client
    assert await handler.recognize("img")
    assert seen_headers
    assert seen_headers[-1]["x-opencode-session"] == client.session_id


@pytest.mark.asyncio
async def test_ocr_gateway_shares_task_session(monkeypatch) -> None:
    """显式 OCR_* 仍走 OpenCode Go 网关时携带同一任务 session。"""
    _, seen_headers, seen_bodies = _install_mock_openai(monkeypatch)
    for key, value in {
        "LLM_CHANNEL": "opencode_go",
        "OPENAI_API_KEY": "shared-key",
        "OPENAI_MODEL": "shared-model",
        "OPENAI_BASE_URL": "http://opencode.mock/v1",
        "OCR_MODEL": "go-vision",
        "OCR_BASE_URL": "",
        "OCR_API_KEY": None,
    }.items():
        monkeypatch.setattr(settings, key, value)

    main_client = create_llm_client()
    handler = build_ocr_handler(session_id=main_client.session_id)
    assert handler is not None
    await handler.recognize("img")
    assert seen_headers[-1]["x-opencode-session"] == main_client.session_id
    assert seen_bodies[-1]["model"] == "go-vision"


@pytest.mark.asyncio
async def test_ocr_independent_provider_has_no_session_header(
    monkeypatch,
) -> None:
    """显式独立 OCR 供应商按其配置创建客户端，不附加会话标头。"""
    captured, seen_headers, seen_bodies = _install_mock_openai(monkeypatch)
    for key, value in {
        "LLM_CHANNEL": "opencode_go",
        "OPENAI_API_KEY": "shared-key",
        "OPENAI_MODEL": "shared-model",
        "OPENAI_BASE_URL": "http://opencode.mock/v1",
        "OCR_MODEL": "vision-model",
        "OCR_BASE_URL": "http://other.mock/v1",
        "OCR_API_KEY": "ocr-key",
    }.items():
        monkeypatch.setattr(settings, key, value)

    handler = build_ocr_handler(session_id="ignored-session")
    assert handler is not None
    await handler.recognize("img")
    assert captured["base_url"] == "http://other.mock/v1"
    assert captured["api_key"] == "ocr-key"
    assert "default_headers" not in captured
    assert seen_bodies[-1]["model"] == "vision-model"
    assert "x-opencode-session" not in seen_headers[-1]


def test_ocr_openai_channel_keeps_existing_fallback(monkeypatch) -> None:
    """openai 渠道的 OCR 配置仍回退到 OPENAI_* 且不带头。"""
    captured, _, _ = _install_mock_openai(monkeypatch)
    for key, value in {
        "LLM_CHANNEL": "openai",
        "OPENAI_API_KEY": "openai-key",
        "OPENAI_BASE_URL": "http://openai.mock/v1",
        "OPENAI_MODEL": "openai-model",
        "OCR_MODEL": "",
        "OCR_BASE_URL": "",
        "OCR_API_KEY": None,
    }.items():
        monkeypatch.setattr(settings, key, value)

    handler = build_ocr_handler()
    assert handler is not None
    assert captured["api_key"] == "openai-key"
    assert captured["base_url"] == "http://openai.mock/v1"
    assert "default_headers" not in captured


@pytest.mark.asyncio
async def test_task_registry_records_llm_metadata(monkeypatch, tmp_path) -> None:
    """任务状态文件记录渠道、模型与会话 ID（不含密钥）。"""
    _install_mock_openai(monkeypatch)
    registry = TaskRegistry(store=TraceStore(tmp_path))

    async def _noop_run_task(**kwargs) -> None:
        return None

    monkeypatch.setattr(registry, "_run_task", _noop_run_task)
    client = create_llm_client(_opencode_settings())
    task_id = await registry.start(
        goal="测试",
        human_takeover=False,
        llm=client,
    )
    status = registry.store.read_status(task_id)
    assert status["llm_channel"] == "opencode_go"
    assert status["llm_model"] == "shared-model"
    assert status["llm_session_id"] == client.session_id
    assert "shared-key" not in json.dumps(status, ensure_ascii=False)
