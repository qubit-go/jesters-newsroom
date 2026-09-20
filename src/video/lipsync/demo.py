"""Standalone CLI demonstration script for Phase 7A lip-sync vertical slice.

Consumes an existing character asset and dialogue audio file; produces a synchronized MP4.
No TTS coupling; no Phase 8 orchestration coupling.
"""

import argparse
from pathlib import Path
import sys

from video.lipsync.models import JESTER_POC_MOUTH_PLACEMENT, LipSyncError
from video.lipsync.provider import MockLipSyncProvider
from video.lipsync.rhubarb import RhubarbLipSyncProvider, is_rhubarb_available
from video.lipsync.service import LipSyncService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Jester's Newsroom — Phase 7A Lip-Sync Vertical Slice Demo"
    )
    parser.add_argument(
        "--character-base",
        "--character",
        dest="character_base",
        type=Path,
        default=Path("assets/visual_library/approved/JESTER_001_LIPSYNC_BASE.png"),
        help="Path to animation base character image (e.g. assets/visual_library/approved/JESTER_001_LIPSYNC_BASE.png)",
    )
    parser.add_argument(
        "--character-asset-id",
        type=str,
        default="JESTER_001_LIPSYNC_BASE",
        help="Animation base asset identifier (default: JESTER_001_LIPSYNC_BASE)",
    )
    parser.add_argument(
        "--audio",
        type=Path,
        required=True,
        help="Path to pre-existing dialogue audio WAV file",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Path to write rendered output MP4",
    )
    parser.add_argument(
        "--provider",
        type=str,
        choices=["mock", "rhubarb", "auto"],
        default="auto",
        help="Lip-sync provider to use (default: auto; uses rhubarb if available, else mock)",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=24,
        help="Frame rate for rendered animation (default: 24)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if not args.character_base.is_file():
        print(f"Error: Character base asset not found: {args.character_base}", file=sys.stderr)
        sys.exit(1)
    if not args.audio.is_file():
        print(f"Error: Audio file not found: {args.audio}", file=sys.stderr)
        sys.exit(1)

    # Fail fast: strictly require ANIMATION_BASE
    from video.visuals.library import VisualAssetLibrary
    from video.visuals.models import VisualAssetType
    library = VisualAssetLibrary()
    library.seed_foundation_assets()
    asset = library.get_asset(args.character_asset_id)
    if asset is not None:
        if asset.asset_type != VisualAssetType.ANIMATION_BASE:
            print(
                f"Error: Asset '{args.character_asset_id}' has asset_type='{asset.asset_type.value}'; "
                f"lip-sync animation requires asset_type='animation_base'.",
                file=sys.stderr,
            )
            sys.exit(1)
        character_asset_metadata = asset
        placement = None
    else:
        if "REF_MASTER" in args.character_asset_id:
            print(
                f"Error: Asset '{args.character_asset_id}' has asset_type='character_reference'; "
                f"lip-sync animation requires asset_type='animation_base'.",
                file=sys.stderr,
            )
            sys.exit(1)
        character_asset_metadata = None
        placement = JESTER_POC_MOUTH_PLACEMENT

    # Select provider
    if args.provider == "rhubarb":
        provider = RhubarbLipSyncProvider()
    elif args.provider == "mock":
        provider = MockLipSyncProvider()
    else:
        if is_rhubarb_available():
            print("Detected system Rhubarb; using RhubarbLipSyncProvider.")
            provider = RhubarbLipSyncProvider()
        else:
            print("Rhubarb binary not detected; falling back to MockLipSyncProvider.")
            provider = MockLipSyncProvider()

    print(f"Executing Phase 7A Lip-Sync Slice:")
    print(f"  Animation Base: {args.character_base} ({args.character_asset_id})")
    print(f"  Audio:          {args.audio}")
    print(f"  Provider:       {provider.provider_name} (version: {provider.provider_version})")
    print(f"  Output:         {args.output}")

    service = LipSyncService()
    try:
        mp4_path, result = service.process(
            character_asset_path=args.character_base,
            character_asset_id=args.character_asset_id,
            audio_source=args.audio,
            output_mp4_path=args.output,
            character_asset_metadata=character_asset_metadata,
            provider=provider,
            placement=placement,
            fps=args.fps,
        )
    except LipSyncError as e:
        print(f"\nLip-Sync Failed: {e}", file=sys.stderr)
        sys.exit(1)

    file_size_kb = mp4_path.stat().st_size / 1024.0
    print("\n✓ Lip-Sync Rendering Completed Successfully!")
    print(f"  Rendered Video:  {mp4_path}")
    print(f"  File Size:       {file_size_kb:.1f} KB")
    print(f"  Audio Duration:  {result.audio_duration:.3f} s")
    print(f"  Mouth Cues:      {len(result.cues)}")
    print(f"  Audio SHA-256:   {result.provenance.source_audio_hash[:16]}...")
    print(f"  Provenance ID:   {result.provenance.provider_name}:{result.provenance.provider_config_version}")


if __name__ == "__main__":
    main()
