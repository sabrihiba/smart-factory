from langchain_google_genai import ChatGoogleGenerativeAI

from shared.config import settings


def create_llm():
    if settings.LLM_PROVIDER != "gemini":
        raise ValueError("Unsupported LLM provider.")

    if not settings.LLM_API_KEY:
        raise ValueError("LLM_API_KEY is missing.")

    if not settings.LLM_MODEL:
        raise ValueError("LLM_MODEL is missing.")

    return ChatGoogleGenerativeAI(
        model=settings.LLM_MODEL,
        google_api_key=settings.LLM_API_KEY,
        temperature=settings.LLM_TEMPERATURE,
        timeout=settings.LLM_TIMEOUT,
        max_retries=settings.LLM_MAX_RETRIES,
    )
