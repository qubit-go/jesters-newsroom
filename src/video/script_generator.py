"""Phase 3 & Phase 4 — Video Script Generator.

Consumes canonical NewsroomResult to produce JesterVideoScript.
Grounded strictly in finalized SeniorReport and JesterReport:
- Does NOT perform web searches.
- Does NOT independently fact-check.
- Does NOT introduce new factual claims or phantom claim IDs.
- Preserves numbers, dates, names, quotations/paraphrases, uncertainty, disputed claims, and unresolved questions.
- If a claim is DISPUTED, the video MUST NOT present it as established fact.
- Comedic satire (Jester) is allowed, but changing underlying facts, numbers, dates, or dispute status is forbidden.

CRITICAL DIALOGUE / PROVENANCE SEPARATION:
- claim_ids are internal provenance metadata. They must NEVER appear in dialogue.
- VideoScene.dialogue contains ONLY natural-language speech intended to be spoken by an actor/TTS.
- Provenance claim_ids remain strictly attached to VideoScene.claim_ids.

Phase 4 Video Format: STANDARD_7_BEAT (~60 seconds total):
1. HOOK              (~5s)  → JESTER: Teaser / cold open
2. LEAD_FACT         (~10s) → SENIOR: Introduces the core verified fact
3. REACTION          (~10s) → JESTER: Comedic reaction to the lead fact
4. CONTEXT_DISPUTE   (~10s) → SENIOR: Provides context when useful, or explains genuine dispute/conflict if one exists
5. INTERPRETATION    (~10s) → JESTER: Delivers comedic interpretation / satirical take
6. TAKEAWAY          (~10s) → SENIOR: Delivers key takeaway and unresolved questions
7. PUNCHLINE         (~5s)  → JESTER: Punchline & closing sign-off
"""
import logging
from typing import Mapping
from newsroom.models import (
    ClaimVerificationStatus,
    JesterReport,
    JesterVideoScript,
    NewsroomResult,
    SeniorReport,
    VerifiedClaim,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)
from newsroom.tasks.video_tasks import (
    validate_dialogue_completeness,
    validate_dialogue_provenance,
)

logger = logging.getLogger("video.generator")


