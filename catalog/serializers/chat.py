from rest_framework import serializers

MAX_QUESTION_LENGTH = 1000
MAX_TURN_LENGTH = 4000
MAX_HISTORY_TURNS = 20


class ChatTurnSerializer(serializers.Serializer):
    """One earlier message. `system` is not a choice, so a client cannot inject instructions."""

    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=MAX_TURN_LENGTH)


class ChatRequestSerializer(serializers.Serializer):
    # Every limit here bounds what one request can cost: the text is sent to a paid API.
    question = serializers.CharField(max_length=MAX_QUESTION_LENGTH)
    history = ChatTurnSerializer(
        many=True,
        required=False,
        max_length=MAX_HISTORY_TURNS,
        help_text="Earlier turns, oldest first. The server does not store conversations.",
    )


class ChatResponseSerializer(serializers.Serializer):
    answer = serializers.CharField()


class ChatErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()
