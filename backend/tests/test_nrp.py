"""The NRP client's translation to and from the OpenAI format, with no network calls."""

import json
from datetime import date
from types import SimpleNamespace

import httpx
import openai
import pytest

from app.agent.checker import Targets, check_plan
from app.agent.nrp import NrpLLM, from_openai_response, to_openai_messages, to_openai_tools
from app.agent.planner import run_planner
from app.agent.tools import TOOL_DEFINITIONS
from app.config import Settings


def tool_call(name, arguments, id="c1"):
    return SimpleNamespace(id=id, function=SimpleNamespace(name=name, arguments=arguments))


def completion(content=None, tool_calls=None, finish="tool_calls", refusal=None):
    message = SimpleNamespace(content=content, tool_calls=tool_calls, refusal=refusal)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish)])


def test_tool_definitions_become_functions():
    converted = to_openai_tools(TOOL_DEFINITIONS)
    assert [t["function"]["name"] for t in converted] == [t["name"] for t in TOOL_DEFINITIONS]
    assert converted[0]["type"] == "function"
    assert converted[0]["function"]["parameters"] == TOOL_DEFINITIONS[0]["input_schema"]


def test_tool_call_response_becomes_tool_use_blocks():
    response = from_openai_response(completion(
        content="Searching.", tool_calls=[tool_call("search_menu", '{"meal": "Lunch"}')]
    ))
    assert response.stop_reason == "tool_use"
    text, tool = response.content
    assert text.text == "Searching."
    assert (tool.type, tool.id, tool.name, tool.input) == ("tool_use", "c1", "search_menu", {"meal": "Lunch"})


def test_malformed_arguments_become_empty_input():
    for bad in ('{"meal": ', '["Lunch"]', None):
        response = from_openai_response(completion(tool_calls=[tool_call("submit_plan", bad)]))
        assert response.content[0].input == {}


def test_text_only_response_has_no_tool_use():
    response = from_openai_response(completion(content="Done.", finish="stop"))
    assert response.stop_reason == "end_turn"
    assert [b.type for b in response.content] == ["text"]


def test_refusals_are_detected():
    assert from_openai_response(completion(finish="content_filter")).stop_reason == "refusal"
    assert from_openai_response(completion(refusal="No.", finish="stop")).stop_reason == "refusal"


def test_conversation_history_round_trips():
    assistant = from_openai_response(completion(
        content="Checking.",
        tool_calls=[
            tool_call("search_menu", '{"meal": "Lunch"}', "a"),
            tool_call("get_nutrition", '{"rec_nums": ["1"]}', "b"),
        ],
    ))
    converted = to_openai_messages("rules", [
        {"role": "user", "content": "plan lunch"},
        {"role": "assistant", "content": assistant.content},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "a", "content": "[]", "is_error": False},
            {"type": "tool_result", "tool_use_id": "b", "content": "{}", "is_error": True},
        ]},
        {"role": "user", "content": "nudge"},
    ])
    assert [m["role"] for m in converted] == ["system", "user", "assistant", "tool", "tool", "user"]
    assert converted[0]["content"] == "rules"
    assert converted[2]["content"] == "Checking."
    calls = converted[2]["tool_calls"]
    assert [c["id"] for c in calls] == ["a", "b"]
    assert json.loads(calls[0]["function"]["arguments"]) == {"meal": "Lunch"}
    assert converted[3] == {"role": "tool", "tool_call_id": "a", "content": "[]"}


class FakeTools:
    def __init__(self, ctx):
        self.context = ctx
        self.plan_date = date(2026, 10, 27)

    @property
    def required_meals(self):
        return self.context.required_meals

    def candidates(self, per_hall):
        groups = {}
        for (hall_id, meal), recs in sorted(self.context.served.items()):
            if meal in self.context.required_meals:
                facts = [self.context.facts[r] for r in sorted(recs) if self.context.facts[r].calories is not None]
                groups[(meal, hall_id)] = [
                    {"rec_num": f.rec_num, "name": f.name, "calories": f.calories, "protein_g": f.protein_g}
                    for f in facts[:per_hall]
                ]
        return groups

    def execute(self, name, raw_input):
        return {"error": f"unknown tool {name}"}, True

    def check(self, plan):
        return check_plan(plan.model_dump(), self.context)