class VideoScriptGenerator:
    """Generates candidate JesterVideoScript from a finalized NewsroomResult."""

    def __init__(self):
        pass

    def generate(
        self,
        newsroom_result: NewsroomResult,
        target_duration: float = 60.0,
        use_live_llm: bool = False,
    ) -> JesterVideoScript:
        """Generates a candidate JesterVideoScript preserving factual claims and provenance.

        Args:
            newsroom_result: The canonical NewsroomResult containing senior_report and jester_report.
            target_duration: Desired approximate duration in seconds.
            use_live_llm: If True and live LLM is configured, attempts LLM synthesis with strict guardrails,
                          falling back to deterministic synthesis.

        Returns:
            A grounded JesterVideoScript following the STANDARD_7_BEAT format with strict dialogue/provenance separation.
        """
        senior_report = newsroom_result.senior_report
        jester_report = newsroom_result.jester_report

        if not senior_report or not jester_report:
            raise ValueError("NewsroomResult must contain both senior_report and jester_report.")

        script: JesterVideoScript | None = None
        if use_live_llm:
            try:
                candidate = self._generate_with_llm(
                    senior_report=senior_report,
                    jester_report=jester_report,
                    target_duration=target_duration,
                )
                validate_dialogue_provenance(candidate)
                validate_dialogue_completeness(candidate)
                script = candidate
            except Exception as e:
                logger.warning("LLM video script generation failed or produced invalid dialogue, falling back to deterministic generation: %s", e)

        if script is None:
            script = self._generate_deterministic(
                senior_report=senior_report,
                jester_report=jester_report,
                target_duration=target_duration,
            )

        # Enforce dialogue/provenance separation and dialogue completeness invariants
        validate_dialogue_provenance(script)
        validate_dialogue_completeness(script)
        return script

    def _generate_deterministic(
        self,
        senior_report: SeniorReport,
        jester_report: JesterReport,
        target_duration: float = 60.0,
    ) -> JesterVideoScript:
        """Deterministic, provenance-preserving video script generation for STANDARD_7_BEAT."""
        scenes: list[VideoScene] = []
        claims = senior_report.verified_claims

        # Separate claims into verified facts and non-verified claims (disputed, unsupported, probable)
        verified_facts = [c for c in claims if c.status == ClaimVerificationStatus.VERIFIED]
        disputed_claims = [c for c in claims if c.status == ClaimVerificationStatus.DISPUTED]
        other_non_verified = [
            c for c in claims
            if c.status in (ClaimVerificationStatus.UNSUPPORTED, ClaimVerificationStatus.PROBABLE)
        ]

        # Select primary lead claim (prefer VERIFIED; fallback to first available)
        primary_claim: VerifiedClaim | None = verified_facts[0] if verified_facts else (claims[0] if claims else None)

        # Select secondary claim for CONTEXT_DISPUTE beat:
        secondary_claim: VerifiedClaim | None = None
        if disputed_claims and disputed_claims[0] != primary_claim:
            secondary_claim = disputed_claims[0]
        elif other_non_verified and other_non_verified[0] != primary_claim:
            secondary_claim = other_non_verified[0]
        else:
            remaining_claims = [c for c in claims if c != primary_claim]
            if remaining_claims:
                secondary_claim = remaining_claims[0]

        # -------------------------------------------------------------------------
        # Beat 1: HOOK (~5s) → JESTER
        # -------------------------------------------------------------------------
        hook_text = jester_report.humorous_headline
        scenes.append(
            VideoScene(
                scene_id="SCENE-001",
                beat=VideoBeat.HOOK,
                target_duration=5.0,
                speaker=VideoSpeaker.JESTER,
                claim_ids=[],
                dialogue=f"Stop scrolling! Here's the story everyone is buzzing about: {hook_text}!",
                visual="High-energy cold open with Jester breaking the fourth wall and animated headline banner.",
                caption=f"HOOK: {hook_text[:60]}...",
                transition="fade_in",
                sound_effect="ding",
            )
        )

        # -------------------------------------------------------------------------
        # Beat 2: LEAD_FACT (~10s) → SENIOR
        # Natural spoken speech: mentions substantive topic/findings, NEVER claim IDs
        # -------------------------------------------------------------------------
        if primary_claim:
            cid = primary_claim.claim_id
            lead_explanation = primary_claim.explanation.strip()
            lead_dialogue = f"In our lead investigation: {senior_report.headline}. Verification confirms: {lead_explanation}"
            scenes.append(
                VideoScene(
                    scene_id="SCENE-002",
                    beat=VideoBeat.LEAD_FACT,
                    target_duration=10.0,
                    speaker=VideoSpeaker.SENIOR,
                    claim_ids=[cid],
                    dialogue=lead_dialogue,
                    visual=f"Broadcast news desk with breaking news graphic banner and verified source dossier for {cid}.",
                    caption=f"[{primary_claim.status.value}] {cid}: {senior_report.headline[:50]}...",
                    transition="cut",
                    sound_effect="news_intro_chime",
                )
            )
        else:
            scenes.append(
                VideoScene(
                    scene_id="SCENE-002",
                    beat=VideoBeat.LEAD_FACT,
                    target_duration=10.0,
                    speaker=VideoSpeaker.SENIOR,
                    claim_ids=[],
                    dialogue=f"Good evening. In our lead investigation: {senior_report.headline}. Official records have been thoroughly scrutinized.",
                    visual="Broadcast news desk with headline graphic banner.",
                    caption=f"BREAKING: {senior_report.headline[:60]}...",
                    transition="cut",
                    sound_effect="news_intro_chime",
                )
            )

        # -------------------------------------------------------------------------
        # Beat 3: REACTION (~10s) → JESTER
        # Natural spoken satire without ID codes
        # -------------------------------------------------------------------------
        if primary_claim:
            reaction_cids = [primary_claim.claim_id]
            reaction_dialogue = (
                "That's right, the official records are in, and reality actually showed up to work today!"
            )
        else:
            reaction_cids = []
            reaction_dialogue = "Hold onto your coffee, folks, because the facts are officially on the table!"

        scenes.append(
            VideoScene(
                scene_id="SCENE-003",
                beat=VideoBeat.REACTION,
                target_duration=10.0,
                speaker=VideoSpeaker.JESTER,
                claim_ids=reaction_cids,
                dialogue=reaction_dialogue,
                visual="Jester reacting with satirical graphics, expressive gestures, and animated emphasis overlay.",
                caption="REALITY CHECK",
                transition="whip_pan",
                sound_effect="bell",
            )
        )

        # -------------------------------------------------------------------------
        # Beat 4: CONTEXT_DISPUTE (~10s) → SENIOR
        # Natural spoken context or dispute, NEVER mentioning claim IDs
        # -------------------------------------------------------------------------
        if secondary_claim:
            sc_id = secondary_claim.claim_id
            sc_status = secondary_claim.status
            sc_expl = secondary_claim.explanation.strip()
            orig_claim = secondary_claim.original_claim.claim.strip()

            if sc_status == ClaimVerificationStatus.DISPUTED:
                context_dialogue = (
                    f"However, there is active dispute: while reports claim that '{orig_claim}', "
                    f"conflicting evidence shows: {sc_expl}"
                )
                visual_context = f"Dueling documents graphic contrasting disputed claims for {sc_id}."
                caption_context = f"[DISPUTED] {sc_id}"
            elif sc_status == ClaimVerificationStatus.UNSUPPORTED:
                context_dialogue = (
                    f"Crucially, claims that '{orig_claim}' are completely unsupported by facts. {sc_expl}"
                )
                visual_context = f"Fact-check stamp reading 'UNSUPPORTED' stamped over claim graphic for {sc_id}."
                caption_context = f"[UNSUPPORTED] {sc_id}"
            elif sc_status == ClaimVerificationStatus.PROBABLE:
                context_dialogue = (
                    f"Available evidence indicates this is probable, though pending further verification: {sc_expl}"
                )
                visual_context = f"Probable assessment meter graphic displaying confidence for {sc_id}."
                caption_context = f"[PROBABLE] {sc_id}"
            else:
                # VERIFIED claim serving as background context (no fabricated dispute)
                context_dialogue = f"Providing essential factual context: {sc_expl}"
                visual_context = f"Evidence dossier graphic outlining verified context for {sc_id}."
                caption_context = f"[CONTEXT] {sc_id}"

            scenes.append(
                VideoScene(
                    scene_id="SCENE-004",
                    beat=VideoBeat.CONTEXT_DISPUTE,
                    target_duration=10.0,
                    speaker=VideoSpeaker.SENIOR,
                    claim_ids=[sc_id],
                    dialogue=context_dialogue,
                    visual=visual_context,
                    caption=caption_context,
                    transition="cut",
                    sound_effect=None,
                )
            )
        else:
            summary_context = senior_report.summary
            scenes.append(
                VideoScene(
                    scene_id="SCENE-004",
                    beat=VideoBeat.CONTEXT_DISPUTE,
                    target_duration=10.0,
                    speaker=VideoSpeaker.SENIOR,
                    claim_ids=[],
                    dialogue=f"Providing deeper context to this development: {summary_context}",
                    visual="Infographic chart displaying contextual background data and timeline.",
                    caption="BACKGROUND & CONTEXT",
                    transition="cut",
                    sound_effect=None,
                )
            )

        # -------------------------------------------------------------------------
        # Beat 5: INTERPRETATION (~10s) → JESTER
        # Natural spoken satirical take, zero ID codes
        # -------------------------------------------------------------------------
        if secondary_claim and secondary_claim.status == ClaimVerificationStatus.DISPUTED:
            interp_cids = [secondary_claim.claim_id]
            interp_dialogue = (
                "So naturally, the rumor mill says one thing, official records say another, "
                "and the internet has already declared three different dates!"
            )
            interp_sfx = "record_scratch"
        elif secondary_claim and secondary_claim.status == ClaimVerificationStatus.UNSUPPORTED:
            interp_cids = [secondary_claim.claim_id]
            interp_dialogue = (
                "Zero proof, zero documentation, but why let pesky reality ruin a perfectly viral story?"
            )
            interp_sfx = "record_scratch"
        elif secondary_claim:
            interp_cids = [secondary_claim.claim_id]
            interp_dialogue = (
                "Which means everyone has an opinion, and none of them checked the receipts!"
            )
            interp_sfx = "ding"
        else:
            interp_cids = []
            interp_dialogue = "Which means the spin doctors are spinning, and the rest of us are just dizzy!"
            interp_sfx = "ding"

        scenes.append(
            VideoScene(
                scene_id="SCENE-005",
                beat=VideoBeat.INTERPRETATION,
                target_duration=10.0,
                speaker=VideoSpeaker.JESTER,
                claim_ids=interp_cids,
                dialogue=interp_dialogue,
                visual="Jester delivering satirical commentary with spinning question mark icons and split screen.",
                caption="COMEDIC TAKE",
                transition="whip_pan",
                sound_effect=interp_sfx,
            )
        )

        # -------------------------------------------------------------------------
        # Beat 6: TAKEAWAY (~10s) → SENIOR
        # -------------------------------------------------------------------------
        takeaway_text = senior_report.summary.rstrip(".")
        if senior_report.unresolved_questions:
            unresolved = senior_report.unresolved_questions[0]
            takeaway_dialogue = f"The key takeaway: {takeaway_text}. Meanwhile, critical questions remain unresolved: {unresolved}"
        else:
            takeaway_dialogue = f"The critical takeaway: {takeaway_text}. Analysts continue monitoring developments closely."

        scenes.append(
            VideoScene(
                scene_id="SCENE-006",
                beat=VideoBeat.TAKEAWAY,
                target_duration=10.0,
                speaker=VideoSpeaker.SENIOR,
                claim_ids=[],
                dialogue=takeaway_dialogue,
                visual="Investigative board highlighting key executive summary takeaway and pending questions.",
                caption="KEY TAKEAWAY",
                transition="cut",
                sound_effect=None,
            )
        )

        # -------------------------------------------------------------------------
        # Beat 7: PUNCHLINE (~5s) → JESTER
        # -------------------------------------------------------------------------
        outro_line = jester_report.humorous_headline
        scenes.append(
            VideoScene(
                scene_id="SCENE-007",
                beat=VideoBeat.PUNCHLINE,
                target_duration=5.0,
                speaker=VideoSpeaker.JESTER,
                claim_ids=[],
                dialogue=f"Stay sharp, stay skeptical, and remember: {outro_line}. Good night!",
                visual="Jester taking a dramatic bow as studio lights dim and verified source cards slide into view.",
                caption="FACTS FIRST · SATIRE SECOND",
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

    def _generate_with_llm(
        self,
        senior_report: SeniorReport,
        jester_report: JesterReport,
        target_duration: float = 60.0,
    ) -> JesterVideoScript:
        """CrewAI Task synthesis conforming to the STANDARD_7_BEAT format with strict guardrails."""
        from crewai import Agent, Crew, Task
        from newsroom.agents.llm_config import get_gemini_llm

        claim_summary = "\n".join(
            f"- [{vc.claim_id}] Status: {vc.status.value}\n"
            f"  Original claim: {vc.original_claim.claim}\n"
            f"  Senior explanation: {vc.explanation}"
            for vc in senior_report.verified_claims
        )

        unresolved_summary = "\n".join(f"- {q}" for q in senior_report.unresolved_questions) or "None"

        agent = Agent(
            role="Video Script Director",
            goal="Produce a natural 7-beat 60-second video script in STANDARD_7_BEAT format while strictly separating dialogue from provenance metadata.",
            backstory=(
                "You are an expert broadcast video director. You direct Senior (news anchor) and Jester (satirist). "
                "You strictly adhere to the STANDARD_7_BEAT narrative format with beats: "
                "HOOK (5s, JESTER), LEAD_FACT (10s, SENIOR), REACTION (10s, JESTER), "
                "CONTEXT_DISPUTE (10s, SENIOR), INTERPRETATION (10s, JESTER), "
                "TAKEAWAY (10s, SENIOR), and PUNCHLINE (5s, JESTER). "
                "CRITICAL INVARIANT: You NEVER include claim IDs (like 'CLM-001' or 'CLM-CTX-005') in spoken dialogue. "
                "Dialogue must be pure natural-language speech intended for an actor or voice synthesizer. "
                "Attach claim IDs only to the separate 'claim_ids' field for provenance tracking."
            ),
            llm=get_gemini_llm(),
            verbose=False,
        )

        task = Task(
            description=(
                f"Create a 7-beat JesterVideoScript in format 'standard_7_beat' (~60 seconds total) from verified findings.\n\n"
                f"Source Material:\n"
                f"Senior Headline: {senior_report.headline}\n"
                f"Senior Summary: {senior_report.summary}\n"
                f"Claims:\n{claim_summary}\n\n"
                f"Unresolved Questions:\n{unresolved_summary}\n\n"
                f"Jester Satirical Angle:\n"
                f"Humorous Headline: {jester_report.humorous_headline}\n"
                f"Satirical Article: {jester_report.humorous_article}\n\n"
                f"REQUIRED 7-BEAT SEQUENCE (approx. 60 seconds total):\n"
                f"1. beat='HOOK' (~5s, speaker='JESTER')\n"
                f"2. beat='LEAD_FACT' (~10s, speaker='SENIOR')\n"
                f"3. beat='REACTION' (~10s, speaker='JESTER')\n"
                f"4. beat='CONTEXT_DISPUTE' (~10s, speaker='SENIOR') - provide context or genuine dispute; do not fabricate disputes\n"
                f"5. beat='INTERPRETATION' (~10s, speaker='JESTER')\n"
                f"6. beat='TAKEAWAY' (~10s, speaker='SENIOR')\n"
                f"7. beat='PUNCHLINE' (~5s, speaker='JESTER')\n\n"
                f"CRITICAL DIALOGUE / PROVENANCE SEPARATION & COMPLETENESS RULES:\n"
                f"1. Spoken dialogue must contain ONLY natural-language speech. NEVER include claim IDs (e.g. 'CLM-001', 'CLM-CTX-005').\n"
                f"2. Every dialogue string must contain complete, intentional spoken content and must not be artificially truncated.\n"
                f"3. Never use '...' or '…' to indicate that dialogue has been shortened, omitted, or truncated. Every dialogue field must contain the complete spoken text.\n"
                f"4. Never shorten or abbreviate dialogue to satisfy a character limit; rewrite it as complete natural speech instead.\n"
                f"5. Refer naturally to substantive facts rather than ID codes.\n"
                f"6. You must NOT perform web searches or external research.\n"
                f"7. Attach supporting claim IDs solely to the 'claim_ids' list: {[vc.claim_id for vc in senior_report.verified_claims]}.\n"
                f"8. PRESERVE all numbers, dates, proper names, and uncertainty exactly as established.\n"
                f"9. If a claim is DISPUTED, the Senior must state the dispute and conflicting evidence naturally. It must NOT be stated as established fact.\n"
                f"10. If a claim is UNSUPPORTED, present it as unproven/debunked.\n"
                f"11. Format must be 'standard_7_beat'."
            ),
            expected_output="A structured JesterVideoScript conforming to the Pydantic data contract with 7 scenes in STANDARD_7_BEAT format, with complete natural dialogue and ZERO claim IDs.",
            agent=agent,
            output_pydantic=JesterVideoScript,
        )

        crew = Crew(agents=[agent], tasks=[task], verbose=False)
        out = crew.kickoff()
        if out.pydantic and isinstance(out.pydantic, JesterVideoScript):
            return out.pydantic
        return JesterVideoScript.model_validate_json(out.raw)


def apply_audio_durations(
    script: JesterVideoScript,
    audio_durations: Mapping[str, float],
) -> JesterVideoScript:
    """Updates scene durations from measured TTS audio durations.

    Principle:
    The initial scene target_durations in JesterVideoScript are approximate allocations (~60s).
    The eventual TTS audio duration determines the actual rendering duration.
    This helper maps audio durations (keyed by scene_id) onto the script, updating each scene's
    target_duration and recalculating the overall script target_duration while preserving
    format, beats, claims, and other fields.

    Args:
        script: The candidate JesterVideoScript.
        audio_durations: Mapping from scene_id (e.g. 'SCENE-001') to measured duration in seconds (float).

    Returns:
        A new JesterVideoScript with updated scene durations and total target_duration.
    """
    updated_scenes: list[VideoScene] = []
    for scene in script.scenes:
        if scene.scene_id in audio_durations:
            measured = float(audio_durations[scene.scene_id])
            # Create updated scene copy with actual audio duration
            updated_scenes.append(scene.model_copy(update={"target_duration": measured}))
        else:
            updated_scenes.append(scene.model_copy())

    new_total = sum(s.target_duration for s in updated_scenes)

    return script.model_copy(
        update={
            "scenes": updated_scenes,
            "target_duration": new_total,
        }
    )


def generate_video_script(
    newsroom_result: NewsroomResult,
    target_duration: float = 60.0,
    use_live_llm: bool = False,
) -> JesterVideoScript:
    """Convenience function to generate a JesterVideoScript from a NewsroomResult."""
    generator = VideoScriptGenerator()
    return generator.generate(
        newsroom_result=newsroom_result,
        target_duration=target_duration,
        use_live_llm=use_live_llm,
    )
