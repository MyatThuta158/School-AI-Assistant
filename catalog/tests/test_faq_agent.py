"""Tests for the agentic FAQ assistant (work item 008).

The LLM is always a fake client: no network, no API key and no model download. The final
integration test keeps the real ``search_faqs`` selector but still fakes the model, proving
the tool is wired to the actual FAQ data.
"""

import copy
import json
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase, override_settings

from catalog.models import Course, Faq
from catalog.services import faq_agent
from catalog.services.embeddings import embed_row
from catalog.services.openrouter import OpenRouterError

FAKE = {"PROVIDER": "fake", "MODEL": "x"}


def message(content=None, tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls)


def tool_call(call_id, name="search", arguments='{"query": "refund"}'):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, tools):
        self.calls.append({"messages": copy.deepcopy(messages), "tools": tools})
        if not self.responses:
            raise AssertionError("The agent made more LLM calls than expected.")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def faq_stub():
    return SimpleNamespace(
        faq_id="00000000-0000-0000-0000-000000000001",
        course_id="00000000-0000-0000-0000-000000000002",
        course=SimpleNamespace(course_name="Mathematics"),
        faq_question="Refund policy?",
        faq_answer="Two weeks.",
    )


class AgentLoopTests(TestCase):
    def test_one_search_then_final_answer(self):
        client = FakeClient(
            [
                message(tool_calls=[tool_call("call_1")]),
                message(content="You can request a refund within two weeks."),
            ]
        )

        with mock.patch.object(
            faq_agent, "search_faqs", return_value=[faq_stub()]
        ) as search:
            answer = faq_agent.answer_faq_question("Can I get a refund?", client=client)

        self.assertIn("two weeks", answer)
        search.assert_called_once_with("refund", limit=5)
        self.assertEqual(len(client.calls), 2)

        second_messages = client.calls[1]["messages"]
        self.assertEqual(
            [m["role"] for m in second_messages],
            ["system", "user", "assistant", "tool"],
        )
        tool_payload = json.loads(second_messages[-1]["content"])
        self.assertEqual(tool_payload["results"][0]["question"], "Refund policy?")
        self.assertEqual(tool_payload["results"][0]["answer"], "Two weeks.")
        self.assertEqual(second_messages[-2]["tool_calls"][0]["id"], "call_1")

    def test_multiple_tool_calls_in_one_turn_are_all_executed(self):
        client = FakeClient(
            [
                message(
                    tool_calls=[
                        tool_call("call_a", arguments='{"query": "refund"}'),
                        tool_call("call_b", arguments='{"query": "fees"}'),
                    ]
                ),
                message(content="Here are the answers."),
            ]
        )

        with mock.patch.object(
            faq_agent, "search_faqs", return_value=[faq_stub()]
        ) as search:
            faq_agent.answer_faq_question("refund and fees?", client=client)

        self.assertEqual(search.call_count, 2)
        second_messages = client.calls[1]["messages"]
        tool_messages = [m for m in second_messages if m["role"] == "tool"]
        self.assertEqual(
            [m["tool_call_id"] for m in tool_messages], ["call_a", "call_b"]
        )

    def test_multiple_turns_continue_until_final_answer(self):
        client = FakeClient(
            [
                message(tool_calls=[tool_call("call_1")]),
                message(
                    tool_calls=[tool_call("call_2", arguments='{"query": "fees"}')]
                ),
                message(content="Final answer."),
            ]
        )

        with mock.patch.object(faq_agent, "search_faqs", return_value=[faq_stub()]):
            answer = faq_agent.answer_faq_question("question", client=client)

        self.assertEqual(answer, "Final answer.")
        self.assertEqual(len(client.calls), 3)
        third_messages = client.calls[2]["messages"]
        self.assertEqual(
            [m["role"] for m in third_messages],
            ["system", "user", "assistant", "tool", "assistant", "tool"],
        )

    def test_loop_limit_raises_instead_of_looping_forever(self):
        client = FakeClient(
            [message(tool_calls=[tool_call(f"call_{i}")]) for i in range(3)]
        )

        with (
            mock.patch.object(faq_agent, "search_faqs", return_value=[faq_stub()]),
            self.assertRaises(faq_agent.AgentLoopLimitError),
        ):
            faq_agent.answer_faq_question("question", client=client, max_iterations=3)

        self.assertEqual(len(client.calls), 3)

    def test_malformed_arguments_become_a_tool_error(self):
        client = FakeClient(
            [
                message(tool_calls=[tool_call("call_1", arguments="{not json")]),
                message(content="I could not search, but here is my answer."),
            ]
        )

        with mock.patch.object(faq_agent, "search_faqs") as search:
            answer = faq_agent.answer_faq_question("question", client=client)

        self.assertEqual(answer, "I could not search, but here is my answer.")
        search.assert_not_called()
        tool_payload = json.loads(client.calls[1]["messages"][-1]["content"])
        self.assertIn("Invalid JSON", tool_payload["error"])

    def test_unknown_tool_becomes_a_tool_error(self):
        client = FakeClient(
            [
                message(tool_calls=[tool_call("call_1", name="delete_everything")]),
                message(content="Done."),
            ]
        )

        faq_agent.answer_faq_question("question", client=client)

        tool_payload = json.loads(client.calls[1]["messages"][-1]["content"])
        self.assertIn("Unknown tool", tool_payload["error"])

    def test_search_failure_becomes_a_tool_error_and_loop_continues(self):
        client = FakeClient(
            [
                message(tool_calls=[tool_call("call_1")]),
                message(content="I could not search the catalog."),
            ]
        )

        with (
            mock.patch.object(
                faq_agent, "search_faqs", side_effect=RuntimeError("db down")
            ),
            self.assertLogs("catalog.services.faq_agent", level="ERROR"),
        ):
            answer = faq_agent.answer_faq_question("question", client=client)

        self.assertIn("could not search", answer)
        tool_payload = json.loads(client.calls[1]["messages"][-1]["content"])
        self.assertIn("FAQ search failed", tool_payload["error"])

    def test_empty_results_are_reported_to_the_model(self):
        client = FakeClient(
            [
                message(tool_calls=[tool_call("call_1")]),
                message(content="I do not have that information."),
            ]
        )

        with mock.patch.object(faq_agent, "search_faqs", return_value=[]):
            faq_agent.answer_faq_question("question", client=client)

        tool_payload = json.loads(client.calls[1]["messages"][-1]["content"])
        self.assertEqual(tool_payload["results"], [])
        self.assertIn("No FAQ entries", tool_payload["note"])

    def test_llm_error_propagates(self):
        client = FakeClient([OpenRouterError("provider down")])

        with self.assertRaises(OpenRouterError):
            faq_agent.answer_faq_question("question", client=client)

    def test_empty_question_raises_before_any_llm_call(self):
        client = FakeClient([message(content="never used")])

        with self.assertRaises(ValueError):
            faq_agent.answer_faq_question("   ", client=client)

        self.assertEqual(client.calls, [])

    def test_direct_answer_does_not_force_a_search(self):
        client = FakeClient([message(content="Hello! How can I help?")])

        with mock.patch.object(faq_agent, "search_faqs") as search:
            answer = faq_agent.answer_faq_question("hi", client=client)

        self.assertEqual(answer, "Hello! How can I help?")
        search.assert_not_called()
        self.assertEqual(len(client.calls), 1)

    def test_empty_assistant_response_raises_agent_error(self):
        client = FakeClient([message(content="")])

        with self.assertRaises(faq_agent.AgentError):
            faq_agent.answer_faq_question("question", client=client)

    def test_search_tool_schema_requires_query(self):
        function = faq_agent.SEARCH_TOOL["function"]
        self.assertEqual(function["name"], "search")
        self.assertEqual(function["parameters"]["required"], ["query"])


@override_settings(EMBEDDINGS=FAKE)
class AgentSearchWiringTests(TestCase):
    """The tool calls the real selector, not a duplicate search implementation."""

    def setUp(self):
        self.course = Course.objects.create(
            course_name="Mathematics", course_fees=1200, course_type="Core"
        )
        self.faq = Faq.objects.create(
            course=self.course,
            faq_question="Refund policy?",
            faq_answer="Two weeks.",
        )
        embed_row(self.faq, Faq)
        self.faq.save(update_fields=["embedding"])

    def test_real_search_results_are_passed_back_to_the_model(self):
        client = FakeClient(
            [
                message(
                    tool_calls=[tool_call("call_1", arguments='{"query": "refund"}')]
                ),
                message(content="You have two weeks to request a refund."),
            ]
        )

        answer = faq_agent.answer_faq_question("Can I get a refund?", client=client)

        self.assertIn("two weeks", answer)
        tool_payload = json.loads(client.calls[1]["messages"][-1]["content"])
        self.assertEqual(len(tool_payload["results"]), 1)
        self.assertEqual(tool_payload["results"][0]["faq_id"], str(self.faq.pk))
        self.assertEqual(tool_payload["results"][0]["course_name"], "Mathematics")
