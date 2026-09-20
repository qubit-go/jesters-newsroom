"""LipSyncService: High-level orchestrator coordinating lip-sync cue generation and animation rendering."""

from pathlib import Path
import shutil
import tempfile
from typing import Optional, Tuple, Union
from PIL import Image

from video.lipsync.models import (
    LipSyncError,
    LipSyncResult,
    MouthPlacement,
    JESTER_POC_MOUTH_PLACEMENT,
    validate_cue_timeline,
)
from video.lipsync.provenance import build_lipsync_provenance
from video.lipsync.provider import LipSyncProvider, MockLipSyncProvider
from video.lipsync.animation import (
    MouthSpriteRegistry,
    DeterministicMouthCompositor,
    validate_character_compatibility,
)
from video.lipsync.renderer import FFmpegLipSyncRenderer

try:
    from video.audio.models import AudioAsset
except ImportError:
    AudioAsset = None


class LipSyncService:
    """Service orchestrating lip-sync cue generation and animation rendering.
    
    Adheres strictly to architectural boundaries:
      - Lip-sync providers only receive audio and return cues.
      - AudioAsset.duration is the sole timing authority; Rhubarb's duration is discarded.
      - Cue generation (generate_cues) and video rendering (render_video) are cleanly decoupled.
      - Character visual identity is resolved through canonical character IDs.
    """

    def __init__(
        self,
        default_provider: Optional[LipSyncProvider] = None,
        renderer: Optional[FFmpegLipSyncRenderer] = None,
        sprites_base_dir: Optional[Path] = None,
    ):
        self._provider = default_provider or MockLipSyncProvider()
        self._renderer = renderer or FFmpegLipSyncRenderer()
        self._sprites_base_dir = sprites_base_dir

    def generate_cues(
        self,
        audio_path: Path,
        audio_duration: float,
        character_asset_id: str,
        audio_asset_id: Optional[str] = None,
        provider: Optional[LipSyncProvider] = None,
        terminal_silence_tolerance: float = 0.5,
    ) -> LipSyncResult:
        """Analyzes audio to produce validated mouth cues and provenance.
        
        Args:
            audio_path: Path to the audio file.
            audio_duration: Authoritative duration from Phase 5 AudioAsset.
            character_asset_id: Canonical character identifier.
            audio_asset_id: Identifier of audio asset (e.g. scene_id).
            provider: Specific provider override, otherwise default provider.
            terminal_silence_tolerance: Maximum permitted trailing silence.
            
        Returns:
            LipSyncResult containing cues, copied authoritative duration, and provenance.
        """
        active_provider = provider or self._provider
        audio_p = Path(audio_path).resolve()
        aud_id = audio_asset_id or audio_p.stem

        # 1. Provider analyzes audio ONLY
        raw_cues = active_provider.generate(audio_p)

        # 2. Validate cue timeline against authoritative AudioAsset duration
        validate_cue_timeline(
            cues=raw_cues,
            audio_duration=audio_duration,
            terminal_silence_tolerance=terminal_silence_tolerance,
        )

        # 3. Build durable provenance (including SHA-256 hash)
        provenance = build_lipsync_provenance(
            character_asset_id=character_asset_id,
            audio_asset_id=aud_id,
            audio_path=audio_p,
            provider_name=active_provider.provider_name,
            provider_version=active_provider.provider_version,
            provider_config_version=active_provider.provider_config_version,
            cue_count=len(raw_cues),
        )

        return LipSyncResult(
            audio_duration=audio_duration,
            cues=raw_cues,
            provenance=provenance,
        )

    def render_video(
        self,
        character_asset_path: Path,
        character_asset_id: str,
        audio_path: Path,
        lipsync_result: LipSyncResult,
        output_mp4_path: Path,
        character_asset_metadata: Optional[object] = None,
        production_context: Optional[object] = None,
        placement: Optional[MouthPlacement] = None,
        fps: int = 24,
    ) -> Path:
        """Renders mouth-animated video from character asset and lip-sync cues.
        
        Args:
            character_asset_path: Path to base character PNG (RGBA).
            character_asset_id: Canonical character asset ID.
            audio_path: Path to dialogue audio.
            lipsync_result: LipSyncResult containing cues and authoritative duration.
            output_mp4_path: Destination MP4 path.
            character_asset_metadata: Optional CharacterAssetMetadata for capability verification.
            production_context: Optional ProductionAssetContext for explicit asset authorization.
            placement: Mouth placement fixture (if None, taken from asset animation_metadata or default).
            fps: Frame rate.
            
        Returns:
            Path to rendered MP4.
        """
        char_p = Path(character_asset_path).resolve()
        aud_p = Path(audio_path).resolve()
        out_p = Path(output_mp4_path).resolve()

        if not char_p.is_file():
            raise FileNotFoundError(f"Character asset not found: {char_p}")
        if not aud_p.is_file():
            raise FileNotFoundError(f"Audio file not found: {aud_p}")

        # Determine whether we are in Production Mode
        # Invariant: Production Mode is entered whenever an authorized ProductionAssetContext is supplied,
        # or when the service is explicitly given an ANIMATION_BASE as the production character asset.
        is_production_mode = (production_context is not None)

        if production_context is not None:
            authorized_asset = production_context.require_asset(character_asset_id)
            if character_asset_metadata is None:
                character_asset_metadata = authorized_asset

        if character_asset_metadata is not None:
            asset_type = getattr(character_asset_metadata, "asset_type", None)
            asset_type_val = asset_type.value if hasattr(asset_type, "value") else str(asset_type)
            if asset_type_val == "animation_base":
                is_production_mode = True

        if is_production_mode:
            # Unconditional conflict check: explicit placement argument is FORBIDDEN in Production Mode
            if placement is not None:
                raise LipSyncError(
                    f"Supplying explicit 'placement' is invalid in Production Mode for character '{character_asset_id}'. "
                    "Authoritative animation metadata is mandatory and cannot be overridden."
                )

            # Authoritative metadata check: animation_metadata with mouth_placement is strictly required
            anim_meta = getattr(character_asset_metadata, "animation_metadata", None)
            if anim_meta is None or getattr(anim_meta, "mouth_placement", None) is None:
                raise LipSyncError(
                    f"Production rendering requires ANIMATION_BASE animation metadata containing mouth_placement for '{character_asset_id}'."
                )
            resolved_placement = anim_meta.mouth_placement
        else:
            # Low-Level / Test Mode: explicit placement is strictly required
            if placement is None:
                raise LipSyncError(
                    f"MouthPlacement must be provided explicitly in low-level rendering mode for '{character_asset_id}'."
                )
            resolved_placement = placement

        # 1. Resolve mouth sprite registry for character
        registry = MouthSpriteRegistry(
            character_id=character_asset_id,
            sprites_base_dir=self._sprites_base_dir,
        )

        # 2. Validate character identity and compatibility
        validate_character_compatibility(
            character_asset_metadata=character_asset_metadata,
            character_id=character_asset_id,
            target_character_key=registry.character_key,
        )

        # 3. Load base image and instantiate compositor
        base_img = Image.open(char_p)
        compositor = DeterministicMouthCompositor(
            base_character_image=base_img,
            sprite_registry=registry,
            placement=resolved_placement,
        )

        # 4. Render frames to temporary directory and invoke FFmpeg
        temp_dir = Path(tempfile.mkdtemp(prefix="lipsync_frames_"))
        try:
            compositor.render_frames(
                cues=lipsync_result.cues,
                audio_duration=lipsync_result.audio_duration,
                output_dir=temp_dir,
                fps=fps,
            )

            rendered = self._renderer.render(
                frames_dir=temp_dir,
                audio_path=aud_p,
                authoritative_audio_duration=lipsync_result.audio_duration,
                output_mp4_path=out_p,
                fps=fps,
            )
            return rendered
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def process(
        self,
        character_asset_path: Path,
        character_asset_id: str,
        audio_source: Union[Path, object],
        output_mp4_path: Path,
        audio_duration: Optional[float] = None,
        audio_asset_id: Optional[str] = None,
        character_asset_metadata: Optional[object] = None,
        production_context: Optional[object] = None,
        provider: Optional[LipSyncProvider] = None,
        placement: Optional[MouthPlacement] = None,
        fps: int = 24,
    ) -> Tuple[Path, LipSyncResult]:
        """Convenience method running cue generation and video rendering sequentially."""
        # Resolve audio path, duration, and ID from AudioAsset model or arguments
        if hasattr(audio_source, "audio_path") and hasattr(audio_source, "duration"):
            aud_path = Path(audio_source.audio_path)
            aud_dur = float(audio_source.duration)
            aud_id = getattr(audio_source, "scene_id", None) or aud_path.stem
        else:
            aud_path = Path(audio_source)
            if audio_duration is None:
                # If duration wasn't provided, read from WAV file header
                import wave
                with wave.open(str(aud_path), "rb") as wf:
                    frames = wf.getnframes()
                    rate = wf.getframerate()
                    aud_dur = frames / float(rate)
            else:
                aud_dur = float(audio_duration)
            aud_id = audio_asset_id or aud_path.stem

        result = self.generate_cues(
            audio_path=aud_path,
            audio_duration=aud_dur,
            character_asset_id=character_asset_id,
            audio_asset_id=aud_id,
            provider=provider,
        )

        rendered_mp4 = self.render_video(
            character_asset_path=character_asset_path,
            character_asset_id=character_asset_id,
            audio_path=aud_path,
            lipsync_result=result,
            output_mp4_path=output_mp4_path,
            character_asset_metadata=character_asset_metadata,
            production_context=production_context,
            placement=placement,
            fps=fps,
        )

        return rendered_mp4, result
