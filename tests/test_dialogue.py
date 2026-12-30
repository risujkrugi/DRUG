"""Multi-turn conversations: the bot remembers what it asked."""
import asyncio
import json

import pytest

from bot import config
from bot.access import Access
from bot.agent import Assistant
from bot.cache import ResponseCache
from bot.providers import LLMResult
from mcp_server import logic

RETURN = "вернуть вскрытые наушники на 16-й день"
ASKED = "На 16-й день возврат без брака невозможен. Есть ли в наушниках брак?"


class Tools:
    tools = {n: {"name": n, "description": "d", "input_schema": {"type": "object"}} for n in ("check_return", "get_order")}

    async def call(self, name, args, allowed):
        return getattr(logic, name)(**args)


class LLM:
    """An obedient model: calls the given tool if it is available and replies with the given text."""
    def __init__(self, answer, tool=None, args=None):
        self.answer, self.tool, self.args, self.result = answer, tool, args, None

    async def run(self, model_key, system, messages, *, schema=None, tools=(), tool_runner=None, **kw):
        if schema == config.answer_schema():
            if self.tool in [t["name"] for t in tools]:
                self.result = await tool_runner(self.tool, self.args)
            return LLMResult(json.dumps({"answer": self.answer, "rule_ids": []}, ensure_ascii=False), "m", "m")
        if "intents" in schema["properties"]:   # the router sees only the last message
            return LLMResult('{"intents": ["off_topic"], "injection_suspected": false}', "m", "m")
        return LLMResult('{"ok": true, "violations": [], "injection_suspected": false}', "m", "m")


def ask(tmp_path, llm, text, history=()):
    a = Assistant(llm, Tools(), ResponseCache(), Access(set()), trace_path=tmp_path / "t.jsonl")
    return asyncio.run(a.answer("u", text, history))


@pytest.mark.parametrize("text,defect,eligible", [("да, есть", True, "expertise"), ("нет", False, False)])
def test_answer_to_the_defect_question_is_understood(tmp_path, text, defect, eligible):
    llm = LLM("Понял, 16-й день.", "check_return", {"days": 16, "opened": True, "defect": defect})
    assert ask(tmp_path, llm, text, [(RETURN, ASKED)]).source == "llm"
    assert llm.result["eligible"] == eligible


def test_defect_stays_unknown_until_the_customer_was_asked(tmp_path):
    llm = LLM("Есть ли брак?", "check_return", {"days": 16, "opened": True, "defect": False})
    ask(tmp_path, llm, "16 дней", [("хочу вернуть наушники", "Без брака это 14 дней. Сколько дней прошло?")])
    assert llm.result["need_info"] == "уточнить, есть ли брак"


@pytest.mark.parametrize("text", ["заказ 1001 сделал 2 дня назад, где он", "заказал 2 дня назад, когда курьер"])
def test_days_outside_a_return_do_not_need_the_return_check(tmp_path, text):
    llm = LLM("Курьер доставляет с 18 до 21.", "get_order", {"order_id": "1001"})
    assert ask(tmp_path, llm, text).source == "llm"


def test_a_bare_number_is_an_order_number(tmp_path):
    llm = LLM("Заказ передан курьеру.", "get_order", {"order_id": "1001"})
    assert ask(tmp_path, llm, "1001", [("курьер вчера не приехал", "Какой номер заказа?")]).source == "llm"
    assert llm.result["status"] == "передан курьеру"
