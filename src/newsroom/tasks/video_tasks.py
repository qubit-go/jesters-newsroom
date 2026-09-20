"""Phase 2 & Phase 4 — Video Script Generation & Provenance Preservation.

Principle:
- Newsroom decides WHAT is true.
- Jester decides HOW to present it.
- FFmpeg decides HOW to render it.

Never allow FFmpeg, TTS, or the visual layer to modify factual claims.
Scenes preserve explicit traceability to underlying newsroom claims via claim_ids.
Internal claim IDs belong strictly to metadata/claim_ids; they must NEVER appear in spoken dialogue.
"""
from crewai import Agent, Task
from newsroom.models import (
    ClaimVerificationStatus,
    JesterReport,
    JesterVideoScript,
    ProvenanceIssue,
    ProvenanceIssueType,
    ScriptValidationResult,
    SeniorReport,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)


def validate_dialogue_provenance(script: JesterVideoScript) -> None:
    """Validates that internal claim IDs are strictly separated from spoken dialogue.

    claim_ids are internal provenance metadata. They must NEVER appear in dialogue.
    When referring to a claim, dialogue must refer to its substantive factual content
    naturally rather than its identifier (e.g. 'CLM-001', 'CLM-CTX-005').

    Raises:
        ValueError: If any claim_id is leaked into the dialogue of any scene.
    """
    for scene in script.scenes:
        for claim_id in scene.claim_ids:
            if claim_id in scene.dialogue:
                raise ValueError(
                    f"Claim ID {claim_id!r} leaked into spoken dialogue for scene {scene.scene_id}: "
                    f"\"{scene.dialogue}\""
                )


def validate_dialogue_completeness(script: JesterVideoScript) -> None:
    """Validates that spoken dialogue is complete and not truncated with trailing ellipses.

    Invariant:
        Every dialogue string must contain complete, intentional spoken content
        and must not be artificially truncated.

    Any dialogue ending in trailing ASCII '...' or Unicode '…' is rejected as truncated.
    Internal pauses (e.g. 'Wait... what?', 'Wait—did you hear that?') are permitted,
    provided the spoken dialogue itself continues to a complete ending and is not left cut off.

    Raises:
        ValueError: If any scene's dialogue ends with '...' or '…'.
    """
    for scene in script.scenes:
        cleaned = scene.dialogue.rstrip()
        if cleaned.endswith(("...", "…")):
            raise ValueError(
                f"Dialogue appears truncated for scene {scene.scene_id}: {scene.dialogue!r}"
            )


