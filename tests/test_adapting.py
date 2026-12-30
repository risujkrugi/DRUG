"""A custom knowledge base, conversations with history and the operator button."""
import asyncio
import json
from types import SimpleNamespace

import pytest

import telegram_bot
from bot import config, guards, templates
from bot.access import Access
from bot.agent import Assistant
from bot.cache import ResponseCache
from bot.providers import LLMResult


@pytest.fixture
def case_shop(monkeypatch):
    """Another shop's policy: phone cases with a warranty."""
    def clear():
        for f in (config.policy_items, config.answer_schema, guards.policy_numbers):
            f.cache_clear()
    monkeypatch.setattr(config, "policy", lambda: {"version": 1, "items": [
        {"id": "C1", "topic": "product", "text": "Чехол, 1 990 ₽, гарантия 24 месяца", "synonyms": []}]})
    clear()
    yield
    monkeypatch.undo()
    clear()


def test_numbers_and_rule_ids_follow_the_knowledge_base(case_shop):
    r = guards.check_output("Чехол стоит 1 990 ₽, гарантия 24 месяца.", ["C1"], "сколько стоит чехол", [], [], ["product"])
    assert r.ok and r.rule_ids == ["C1"]
    assert not guards.check_output("Чехол стоит 2 490 ₽.", ["C1"], "сколько стоит", [], [], ["product"]).ok
    assert config.answer_schema()["properties"]["rule_ids"]["items"]["enum"] == ["C1"]


class LLM:
    async def run(self, model_key, system, messages, *, schema=None, **kw):
        if schema == config.answer_schema():
            topic = "доставку" if "достав" in messages[0]["content"] else "возврат"
            return LLMResult(json.dumps({"answer": f"Ответ про {topic}.", "rule_ids": ["P2"], "needs_operator": False,
                                         "clarifying_question": False}, ensure_ascii=False), "m", "m")
        return LLMResult('{"ok": true, "violations": []}', "m", "m")


def test_follow_up_is_not_answered_from_another_conversation(tmp_path):
    a = Assistant(LLM(), SimpleNamespace(tools={}), ResponseCache(), Access(set()), trace_path=tmp_path / "t.jsonl")

    def ask(user, history):
        return asyncio.run(a.answer(user, "а сколько ждать?", history)).text
    assert ask("1", [("расскажи про доставку", "Курьер.")]) == "Ответ про доставку."
    assert ask("2", [("как сдать назад", "14 дней.")]) == "Ответ про возврат."


@pytest.mark.parametrize("admins,reply", [({"7"}, templates.OPERATOR_ACK), (set(), templates.OPERATOR_FAILED)])
def test_operator_button_reaches_admins(monkeypatch, admins, reply):
    sent, answers, unmarked = [], [], []

    async def unmark(reply_markup):
        unmarked.append(reply_markup)

    async def send(chat, text):
        sent.append((chat, text))

    async def answer(text=None):
        answers.append(text)
    monkeypatch.setattr(telegram_bot, "assistant", SimpleNamespace(access=Access(admins)))
    monkeypatch.setitem(telegram_bot.last_question, 1, "где заказ?")
    asyncio.run(telegram_bot.on_operator(SimpleNamespace(
        answer=answer, bot=SimpleNamespace(send_message=send),
        from_user=SimpleNamespace(id=5, username="buyer", full_name="Покупатель"),
        message=SimpleNamespace(chat=SimpleNamespace(id=1), text="Не знаю.", answer=answer, edit_reply_markup=unmark))))
    assert answers[-1] == reply
    assert len(unmarked) == bool(admins)   # the button stays if the request reached no one
    assert [c for c, _ in sent] == sorted(admins)
    assert all("где заказ?" in t and "@buyer" in t for _, t in sent)
