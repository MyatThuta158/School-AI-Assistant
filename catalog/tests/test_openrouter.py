"""Tests for the OpenRouter client wrapper (work item 008). No network is used."""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from openai import OpenAIError

from catalog.services.openrouter import OpenRouterClient, OpenRouterError

CONFIG = {
    "API_KEY": "test-key",
    "MODEL": "test/free-model",
    "BASE_URL": "https://openrouter.ai/api/v1",
    "TIMEOUT": 10,
}


def fake_openai(message=None, choices=None):
    if choices is None:
        choices = [SimpleNamespace(message=message)]
    completion = SimpleNamespace(choices=choices)
    create = mock.Mock(return_value=completion)
    sdk = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    return sdk, create


class OpenRouterClientTests(SimpleTestCase):
    def test_chat_sends_model_messages_tools_and_auto_choice(self):
        message = SimpleNamespace(content="hello")
        sdk, create = fake_openai(message)
        client = OpenRouterClient(config=CONFIG, client=sdk)
        messages = [{"role": "user", "content": "hi"}]
        tools = [{"type": "function", "function": {"name": "search"}}]

        result = client.chat(messages, tools)

        self.assertIs(result, message)
        kwargs = create.call_args.kwargs
        self.assertEqual(kwargs["model"], "test/free-model")
        self.assertEqual(kwargs["messages"], messages)
        self.assertEqual(kwargs["tools"], tools)
        self.assertEqual(kwargs["tool_choice"], "auto")
        self.assertEqual(kwargs["timeout"], 10.0)

    def test_missing_api_key_raises_clear_error(self):
        client = OpenRouterClient(config={"API_KEY": ""})

        with self.assertRaisesMessage(OpenRouterError, "OPENROUTER_API_KEY"):
            client.chat([{"role": "user", "content": "hi"}], [])

    def test_sdk_error_is_wrapped(self):
        sdk, create = fake_openai()
        create.side_effect = OpenAIError("boom")
        client = OpenRouterClient(config=CONFIG, client=sdk)

        with (
            self.assertLogs("catalog.services.openrouter", level="ERROR"),
            self.assertRaises(OpenRouterError),
        ):
            client.chat([{"role": "user", "content": "hi"}], [])

    def test_empty_choices_are_wrapped(self):
        sdk, _create = fake_openai(choices=[])
        client = OpenRouterClient(config=CONFIG, client=sdk)

        with (
            self.assertLogs("catalog.services.openrouter", level="ERROR"),
            self.assertRaises(OpenRouterError),
        ):
            client.chat([{"role": "user", "content": "hi"}], [])

    def test_client_is_built_with_openrouter_base_url_and_headers(self):
        with mock.patch("catalog.services.openrouter.OpenAI") as constructor:
            constructor.return_value.chat.completions.create.return_value = (
                SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
                )
            )
            config = {
                **CONFIG,
                "SITE_URL": "https://school.example",
                "APP_NAME": "School Assistant",
            }
            client = OpenRouterClient(config=config)

            client.chat([{"role": "user", "content": "hi"}], [])

        kwargs = constructor.call_args.kwargs
        self.assertEqual(kwargs["api_key"], "test-key")
        self.assertEqual(kwargs["base_url"], "https://openrouter.ai/api/v1")
        self.assertEqual(
            kwargs["default_headers"]["HTTP-Referer"], "https://school.example"
        )
        self.assertEqual(kwargs["default_headers"]["X-Title"], "School Assistant")