def validate_script_provenance(
    script: JesterVideoScript,
    senior_report: SeniorReport,
    strict: bool = False,
) -> ScriptValidationResult:
    """Audits a JesterVideoScript to ensure all referenced claim_ids originate from the SeniorReport.

    Pure, deterministic, local validation without external network or LLM calls.
    Uses O(1) indexed lookup and deduplicates claim references while retaining scene traceability.

    Semantic Model:
    - VERIFIED: valid, no warnings (clean factual claim)
    - PROBABLE: valid, produces warning (PROBABLE_CLAIM)
    - DISPUTED: valid, produces warning (DISPUTED_CLAIM)
    - UNSUPPORTED: valid, produces warning (UNSUPPORTED_CLAIM)
    - PHANTOM_CLAIM: invalid (provenance failure); blocks in strict=True

    Also enforces dialogue/provenance separation and dialogue completeness in strict mode:
    - Claim IDs must not leak into spoken dialogue.
    - Dialogue must be complete without trailing truncation ellipses.

    Args:
        script: The candidate JesterVideoScript to validate.
        senior_report: The authoritative SeniorReport containing verified claims.
        strict: If True, raises ValueError when any PHANTOM_CLAIM, dialogue leak, or truncation is found.

    Returns:
        ScriptValidationResult exposing is_valid, has_warnings, issues, phantom_claims,
        referenced_claims, and claim_to_scenes.
    """
    # In strict mode, enforce dialogue provenance separation and completeness
    if strict:
        validate_dialogue_provenance(script)
        validate_dialogue_completeness(script)

    # 1. Index verified claims once for O(1) resolution
    claims_by_id = {
        claim.claim_id: claim
        for claim in senior_report.verified_claims
    }

    # 2. Map all referenced claim IDs to the scenes that reference them (preserving traceability)
    claim_to_scenes: dict[str, list[str]] = {}
    for scene in script.scenes:
        for cid in scene.claim_ids:
            if cid not in claim_to_scenes:
                claim_to_scenes[cid] = []
            claim_to_scenes[cid].append(scene.scene_id)

    issues: list[ProvenanceIssue] = []
    phantom_claims: list[str] = []
    referenced_claims: dict[str, ClaimVerificationStatus] = {}

    # 3. Deduplicate evaluation: evaluate each referenced claim ID once across all scenes
    for cid, referencing_scenes in claim_to_scenes.items():
        scene_str = ", ".join(f"'{s}'" for s in referencing_scenes)
        if cid not in claims_by_id:
            phantom_claims.append(cid)
            issues.append(
                ProvenanceIssue(
                    issue_type=ProvenanceIssueType.PHANTOM_CLAIM,
                    claim_id=cid,
                    scene_ids=referencing_scenes,
                    message=(
                        f"PHANTOM_CLAIM in scene(s) {scene_str}: "
                        f"claim_id '{cid}' was not established or verified in the SeniorReport."
                    ),
                    status=None,
                )
            )
        else:
            vc = claims_by_id[cid]
            referenced_claims[cid] = vc.status
            if vc.status == ClaimVerificationStatus.UNSUPPORTED:
                issues.append(
                    ProvenanceIssue(
                        issue_type=ProvenanceIssueType.UNSUPPORTED_CLAIM,
                        claim_id=cid,
                        scene_ids=referencing_scenes,
                        message=(
                            f"UNSUPPORTED_CLAIM in scene(s) {scene_str}: "
                            f"claim '{cid}' is UNSUPPORTED. Presentation must explain/debunk rather than state as fact."
                        ),
                        status=vc.status,
                    )
                )
            elif vc.status == ClaimVerificationStatus.DISPUTED:
                issues.append(
                    ProvenanceIssue(
                        issue_type=ProvenanceIssueType.DISPUTED_CLAIM,
                        claim_id=cid,
                        scene_ids=referencing_scenes,
                        message=(
                            f"DISPUTED_CLAIM in scene(s) {scene_str}: "
                            f"claim '{cid}' is DISPUTED. Presentation must address contradictory evidence."
                        ),
                        status=vc.status,
                    )
                )
            elif vc.status == ClaimVerificationStatus.PROBABLE:
                issues.append(
                    ProvenanceIssue(
                        issue_type=ProvenanceIssueType.PROBABLE_CLAIM,
                        claim_id=cid,
                        scene_ids=referencing_scenes,
                        message=(
                            f"PROBABLE_CLAIM in scene(s) {scene_str}: "
                            f"claim '{cid}' is PROBABLE. Presentation should reflect likelihood rather than absolute certainty."
                        ),
                        status=vc.status,
                    )
                )
            elif vc.status == ClaimVerificationStatus.VERIFIED:
                # VERIFIED -> clean factual claim, valid with no warning
                pass

    is_valid = (len(phantom_claims) == 0)
    has_warnings = any(i.issue_type != ProvenanceIssueType.PHANTOM_CLAIM for i in issues)

    if strict and phantom_claims:
        phantom_msgs = [i.message for i in issues if i.issue_type == ProvenanceIssueType.PHANTOM_CLAIM]
        raise ValueError(
            f"Script provenance validation failed with {len(phantom_claims)} phantom claim(s):\n"
            + "\n".join(phantom_msgs)
        )

    return ScriptValidationResult(
        is_valid=is_valid,
        has_warnings=has_warnings,
        issues=issues,
        phantom_claims=phantom_claims,
        referenced_claims=referenced_claims,
        claim_to_scenes=claim_to_scenes,
    )


