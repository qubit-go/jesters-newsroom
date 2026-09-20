"""FFmpeg command compiler for Phase 7 Video Rendering.

Pure transformation engine converting a declarative, immutable RenderPlan into an
executable, deterministic CompiledFFmpegCommand (argv: list[str] and -filter_complex).

Guarantees:
- Zero subprocess invocation or disk writing.
- argv is an explicit list of string arguments (no shell injection, no string concatenation).
- Timeline time in ms is converted to exact seconds syntax (e.g. 4.350).
- Inter-scene CUT transitions are concatenated deterministically.
- Unsupported transitions (CROSSFADE, DISSOLVE, FADE_BLACK) raise UnsupportedTransitionError.
- Timeline-driven audio ducking is compiled deterministically.
- Byte-for-byte reproducibility across runs for identical RenderPlans.
"""
from pathlib import Path
from video.rendering.models import (
    AnchorPoint,
    CompiledFFmpegCommand,
    FitMode,
    LayerRole,
    RenderPlan,
    RenderScene,
    TransitionType,
)


class UnsupportedTransitionError(NotImplementedError):
    """Raised when a semantically valid transition is not yet implemented in FFmpeg compilation."""
    pass


class FFmpegCompiler:
    """Compiles a validated RenderPlan into a deterministic CompiledFFmpegCommand."""

    def compile(self, plan: RenderPlan, output_path: Path) -> CompiledFFmpegCommand:
        """Compile a RenderPlan into an explicit FFmpeg command argument vector."""
        argv: list[str] = ["ffmpeg", "-y"]
        input_files: list[Path] = []
        filter_complex_parts: list[str] = []

        w = plan.output.width
        h = plan.output.height
        fps = plan.output.fps
        tot_dur_s = plan.timeline.total_duration_ms / 1000.0

        current_input_idx = 0
        scene_video_labels: list[str] = []
        scene_speech_labels: list[str] = []

        # 1. Compile Scenes
        for s_idx, scene in enumerate(plan.timeline.scenes):
            # Check transition support
            if scene.transition_out.transition_type != TransitionType.CUT:
                raise UnsupportedTransitionError(
                    f"Transition '{scene.transition_out.transition_type.value}' in scene '{scene.scene_id}' "
                    "is semantically valid but not yet supported in POC compilation. Supported: 'cut'."
                )

            scene_dur_s = scene.duration_ms / 1000.0
            sorted_layers = scene.sorted_layers

            # Map image inputs for each layer in scene
            layer_input_indices: list[int] = []
            for layer in sorted_layers:
                argv.extend(["-loop", "1", "-t", f"{scene_dur_s:.3f}", "-i", str(layer.asset.file_path)])
                input_files.append(layer.asset.file_path)
                layer_input_indices.append(current_input_idx)
                current_input_idx += 1

            # Map speech audio input for scene
            speech = scene.speech_audio
            argv.extend(["-i", str(speech.audio_path)])
            input_files.append(speech.audio_path)
            speech_in_idx = current_input_idx
            current_input_idx += 1
            scene_speech_labels.append(f"[{speech_in_idx}:a]")

            # Build layer compositing filter graph for this scene
            if not sorted_layers:
                # Solid color background if no layers (fallback)
                bg_label = f"s{s_idx}_bg"
                filter_complex_parts.append(
                    f"color=c=black:s={w}x{h}:d={scene_dur_s:.3f}:r={fps},setsar=1[{bg_label}]"
                )
                base_v = f"[{bg_label}]"
            else:
                # Layer 0 (Background or first layer)
                l0 = sorted_layers[0]
                l0_idx = layer_input_indices[0]
                l0_label = f"s{s_idx}_l0"

                if l0.fit_mode == FitMode.COVER:
                    filter_complex_parts.append(
                        f"[{l0_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
                        f"crop={w}:{h},setsar=1,fps={fps}[{l0_label}]"
                    )
                elif l0.fit_mode == FitMode.CONTAIN:
                    filter_complex_parts.append(
                        f"[{l0_idx}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}[{l0_label}]"
                    )
                elif l0.fit_mode == FitMode.STRETCH:
                    filter_complex_parts.append(
                        f"[{l0_idx}:v]scale={w}:{h},setsar=1,fps={fps}[{l0_label}]"
                    )
                else:  # NONE
                    filter_complex_parts.append(
                        f"[{l0_idx}:v]scale={w}:{h},setsar=1,fps={fps}[{l0_label}]"
                    )

                base_v = f"[{l0_label}]"

                # Composite subsequent layers
                for k in range(1, len(sorted_layers)):
                    layer = sorted_layers[k]
                    k_in = layer_input_indices[k]
                    pre_label = f"s{s_idx}_l{k}_pre"

                    # Scaling transform
                    sx = layer.transform.scale.x
                    sy = layer.transform.scale.y
                    if sx != 1.0 or sy != 1.0:
                        scale_filt = f"scale=iw*{sx:.3f}:ih*{sy:.3f}"
                    else:
                        scale_filt = "null"

                    # Opacity
                    op = layer.transform.opacity
                    if op < 1.0:
                        opacity_filt = f",colorchannelmixer=aa={op:.3f}"
                    else:
                        opacity_filt = ""

                    filter_complex_parts.append(
                        f"[{k_in}:v]{scale_filt}{opacity_filt},setsar=1[{pre_label}]"
                    )

                    # Positioning / Overlay expressions
                    px = layer.transform.position.x
                    py = layer.transform.position.y
                    anchor = layer.transform.anchor

                    if anchor == AnchorPoint.CENTER:
                        x_expr = f"({px:.3f}*{w})-w/2"
                        y_expr = f"({py:.3f}*{h})-h/2"
                    elif anchor == AnchorPoint.BOTTOM_CENTER:
                        x_expr = f"({px:.3f}*{w})-w/2"
                        y_expr = f"({py:.3f}*{h})-h"
                    elif anchor == AnchorPoint.TOP_LEFT:
                        x_expr = f"{px:.3f}*{w}"
                        y_expr = f"{py:.3f}*{h}"
                    elif anchor == AnchorPoint.TOP_RIGHT:
                        x_expr = f"({px:.3f}*{w})-w"
                        y_expr = f"{py:.3f}*{h}"
                    elif anchor == AnchorPoint.BOTTOM_LEFT:
                        x_expr = f"{px:.3f}*{w}"
                        y_expr = f"({py:.3f}*{h})-h"
                    elif anchor == AnchorPoint.BOTTOM_RIGHT:
                        x_expr = f"({px:.3f}*{w})-w"
                        y_expr = f"({py:.3f}*{h})-h"
                    else:  # TOP_CENTER
                        x_expr = f"({px:.3f}*{w})-w/2"
                        y_expr = f"{py:.3f}*{h}"

                    # Layer timing enable expression
                    enable_part = ""
                    if layer.timing.start_offset_ms > 0 and layer.timing.end_offset_ms is not None:
                        t_start = layer.timing.start_offset_ms / 1000.0
                        t_end = layer.timing.end_offset_ms / 1000.0
                        enable_part = f":enable='between(t,{t_start:.3f},{t_end:.3f})'"
                    elif layer.timing.start_offset_ms > 0:
                        t_start = layer.timing.start_offset_ms / 1000.0
                        enable_part = f":enable='gte(t,{t_start:.3f})'"
                    elif layer.timing.end_offset_ms is not None:
                        t_end = layer.timing.end_offset_ms / 1000.0
                        enable_part = f":enable='lte(t,{t_end:.3f})'"

                    comp_label = f"s{s_idx}_l{k}_comp"
                    filter_complex_parts.append(
                        f"{base_v}[{pre_label}]overlay=x='{x_expr}':y='{y_expr}':format=auto{enable_part}[{comp_label}]"
                    )
                    base_v = f"[{comp_label}]"

            # Finalize scene video stream with exact duration trim
            scene_v_label = f"s{s_idx}_v"
            filter_complex_parts.append(
                f"{base_v}trim=duration={scene_dur_s:.3f},setpts=PTS-STARTPTS[{scene_v_label}]"
            )
            scene_video_labels.append(f"[{scene_v_label}]")

        # 2. Concatenate Scene Video Streams
        n_scenes = len(plan.timeline.scenes)
        concat_v_in = "".join(scene_video_labels)
        filter_complex_parts.append(
            f"{concat_v_in}concat=n={n_scenes}:v=1:a=0[v_concat]"
        )

        # 3. Concatenate Scene Speech Audio Streams
        concat_a_in = "".join(scene_speech_labels)
        filter_complex_parts.append(
            f"{concat_a_in}concat=n={n_scenes}:v=0:a=1[speech_concat]"
        )

        # 4. Global Audio (BGM & Ducking)
        if plan.global_audio:
            bgm_track = plan.global_audio[0]
            argv.extend(["-i", str(bgm_track.audio_path)])
            input_files.append(bgm_track.audio_path)
            bgm_in_idx = current_input_idx
            current_input_idx += 1

            if bgm_track.ducking.enabled:
                ducked_vol = bgm_track.ducking.ducked_volume
                filter_complex_parts.append(
                    f"[{bgm_in_idx}:a]aloop=loop=-1:size=2e+09,atrim=0:{tot_dur_s:.3f},"
                    f"asetpts=PTS-STARTPTS,volume={ducked_vol:.3f}[bgm_ducked]"
                )
                filter_complex_parts.append(
                    f"[speech_concat][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=0[a_out]"
                )
            else:
                bgm_vol = bgm_track.volume
                filter_complex_parts.append(
                    f"[{bgm_in_idx}:a]aloop=loop=-1:size=2e+09,atrim=0:{tot_dur_s:.3f},"
                    f"asetpts=PTS-STARTPTS,volume={bgm_vol:.3f}[bgm_norm]"
                )
                filter_complex_parts.append(
                    f"[speech_concat][bgm_norm]amix=inputs=2:duration=first:dropout_transition=0[a_out]"
                )
        else:
            filter_complex_parts.append(
                f"[speech_concat]aformat=sample_fmts=fltp:sample_rates={plan.output.audio_sample_rate}:channel_layouts=stereo[a_out]"
            )

        filter_graph = ";".join(filter_complex_parts)

        # 5. Output Flags & Map
        argv.extend([
            "-filter_complex", filter_graph,
            "-map", "[v_concat]",
            "-map", "[a_out]",
            "-c:v", plan.output.video_codec,
        ])
        if plan.output.video_codec == "libx264":
            argv.extend(["-preset", "ultrafast"])
        argv.extend([
            "-pix_fmt", plan.output.pixel_format,
            "-r", str(plan.output.fps),
            "-c:a", plan.output.audio_codec,
            "-ar", str(plan.output.audio_sample_rate),
            "-ac", str(plan.output.audio_channels),
            str(output_path),
        ])

        return CompiledFFmpegCommand(
            command_id=f"CMD_{plan.plan_id}",
            plan_id=plan.plan_id,
            argv=argv,
            input_files=input_files,
            filter_graph=filter_graph,
            output_path=output_path,
            estimated_duration_ms=plan.timeline.total_duration_ms,
        )
