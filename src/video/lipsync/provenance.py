"""Provenance tracking and content hashing for lip-sync generation."""

import hashlib
from pathlib import Path
from typing import Optional

from video.lipsync.models import LipSyncProvenance


def compute_audio_sha256(audio_path: Path, chunk_size: int = 65536) -> str:
    """Computes SHA-256 hexadecimal hash of an audio file.
    
    Args:
        audio_path: Path to the audio file.
        chunk_size: Read buffer size in bytes.
        
    Returns:
        Hex-encoded SHA-256 digest.
        
    Raises:
        FileNotFoundError: If audio_path does not exist.
    """
    path = Path(audio_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found for hash calculation: {path}")

    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()


def build_lipsync_provenance(
    character_asset_id: str,
    audio_asset_id: str,
    audio_path: Path,
    provider_name: str,
    provider_version: Optional[str] = None,
    provider_config_version: Optional[str] = None,
    cue_count: int = 0,
) -> LipSyncProvenance:
    """Constructs a LipSyncProvenance record with computed audio hash.
    
    Args:
        character_asset_id: Canonical character asset ID.
        audio_asset_id: Canonical audio asset ID.
        audio_path: Path to audio file for content hashing.
        provider_name: Provider name ('mock', 'rhubarb', etc.).
        provider_version: Provider binary/adapter version.
        provider_config_version: Configuration version identifier.
        cue_count: Total cues produced.
        
    Returns:
        Constructed LipSyncProvenance instance.
    """
    audio_hash = compute_audio_sha256(audio_path)
    return LipSyncProvenance(
        character_asset_id=character_asset_id,
        audio_asset_id=audio_asset_id,
        source_audio_hash=audio_hash,
        provider_name=provider_name,
        provider_version=provider_version,
        provider_config_version=provider_config_version,
        cue_count=cue_count,
    )
