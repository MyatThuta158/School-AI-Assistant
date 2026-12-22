"""The chatbot endpoint: one question in, one answer out."""

import logging

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from catalog.serializers import (
    ChatErrorSerializer,
    ChatRequestSerializer,
    ChatResponseSerializer,
)
from catalog.services.faq_agent import AgentError, answer_faq_question
from catalog.services.openrouter import OpenRouterError

logger = logging.getLogger(__name__)


class ChatUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The chatbot is unavailable. Please try again shortly."
    default_code = "chat_unavailable"


class ChatNoAnswer(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = (
        "The chatbot could not produce an answer. Please rephrase the question."
    )
    default_code = "chat_no_answer"


class ChatView(APIView):
    """Ask the school chatbot a question."""

    # Stricter than the catalog default: every call spends the project's LLM quota, so reads
    # being public does not make this public.
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "chat"

    @extend_schema(
        operation_id="chat_create",
        summary="Ask the school chatbot",
        description=(
            "Answers from the course catalog, FAQs and class timetable. Requires a logged-in "
            "user. To ask a follow-up, send the earlier turns in `history`."
        ),
        tags=["chat"],
        request=ChatRequestSerializer,
        responses={
            200: ChatResponseSerializer,
            400: OpenApiResponse(description="Invalid question or history."),
            403: OpenApiResponse(ChatErrorSerializer, description="Not logged in."),
            429: OpenApiResponse(
                ChatErrorSerializer, description="Rate limit reached."
            ),
            502: OpenApiResponse(ChatErrorSerializer, description="No usable answer."),
            503: OpenApiResponse(ChatErrorSerializer, description="LLM unavailable."),
        },
    )
    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            answer = answer_faq_question(data["question"], history=data.get("history"))
        except OpenRouterError as exc:
            # The cause can name configuration (a missing key), so it stays in the log.
            logger.exception("Chat request failed: the language model is unavailable.")
            raise ChatUnavailable from exc
        except AgentError as exc:
            logger.exception("Chat request failed: the agent produced no answer.")
            raise ChatNoAnswer from exc

        return Response(ChatResponseSerializer({"answer": answer}).data)
