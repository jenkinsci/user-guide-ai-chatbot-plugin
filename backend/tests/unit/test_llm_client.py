import pytest

from llm_client import get_llm_client


def test_github_copilot_never_sends_the_token_to_the_configured_base_url():
    client = get_llm_client(
        provider="github_copilot",
        model_name="claude-haiku-4.5",
        api_key="gho_test",
        base_url="https://api.groq.com/openai/v1/",
    )

    assert client.model_name == "claude-haiku-4.5"
    assert client.openai_api_key.get_secret_value() == "gho_test"
    assert client.openai_api_base == "https://api.githubcopilot.com"


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="Unsupported AI provider: unknown"):
        get_llm_client(provider="unknown", model_name="any")
