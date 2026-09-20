"""AI Newsroom: An educational proof-of-concept exploring agentic newsroom architecture."""

# Ensure CrewAI's CrewJSONEncoder serializes Pydantic HttpUrl objects cleanly
try:
    from crewai.utilities.crew_json_encoder import CrewJSONEncoder
    from pydantic import HttpUrl

    _orig_default = CrewJSONEncoder.default

    def _safe_crew_default(self, obj):
        if isinstance(obj, HttpUrl):
            return str(obj)
        return _orig_default(self, obj)

    CrewJSONEncoder.default = _safe_crew_default
except ImportError:
    pass

__version__ = "0.3.0"