def generate_script_from_newsroom(
    senior_report: SeniorReport,
    jester_report: JesterReport,
    target_duration: float = 60.0,
) -> JesterVideoScript:
    """Deterministic, provenance-preserving candidate video script generator.

    Constructs a candidate video script where:
    - Senior scenes state verified facts naturally without narrating internal claim IDs.
    - Jester scenes provide comedic commentary referencing underlying claim content naturally.
    - claim_ids maintain rigorous provenance traceability in the metadata channel.
    - Spoken dialogue contains strictly natural-language speech intended for actors/TTS.
    """
    scenes: list[VideoScene] = []
    claims = senior_report.verified_claims

    # Scene 1: Hook / Intro
    scenes.append(
        VideoScene(
            scene_id="SCENE-001",
            beat=VideoBeat.HOOK,
            target_duration=4.0,
            speaker=VideoSpeaker.SENIOR,
            claim_ids=[],
            dialogue=f"Top story: {senior_report.headline}.",
            visual="Anchor at broadcast news desk with breaking news graphic banner.",
            caption=f"BREAKING: {senior_report.headline[:60]}...",
            transition="fade_in",
            sound_effect="news_intro_chime",
        )
    )

    # Scene 2..N: Fact + Satire pairs for verified claims
    scene_idx = 2
    for vc in claims[:3]:  # Select up to top 3 core claims for a concise ~30-60s candidate video
        status_label = vc.status.value
        senior_line = f"Official verification indicates this is {status_label}: {vc.explanation}"

        scenes.append(
            VideoScene(
                scene_id=f"SCENE-{scene_idx:03d}",
                beat=VideoBeat.LEAD_FACT if scene_idx == 2 else VideoBeat.CONTEXT_DISPUTE,
                target_duration=5.0,
                speaker=VideoSpeaker.SENIOR,
                claim_ids=[vc.claim_id],
                dialogue=senior_line,
                visual=f"Split-screen graphic showing document evidence and status badge: {status_label}.",
                caption=f"[{status_label}] {vc.claim_id}",
                transition="cut",
                sound_effect=None,
            )
        )
        scene_idx += 1

        # Jester satirical punchline (natural language, zero claim IDs in dialogue)
        scenes.append(
            VideoScene(
                scene_id=f"SCENE-{scene_idx:03d}",
                beat=VideoBeat.REACTION if scene_idx == 3 else VideoBeat.INTERPRETATION,
                target_duration=4.5,
                speaker=VideoSpeaker.JESTER,
                claim_ids=[vc.claim_id],
                dialogue=f"Wait, so the rumor mill said one thing, but official records said '{status_label}'? Classic!",
                visual="Jester popping in with exaggerated comedic expression and caution tape.",
                caption=f"Reality check: {vc.claim_id}",
                transition="whip_pan",
                sound_effect="record_scratch" if status_label in ("DISPUTED", "UNSUPPORTED") else "ding",
            )
        )
        scene_idx += 1

    # Final Outro Scene: Jester sign-off
    outro_line = jester_report.humorous_headline
    scenes.append(
        VideoScene(
            scene_id=f"SCENE-{scene_idx:03d}",
            beat=VideoBeat.PUNCHLINE,
            target_duration=4.0,
            speaker=VideoSpeaker.JESTER,
            claim_ids=[],
            dialogue=f"Remember folks: {outro_line}. Good night!",
            visual="Jester taking a mock bow as studio lights dim and animated credits roll.",
            caption=f"{outro_line[:50]}...",
            transition="fade_out",
            sound_effect="rimshot",
        )
    )

    total_time = sum(s.target_duration for s in scenes)

    return JesterVideoScript(
        title=senior_report.headline,
        hook=jester_report.humorous_headline,
        target_duration=total_time,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=scenes,
    )


def create_video_script_task(
    agent: Agent,
    senior_report: SeniorReport,
    jester_report: JesterReport,
    target_duration: float = 30.0,
) -> Task:
    """CrewAI Task definition for generating a JesterVideoScript from newsroom reports."""
    claim_summary = "\n".join(
        f"- [{vc.claim_id}] ({vc.status.value}): {vc.explanation}"
        for vc in senior_report.verified_claims
    )

    return Task(
        description=(
            f"You are the Video Script Director.\n"
            f"Transform the verified newsroom findings and Jester satire into a JesterVideoScript.\n\n"
            f"Grounding Truth (Newsroom Decides WHAT is True):\n"
            f"Headline: {senior_report.headline}\n"
            f"Claims:\n{claim_summary}\n\n"
            f"Presentation Style (Jester Decides HOW to Present It):\n"
            f"Humorous Headline: {jester_report.humorous_headline}\n"
            f"Satirical Article: {jester_report.humorous_article}\n\n"
            f"CRITICAL DIALOGUE AND PROVENANCE SEPARATION RULES:\n"
            f"1. Spoken dialogue must contain ONLY natural-language speech intended to be spoken aloud.\n"
            f"2. claim_ids (e.g. 'CLM-001') are strictly metadata and must NEVER appear inside dialogue.\n"
            f"3. When referencing a claim, refer naturally to its factual content, NOT its ID code.\n"
            f"4. Attach supporting claim IDs solely to the scene's 'claim_ids' list: ['CLM-001'].\n"
            f"5. Target total script duration: ~{target_duration} seconds."
        ),
        expected_output="A structured JesterVideoScript conforming to the Pydantic data contract.",
        agent=agent,
        output_pydantic=JesterVideoScript,
    )
