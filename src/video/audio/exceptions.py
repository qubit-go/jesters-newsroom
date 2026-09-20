"""Exceptions for Phase 5 — TTS & Audio Synthesis."""


class TTSError(Exception):
    """Base exception for all TTS and audio pipeline operations."""
    pass


class TTSConfigurationError(TTSError):
    """Raised when TTS provider configuration (e.g. credentials, region) is missing or invalid."""
    pass


class TTSSynthesisError(TTSError):
    """Raised when speech synthesis fails, is canceled, or produces invalid audio."""
    pass
