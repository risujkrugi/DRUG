"""A model with schema: false gets a request without a strict schema."""
import asyncio

import pytest

from bot import config
from bot.providers import LLMResult, Providers


@pytest.mark.parametrize("option,sent", [({}, {"type": "object"}), ({"schema": False}, None)])
def test_schema_can_be_switched_off_per_model(monkeypatch, option, sent):
    seen = []

    async def fake(model, system, messages, schema, *rest):
        seen.append(schema)
        return LLMResult("{}", model, model)
    p = Providers("key", "http://localhost")
    monkeypatch.setattr(p, "_run_openai", fake)
    monkeypatch.setitem(config.routes()["models"], "m", {"name": "m", "api": "openai", **option})
    asyncio.run(p.run("m", "", [], schema={"type": "object"}))
    assert seen == [sent]
