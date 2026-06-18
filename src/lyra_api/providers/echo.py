from lyra_api.providers.base import ProviderRequest, ProviderResponse


class EchoProvider:
    name = "echo"

    @property
    def available(self) -> bool:
        return True

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        latest_user_message = next(
            (
                message.content
                for message in reversed(request.messages)
                if message.role.value == "user"
            ),
            "",
        )
        return ProviderResponse(
            content=(
                "LYRA is running correctly, but no AI model is configured yet. "
                "Connect an OpenAI-compatible local or hosted model to generate "
                "full responses. I received: "
                f"{latest_user_message[:500]}"
            ),
            model="lyra-echo",
            provider=self.name,
        )

    async def close(self) -> None:
        return None
