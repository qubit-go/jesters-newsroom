import os
import pytest

# Ensure OPENAI_API_KEY is defined in test environment to satisfy CrewAI agent initialization
os.environ.setdefault("OPENAI_API_KEY", "mock-key-for-offline-testing")
os.environ["CREWAI_TRACING_ENABLED"] = "false"