class GatewayLLM:
    """Replays gateway responses through the real translation, as NrpLLM does."""

    def __init__(self, *completions):
        self.completions = list(completions)
        self.sent = []

    def create(self, *, system, messages, tools):
        self.sent.append(to_openai_messages(system, messages))
        return from_openai_response(self.completions.pop(0))


def test_planner_retries_rejected_plan_over_openai_format(make_ctx):
    def submit(*items):
        plan = {
            "meals": [{"meal": "Lunch", "hall_id": 19, "items": [{"rec_num": r, "servings": 1} for r in items]}],
            "summary": "Lunch.",
        }
        return completion(tool_calls=[tool_call("submit_plan", json.dumps(plan), "s")])

    ctx = make_ctx(required_meals=["Lunch"], targets=Targets(calories=2000, protein_g=100), restrictions=["dairy"])
    llm = GatewayLLM(submit("mac", "chicken"), submit("chicken", "rice", "oats"))
    outcome = run_planner(llm, FakeTools(ctx), "high protein")

    assert outcome.status == "verified"
    assert len(outcome.attempts) == 2
    rejection = llm.sent[1][-1]
    assert rejection["role"] == "tool"
    assert "ALLERGEN" in rejection["content"]


def nrp_with_gateway(handler):
    """A real NrpLLM and OpenAI SDK client, with the HTTP layer replaced by ``handler``."""
    settings = Settings(_env_file=None, nrp_api_key="test", llm_model="test-model")
    llm = NrpLLM(settings)
    llm.client = openai.OpenAI(
        api_key="test", base_url=settings.nrp_base_url, max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return llm


def test_client_sends_openai_request_and_parses_tool_call():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "test-model",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "c1", "type": "function", "function": {
                    "name": "search_menu", "arguments": '{"meal": "Lunch"}'}}],
            }}],
        })

    response = nrp_with_gateway(handler).create(
        system="rules", messages=[{"role": "user", "content": "hi"}], tools=TOOL_DEFINITIONS
    )

    assert seen["path"] == "/v1/chat/completions"
    assert seen["body"]["model"] == "test-model"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "rules"}
    assert seen["body"]["tools"][0]["function"]["name"] == "search_menu"
    assert seen["body"]["reasoning_effort"] == "low"
    assert response.stop_reason == "tool_use"
    assert response.content[0].input == {"meal": "Lunch"}


def test_gateway_rejection_raises_status_error():
    llm = nrp_with_gateway(lambda request: httpx.Response(403))
    with pytest.raises(openai.APIStatusError) as exc:
        llm.create(system="rules", messages=[{"role": "user", "content": "hi"}], tools=[])
    assert exc.value.status_code == 403


def test_reasoning_effort_can_be_turned_off():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                                         "choices": [{"index": 0, "finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": "ok"}}]})

    llm = nrp_with_gateway(handler)
    llm.settings = llm.settings.model_copy(update={"nrp_reasoning_effort": ""})
    llm.create(system="rules", messages=[{"role": "user", "content": "hi"}], tools=[])
    assert "reasoning_effort" not in seen["body"]


def test_text_note_after_tool_results_becomes_a_user_message():
    messages = [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "c1", "content": "[]", "is_error": False},
        {"type": "text", "text": "You have 2 turns left."},
    ]}]
    converted = to_openai_messages("rules", messages)
    assert converted[1:] == [
        {"role": "tool", "tool_call_id": "c1", "content": "[]"},
        {"role": "user", "content": "You have 2 turns left."},
    ]
