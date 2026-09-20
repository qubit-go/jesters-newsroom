import os
from dotenv import load_dotenv
from crewai import LLM

load_dotenv(override=True)


def get_configured_llm() -> LLM:
    """Returns the configured LLM supporting Gemini, OpenAI, or offline fallback."""
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    openai_key = os.environ.get("OPENAI_API_KEY")

    # Prefer Gemini since the user has active Gemini API quota
    if gemini_key:
        os.environ["GEMINI_API_KEY"] = gemini_key
        os.environ["GOOGLE_API_KEY"] = gemini_key
        model_name = os.environ.get("GEMINI_MODEL", "gemini/gemini-3.1-flash-lite")
        return LLM(model=model_name, api_key=gemini_key)
    elif openai_key and openai_key != "mock-key-for-offline-testing":
        return LLM(model="gpt-4o-mini", api_key=openai_key)
    else:
        # Offline fallback for tests without live credentials
        return LLM(model="gpt-4o-mini", api_key="mock-key-for-offline-testing")
