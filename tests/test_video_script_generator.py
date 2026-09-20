"""Tests for Phase 3 & Phase 4: Video Script Generator (src/video/script_generator.py).

Grounded in finalized SeniorReport and JesterReport:
- Consumes NewsroomResult -> produces JesterVideoScript.
- Does NOT perform web searches.
- Does NOT independently fact-check.
- Does NOT introduce new factual claims or phantom claim IDs.
- Preserves numbers, dates, names, quotations, uncertainty, disputed claims, and unresolved questions.
- DISPUTED claims are framed as conflicts, NEVER presented as established facts.

Phase 4 Refinement:
- Explicit VideoBeat enum:
  HOOK, LEAD_FACT, REACTION, CONTEXT_DISPUTE, INTERPRETATION, TAKEAWAY, PUNCHLINE
- VideoScene.beat explicitly identifies the scene's editorial purpose.
- JesterVideoScript.format == VideoFormat.STANDARD_7_BEAT ("standard_7_beat").
- Exact 7-beat sequence and speaker flow:
  1. HOOK            (~5s)  → JESTER
  2. LEAD_FACT       (~10s) → SENIOR
  3. REACTION        (~10s) → JESTER
  4. CONTEXT_DISPUTE (~10s) → SENIOR
  5. INTERPRETATION  (~10s) → JESTER
  6. TAKEAWAY        (~10s) → SENIOR
  7. PUNCHLINE       (~5s)  → JESTER
- CONTEXT_DISPUTE provides context without fabricating a dispute if none exists.
- Audio duration recalculation via apply_audio_durations().
"""
from datetime import date
import pytest
from unittest.mock import patch

from newsroom.models import (
    ClaimVerificationStatus,
    Evidence,
    EvidenceRelationship,
    HumanEditorialInput,
    JesterReport,
    JesterVideoScript,
    NewsClaim,
    NewsroomResult,
    ResearcherRole,
    ResearchReport,
    SeniorReport,
    Source,
    VerifiedClaim,
    VideoBeat,
    VideoFormat,
    VideoScene,
    VideoSpeaker,
)
from newsroom.tasks import validate_script_provenance
from video import VideoScriptGenerator, apply_audio_durations, generate_video_script


def build_complex_newsroom_result() -> NewsroomResult:
    """Builds a realistic NewsroomResult containing specific names, numbers, dates, and disputed claims."""
    source_rbi = Source(
        title="Reserve Bank of India Monetary Policy Statement",
        url="https://rbi.org.in/press/september-2026-omo",
        publisher="Reserve Bank of India",
        publication_date=date(2026, 9, 15),
        source_type="press_release",
    )
    ev_rbi = Evidence(
        source=source_rbi,
        excerpt="The Reserve Bank of India announced open market operation sales of government securities for ₹1 trillion in September 2026.",
        relationship=EvidenceRelationship.SUPPORTS,
    )
    ev_dispute = Evidence(
        source=source_rbi,
        excerpt="Market analysts cite overnight liquidity drain of ₹1 trillion, while Treasury officials project absorption over 60 days.",
        relationship=EvidenceRelationship.CONTRADICTS,
    )

    # 1. VERIFIED claim with specific number, date, and name
    c_verified = NewsClaim(
        claim_id="CLM-RBI-001",
        claim="RBI announced open-market sale of ₹1 trillion of government bonds in September 2026.",
        researcher_confidence=1.0,
        evidence=[ev_rbi],
    )
    vc_verified = VerifiedClaim(
        claim_id="CLM-RBI-001",
        original_claim=c_verified,
        status=ClaimVerificationStatus.VERIFIED,
        explanation="RBI gazette confirms ₹1 trillion open-market bond sale scheduled across September 2026.",
        relevant_evidence=[ev_rbi],
    )

    # 2. DISPUTED claim with timeline and transmission disagreement
    c_disputed = NewsClaim(
        claim_id="CLM-DISPUTE-002",
        claim="There is disagreement about when the policy takes effect and how fast liquidity drains.",
        researcher_confidence=0.85,
        evidence=[ev_dispute],
    )
    vc_disputed = VerifiedClaim(
        claim_id="CLM-DISPUTE-002",
        original_claim=c_disputed,
        status=ClaimVerificationStatus.DISPUTED,
        explanation="Treasury officials project a 60-day phased absorption, whereas money-market desks anticipate immediate overnight rate spikes.",
        relevant_evidence=[ev_dispute],
    )

    # 3. UNSUPPORTED viral claim
    c_unsupported = NewsClaim(
        claim_id="CLM-VIRAL-003",
        claim="Viral blogs claim the ₹1 trillion sale will cause a complete freeze of commercial bank lending by October 2026.",
        researcher_confidence=0.2,
        evidence=[],
    )
    vc_unsupported = VerifiedClaim(
        claim_id="CLM-VIRAL-003",
        original_claim=c_unsupported,
        status=ClaimVerificationStatus.UNSUPPORTED,
        explanation="No data or central bank communication supports an imminent commercial credit freeze.",
        relevant_evidence=[],
    )

    senior = SeniorReport(
        headline="RBI Announces ₹1 Trillion Bond Sale Amid Transmission Disagreement",
        summary="The Reserve Bank of India confirmed ₹1 trillion of open-market bond sales in September 2026, though market participants dispute transmission timing.",
        verified_claims=[vc_verified, vc_disputed, vc_unsupported],
        final_article="In a landmark monetary operation, Governor Das confirmed ₹1 trillion in sales...",
        unresolved_questions=[
            "Will 10-year sovereign bond yields surpass 7.25% by November 2026?",
            "How aggressively will state-run banks bid in the primary auctions?",
        ],
    )

    jester = JesterReport(
        humorous_headline="RBI Sucks ₹1 Trillion from Financial System, Leaving Bankers Scrambling for Loose Change",
        humorous_article="Hold onto your wallets: the central bank decided money markets had too much cash floating around!",
    )

    human_in = HumanEditorialInput(
        topic="RBI ₹1 trillion open market bond sales September 2026",
        editorial_direction="Scrutinize numbers, dates, and disputed market impacts.",
    )

    return NewsroomResult(
        human_input=human_in,
        junior_reports=[],
        senior_report=senior,
        jester_report=jester,
    )


def build_undisputed_newsroom_result() -> NewsroomResult:
    """Builds a NewsroomResult with only verified claims and NO disputes to test context without dispute."""
    source_clean = Source(
        title="ISRO Lunar Mission Update",
        url="https://isro.gov.in/chandrayaan-data",
        publisher="ISRO",
        publication_date=date(2026, 8, 20),
        source_type="press_release",
    )
    ev_clean1 = Evidence(
        source=source_clean,
        excerpt="The rover completed 100 meters of lunar surface navigation and confirmed mineral spectra.",
        relationship=EvidenceRelationship.SUPPORTS,
    )
    ev_clean2 = Evidence(
        source=source_clean,
        excerpt="The solar array generated 120 Watts of continuous power throughout the lunar daylight cycle.",
        relationship=EvidenceRelationship.SUPPORTS,
    )

    c1 = NewsClaim(
        claim_id="CLM-ISRO-001",
        claim="Rover completed 100 meters of navigation.",
        researcher_confidence=1.0,
        evidence=[ev_clean1],
    )
    vc1 = VerifiedClaim(
        claim_id="CLM-ISRO-001",
        original_claim=c1,
        status=ClaimVerificationStatus.VERIFIED,
        explanation="Telemetry confirms 100 meters navigated on the lunar regolith.",
        relevant_evidence=[ev_clean1],
    )

    c2 = NewsClaim(
        claim_id="CLM-ISRO-002",
        claim="Solar array produced 120 Watts continuous power.",
        researcher_confidence=1.0,
        evidence=[ev_clean2],
    )
    vc2 = VerifiedClaim(
        claim_id="CLM-ISRO-002",
        original_claim=c2,
        status=ClaimVerificationStatus.VERIFIED,
        explanation="Power subsystem reports stable 120 Watt generation across all lunar daylight cycles.",
        relevant_evidence=[ev_clean2],
    )

    senior = SeniorReport(
        headline="ISRO Rover Logs 100 Meters and Stable Solar Power",
        summary="ISRO confirmed nominal rover performance on the Moon, exceeding milestone parameters.",
        verified_claims=[vc1, vc2],
        final_article="Mission controllers celebrated as the lunar rover crossed the 100-meter mark...",
        unresolved_questions=["Will the rover survive the upcoming lunar night temperature drop?"],
    )

    jester = JesterReport(
        humorous_headline="Lunar Rover Crosses 100 Meters, Sets New Speed Record for Space Bureaucracy",
        humorous_article="100 meters on the Moon and not a single pothole or traffic light in sight!",
    )

    human_in = HumanEditorialInput(
        topic="ISRO Lunar Rover Navigation Milestone",
        editorial_direction="Highlight scientific achievements and navigation stats.",
    )

    return NewsroomResult(
        human_input=human_in,
        junior_reports=[],
        senior_report=senior,
        jester_report=jester,
    )


# =========================================================================
# Test 1 — Explicit Format
# =========================================================================
def test_explicit_format():
    """Verify script.format == VideoFormat.STANDARD_7_BEAT and 'standard_7_beat'."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res, target_duration=60.0)

    assert script.format == VideoFormat.STANDARD_7_BEAT
    assert script.format.value == "standard_7_beat"
    assert script.format == "standard_7_beat"


# =========================================================================
# Test 2 — Exact Beat Sequence
# =========================================================================
def test_exact_beat_sequence():
    """Verify generated scenes contain exactly the 7 beats in the exact prescribed order."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    expected_beats = [
        VideoBeat.HOOK,
        VideoBeat.LEAD_FACT,
        VideoBeat.REACTION,
        VideoBeat.CONTEXT_DISPUTE,
        VideoBeat.INTERPRETATION,
        VideoBeat.TAKEAWAY,
        VideoBeat.PUNCHLINE,
    ]

    actual_beats = [scene.beat for scene in script.scenes]
    assert actual_beats == expected_beats
    assert len(script.scenes) == 7


# =========================================================================
# Test 3 — Beat / Speaker Mapping
# =========================================================================
def test_beat_speaker_mapping():
    """Verify speaker assignments for every beat:
    HOOK            → JESTER
    LEAD_FACT       → SENIOR
    REACTION        → JESTER
    CONTEXT_DISPUTE → SENIOR
    INTERPRETATION  → JESTER
    TAKEAWAY        → SENIOR
    PUNCHLINE       → JESTER
    """
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    expected_mapping = [
        (VideoBeat.HOOK, VideoSpeaker.JESTER),
        (VideoBeat.LEAD_FACT, VideoSpeaker.SENIOR),
        (VideoBeat.REACTION, VideoSpeaker.JESTER),
        (VideoBeat.CONTEXT_DISPUTE, VideoSpeaker.SENIOR),
        (VideoBeat.INTERPRETATION, VideoSpeaker.JESTER),
        (VideoBeat.TAKEAWAY, VideoSpeaker.SENIOR),
        (VideoBeat.PUNCHLINE, VideoSpeaker.JESTER),
    ]

    for idx, (expected_beat, expected_speaker) in enumerate(expected_mapping):
        scene = script.scenes[idx]
        assert scene.beat == expected_beat, f"Scene {idx} beat mismatch: {scene.beat} != {expected_beat}"
        assert scene.speaker == expected_speaker, f"Scene {idx} speaker mismatch: {scene.speaker} != {expected_speaker}"


# =========================================================================
# Test 4 — Context Without Fabricated Dispute
# =========================================================================
def test_context_without_fabricated_dispute():
    """Verify that when no dispute exists, CONTEXT_DISPUTE functions as a context beat without inventing a dispute."""
    res = build_undisputed_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    context_scene = [s for s in script.scenes if s.beat == VideoBeat.CONTEXT_DISPUTE][0]

    assert context_scene.speaker == VideoSpeaker.SENIOR
    assert context_scene.beat == VideoBeat.CONTEXT_DISPUTE

    # The dialogue must NOT invent or allege a fake dispute/disagreement
    dialogue_lower = context_scene.dialogue.lower()
    assert "dispute" not in dialogue_lower
    assert "disagreement" not in dialogue_lower
    assert "conflicting" not in dialogue_lower

    # It provides factual context with clean provenance
    assert "120" in context_scene.dialogue or "power" in dialogue_lower or "context" in dialogue_lower
    assert "CLM-ISRO-002" in context_scene.claim_ids

    # Script passes strict provenance
    validation = validate_script_provenance(script, res.senior_report, strict=True)
    assert validation.is_valid is True
    assert len(validation.phantom_claims) == 0


# =========================================================================
# Test 5 — Existing Regressions & Invariants
# =========================================================================
def test_generator_consumes_newsroom_result_and_produces_valid_script():
    """Verify that generate_video_script consumes NewsroomResult and outputs JesterVideoScript."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res, target_duration=60.0)

    assert isinstance(script, JesterVideoScript)
    assert script.title == res.senior_report.headline
    assert script.hook == res.jester_report.humorous_headline
    assert script.target_duration == 60.0
    assert len(script.scenes) == 7


def test_generator_preserves_numbers_dates_and_names():
    """Verify numbers (₹1 trillion), dates (September 2026, 60-day), and names (RBI) are preserved."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    all_dialogue = " ".join(s.dialogue for s in script.scenes)

    # Numbers preserved
    assert "₹1 trillion" in all_dialogue or "1 trillion" in all_dialogue

    # Dates preserved
    assert "September 2026" in all_dialogue or "2026" in all_dialogue
    assert "60" in all_dialogue

    # Names preserved
    assert "RBI" in all_dialogue or "Reserve Bank of India" in all_dialogue


def test_generator_preserves_disputed_claims_and_does_not_state_them_as_established_facts():
    """Verify that DISPUTED claims are framed as disagreements/conflicts, NEVER as established fact."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    disputed_scenes = [s for s in script.scenes if "CLM-DISPUTE-002" in s.claim_ids]
    assert len(disputed_scenes) >= 1

    senior_scene = [s for s in disputed_scenes if s.speaker == VideoSpeaker.SENIOR][0]
    jester_scene = [s for s in disputed_scenes if s.speaker == VideoSpeaker.JESTER][0]

    # Senior must state the dispute / disagreement, NOT present it as fact
    senior_text_lower = senior_scene.dialogue.lower()
    assert "dispute" in senior_text_lower or "disagreement" in senior_text_lower or "conflicting" in senior_text_lower

    # Jester is allowed to joke around the confusion without modifying underlying dates/numbers
    assert "CLM-DISPUTE-002" in jester_scene.dialogue or "CLM-DISPUTE-002" in jester_scene.claim_ids


def test_generator_preserves_unresolved_questions():
    """Verify that unresolved questions from SeniorReport are incorporated into TAKEAWAY beat."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    takeaway_scene = [s for s in script.scenes if s.beat == VideoBeat.TAKEAWAY][0]
    assert takeaway_scene.speaker == VideoSpeaker.SENIOR
    assert "unresolved" in takeaway_scene.dialogue.lower() or "7.25%" in takeaway_scene.dialogue


def test_generated_script_passes_strict_provenance_validation():
    """Verify that the generated script produces zero phantom claims and passes strict provenance."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    validation = validate_script_provenance(script, res.senior_report, strict=True)
    assert validation.is_valid is True
    assert len(validation.phantom_claims) == 0


def test_apply_audio_durations_recalculates_timing_from_tts_measurements():
    """Verify that apply_audio_durations updates scene timings based on measured audio durations."""
    res = build_complex_newsroom_result()
    script = generate_video_script(newsroom_result=res)

    # Mock measured TTS audio durations
    mock_audio_durations = {
        "SCENE-001": 4.82,
        "SCENE-002": 11.25,
        "SCENE-003": 8.70,
        "SCENE-004": 10.40,
        "SCENE-005": 9.15,
        "SCENE-006": 12.00,
        "SCENE-007": 4.68,
    }

    updated_script = apply_audio_durations(script, mock_audio_durations)

    # Verify scene-by-scene durations updated
    for scene in updated_script.scenes:
        assert scene.target_duration == mock_audio_durations[scene.scene_id]

    # Verify beats and format are preserved
    assert updated_script.format == VideoFormat.STANDARD_7_BEAT
    for orig, updated in zip(script.scenes, updated_script.scenes):
        assert updated.beat == orig.beat
        assert updated.speaker == orig.speaker
        assert updated.claim_ids == orig.claim_ids

    # Verify total script target_duration is recalculated to match sum
    expected_total = sum(mock_audio_durations.values())
    assert abs(updated_script.target_duration - expected_total) < 1e-4

    # Verify original script was not mutated in place (immutability)
    assert script.target_duration == 60.0
    assert script.scenes[0].target_duration == 5.0


def test_generator_does_not_perform_web_search_or_network_calls():
    """Verify generator is a pure, local transformer that does not invoke search or network requests."""
    res = build_complex_newsroom_result()

    with patch("urllib.request.urlopen") as mock_url, \
         patch("requests.get") as mock_req_get, \
         patch("requests.post") as mock_req_post:

        generator = VideoScriptGenerator()
        script = generator.generate(newsroom_result=res)

        assert script is not None
        mock_url.assert_not_called()
        mock_req_get.assert_not_called()
        mock_req_post.assert_not_called()


# =========================================================================
# Provenance / Spoken Dialogue Separation Tests (Tests A - E)
# =========================================================================
def test_claim_id_in_dialogue_must_fail():
    """Test A: Scene containing a claim_id in dialogue must fail validate_dialogue_provenance."""
    from newsroom.tasks import validate_dialogue_provenance

    scene = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.LEAD_FACT,
        target_duration=10.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-CTX-005"],
        dialogue="The official records are in on CLM-CTX-005.",
        visual="Anchor at desk.",
    )
    script = JesterVideoScript(
        title="Test Script",
        hook="Test Hook",
        target_duration=10.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene],
    )

    with pytest.raises(ValueError, match="Claim ID 'CLM-CTX-005' leaked into spoken dialogue"):
        validate_dialogue_provenance(script)


def test_claim_id_remains_valid_metadata_without_contaminating_speech():
    """Test B: Natural speech with claim_id attached as metadata must pass validation cleanly."""
    from newsroom.tasks import validate_dialogue_provenance

    scene = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.LEAD_FACT,
        target_duration=10.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-CTX-005"],
        dialogue="The official records confirm that Parliament has not legalized recreational cannabis.",
        visual="Anchor at desk.",
    )
    script = JesterVideoScript(
        title="Test Script",
        hook="Test Hook",
        target_duration=10.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene],
    )

    # Must pass without raising
    validate_dialogue_provenance(script)


def test_multiple_claim_ids_detected_if_leaked_into_dialogue():
    """Test C: Validator catches any claim ID leaked into dialogue when multiple claim_ids are present."""
    from newsroom.tasks import validate_dialogue_provenance

    scene = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.CONTEXT_DISPUTE,
        target_duration=10.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-CTX-005", "CLM-NEWS-002"],
        dialogue="The dispute involves CLM-CTX-005 and CLM-NEWS-002.",
        visual="Split screen.",
    )
    script = JesterVideoScript(
        title="Test Script",
        hook="Test Hook",
        target_duration=10.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene],
    )

    with pytest.raises(ValueError, match="leaked into spoken dialogue"):
        validate_dialogue_provenance(script)


def test_normal_dialogue_containing_no_ids_passes():
    """Test D: Ordinary dialogue with empty or populated claim_ids passes normally."""
    from newsroom.tasks import validate_dialogue_provenance

    scene1 = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.HOOK,
        target_duration=5.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="Stop scrolling, here is the real story!",
        visual="Jester cold open.",
    )
    scene2 = VideoScene(
        scene_id="SCENE-002",
        beat=VideoBeat.LEAD_FACT,
        target_duration=10.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-001"],
        dialogue="Official gazettes show no bill was ever tabled or debated in Parliament.",
        visual="Anchor at desk.",
    )
    script = JesterVideoScript(
        title="Test Script",
        hook="Test Hook",
        target_duration=15.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene1, scene2],
    )

    validate_dialogue_provenance(script)


def test_generated_jester_script_regression_on_marijuana_story():
    """Test E: Generated script on sample_marijuana_result.json must have natural dialogue with zero claim ID leaks."""
    import json
    from pathlib import Path
    from newsroom.tasks import validate_dialogue_provenance

    sample_path = Path("sample_marijuana_result.json")
    if not sample_path.exists():
        pytest.skip("sample_marijuana_result.json not found")

    with open(sample_path) as f:
        newsroom_res = NewsroomResult.model_validate(json.load(f))

    script = generate_video_script(newsroom_res)

    # 1. Dialogue provenance validation must pass
    validate_dialogue_provenance(script)

    # 2. Strict provenance audit must pass
    validation = validate_script_provenance(script, newsroom_res.senior_report, strict=True)
    assert validation.is_valid is True

    # 3. Ensure no scene dialogue contains any claim ID from the entire report
    all_report_cids = {vc.claim_id for vc in newsroom_res.senior_report.verified_claims}
    for scene in script.scenes:
        for cid in all_report_cids:
            assert cid not in scene.dialogue, f"Claim ID {cid} found in scene {scene.scene_id} dialogue: {scene.dialogue}"

    # 4. Invariants intact: 7 beats, correct speakers, format, and claim_ids preserved
    assert script.format == VideoFormat.STANDARD_7_BEAT
    assert len(script.scenes) == 7
    assert script.scenes[1].speaker == VideoSpeaker.SENIOR
    assert len(script.scenes[1].claim_ids) > 0  # Metadata preserved!


# =========================================================================
# Dialogue Completeness & Exact Preservation Tests (Tests A - H)
# =========================================================================
def test_completeness_trailing_ascii_ellipsis_must_fail():
    """Test A: Scene dialogue ending with trailing ASCII '...' raises ValueError in validate_dialogue_completeness."""
    from newsroom.tasks import validate_dialogue_completeness

    scene = VideoScene(
        scene_id="SCENE-002",
        beat=VideoBeat.LEAD_FACT,
        target_duration=10.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-001"],
        dialogue="Official legislative records confirm the law has legalized recreat...",
        visual="Anchor at desk.",
    )
    script = JesterVideoScript(
        title="Test Title",
        hook="Test Hook",
        target_duration=10.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene],
    )

    with pytest.raises(ValueError, match="Dialogue appears truncated for scene SCENE-002"):
        validate_dialogue_completeness(script)


def test_completeness_trailing_unicode_ellipsis_must_fail():
    """Test B: Scene dialogue ending with trailing Unicode '…' raises ValueError in validate_dialogue_completeness."""
    from newsroom.tasks import validate_dialogue_completeness

    scene = VideoScene(
        scene_id="SCENE-004",
        beat=VideoBeat.CONTEXT_DISPUTE,
        target_duration=10.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-002"],
        dialogue="However, conflicting evidence indicates that the situation is unresolved…",
        visual="Anchor at desk.",
    )
    script = JesterVideoScript(
        title="Test Title",
        hook="Test Hook",
        target_duration=10.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene],
    )

    with pytest.raises(ValueError, match="Dialogue appears truncated for scene SCENE-004"):
        validate_dialogue_completeness(script)


def test_completeness_internal_pause_passes():
    """Test C: Dialogue containing internal pauses (e.g. 'Wait... what?' or 'Wait—did you hear that?') passes cleanly."""
    from newsroom.tasks import validate_dialogue_completeness

    scene1 = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.HOOK,
        target_duration=5.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="Wait... did you hear that? The facts are officially on the table!",
        visual="Jester cold open.",
    )
    scene2 = VideoScene(
        scene_id="SCENE-002",
        beat=VideoBeat.REACTION,
        target_duration=5.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="Wait—what? You mean they didn't actually pass the bill?",
        visual="Jester reacting.",
    )
    script = JesterVideoScript(
        title="Test Title",
        hook="Test Hook",
        target_duration=10.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene1, scene2],
    )

    # Must pass without raising
    validate_dialogue_completeness(script)


def test_completeness_intentional_spoken_content_passes():
    """Test D: Natural dialogue expressions, including short interjections, pass completeness validation."""
    from newsroom.tasks import validate_dialogue_completeness

    scene1 = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.REACTION,
        target_duration=2.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="Absolutely.",
        visual="Jester nodding.",
    )
    scene2 = VideoScene(
        scene_id="SCENE-002",
        beat=VideoBeat.REACTION,
        target_duration=2.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="Why?",
        visual="Jester questioning.",
    )
    script = JesterVideoScript(
        title="Test Title",
        hook="Test Hook",
        target_duration=4.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene1, scene2],
    )

    validate_dialogue_completeness(script)


def test_generated_script_dialogue_completeness_regression_on_marijuana_story():
    """Test E: Generated script on sample_marijuana_result.json must have complete untruncated dialogue across all 7 scenes."""
    import json
    from pathlib import Path
    from newsroom.tasks import validate_dialogue_completeness, validate_dialogue_provenance, validate_script_provenance

    sample_path = Path("sample_marijuana_result.json")
    if not sample_path.exists():
        pytest.skip("sample_marijuana_result.json not found")

    with open(sample_path) as f:
        newsroom_res = NewsroomResult.model_validate(json.load(f))

    script = generate_video_script(newsroom_res)

    # 1. Dialogue completeness validation must pass
    validate_dialogue_completeness(script)

    # 2. Strict provenance validation (which checks both provenance and completeness) must pass
    validation = validate_script_provenance(script, newsroom_res.senior_report, strict=True)
    assert validation.is_valid is True

    # 3. Explicit check: no scene dialogue ends with '...' or '…'
    for scene in script.scenes:
        assert not scene.dialogue.rstrip().endswith(("...", "…")), (
            f"Scene {scene.scene_id} dialogue ends with ellipsis: {scene.dialogue!r}"
        )
        assert "recreat..." not in scene.dialogue


def test_audio_pipeline_pre_synthesis_guardrail_aborts_before_tts():
    """Test F: Malformed script with trailing '...' fails before calling TTS provider (synthesize called 0 times)."""
    from unittest.mock import MagicMock
    from video.audio.pipeline import prepare_audio_assets
    from video.audio.provider import TTSProvider

    malformed_scene = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.HOOK,
        target_duration=5.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="Stop scrolling, here is what happened...",
        visual="Jester cold open.",
    )
    script = JesterVideoScript(
        title="Test Title",
        hook="Test Hook",
        target_duration=5.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[malformed_scene],
    )

    mock_provider = MagicMock(spec=TTSProvider)
    mock_provider.provider_name = "mock"

    with pytest.raises(ValueError, match="Dialogue appears truncated for scene SCENE-001"):
        prepare_audio_assets(script=script, provider=mock_provider)

    # Strictly assert that synthesize was called ZERO times (no synthesis work performed)
    assert mock_provider.synthesize.call_count == 0


def test_exact_dialogue_preservation_on_long_deterministic_content():
    """Test G: Deterministic generator preserves complete long dialogue (>300 chars) exactly without slicing."""
    long_explanation = (
        "Official legislative records and statutory gazettes confirm that the NDPS Act of 1985 "
        "remains the sole governing law across the territory of India, and no subsequent parliamentary "
        "act or legislative amendment has legalized the recreational use, commercial distribution, "
        "or retail taxation of cannabis products in any state or union territory."
    )
    assert len(long_explanation) > 260, "Must exceed the legacy 260-character truncation threshold"

    headline = "Correction: No Parliamentary Action Taken on Cannabis Legalization in India"

    claim = VerifiedClaim(
        claim_id="CLM-LONG-001",
        original_claim=NewsClaim(
            claim_id="CLM-LONG-001",
            claim="Parliament legalized marijuana in India.",
            evidence=[],
            researcher_confidence=1.0,
        ),
        status=ClaimVerificationStatus.VERIFIED,
        explanation=long_explanation,
    )

    senior = SeniorReport(
        headline=headline,
        summary="Summary of findings regarding cannabis regulation under the NDPS Act.",
        verified_claims=[claim],
        final_article="Comprehensive news report detailing statutory compliance.",
        unresolved_questions=[],
    )

    jester = JesterReport(
        humorous_headline="Parliament Passes Nothing, But Investors Are Already Spending Their Imaginary Billions",
        humorous_article="Satirical take on imaginary billions.",
    )

    newsroom_res = NewsroomResult(
        human_input=HumanEditorialInput(
            topic="Cannabis Policy",
            editorial_direction="Verify claims regarding legislation.",
        ),
        junior_reports=[],
        senior_report=senior,
        jester_report=jester,
    )

    generator = VideoScriptGenerator()
    script = generator._generate_deterministic(senior_report=senior, jester_report=jester)

    # Scene 2 (LEAD_FACT) expected dialogue:
    expected_lead_dialogue = f"In our lead investigation: {headline}. Verification confirms: {long_explanation}"
    lead_scene = script.scenes[1]

    # Must preserve the exact full text without slicing or ellipses
    assert lead_scene.dialogue == expected_lead_dialogue
    assert not lead_scene.dialogue.endswith("...")
    assert len(lead_scene.dialogue) == len(expected_lead_dialogue)


def test_verbatim_dialogue_passed_to_tts_provider_synthesize(tmp_path):
    """Test H: Verify that prepare_audio_assets passes the exact validated scene.dialogue to TTSProvider.synthesize()."""
    from unittest.mock import MagicMock
    from video.audio.models import TTSAudioBytes
    from video.audio.pipeline import prepare_audio_assets
    from video.audio.provider import TTSProvider
    import io
    import wave

    # Create a small valid WAV byte payload
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)  # 1 second of silence
    valid_wav_bytes = buf.getvalue()

    exact_dialogue = "The reserve bank has held interest rates steady at 6.5 percent today."
    scene = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.LEAD_FACT,
        target_duration=5.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-001"],
        dialogue=exact_dialogue,
        visual="Anchor at desk.",
    )
    script = JesterVideoScript(
        title="Test Script",
        hook="Test Hook",
        target_duration=5.0,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene],
    )

    mock_provider = MagicMock(spec=TTSProvider)
    mock_provider.provider_name = "mock"
    mock_provider.synthesize.return_value = TTSAudioBytes(
        audio_bytes=valid_wav_bytes,
        provider="mock",
        voice="en-US-AndrewMultilingualNeural",
    )

    prepare_audio_assets(script=script, provider=mock_provider, output_dir=tmp_path)

    # Verify synthesize was called with the exact dialogue string and Senior's voice
    mock_provider.synthesize.assert_called_once_with(
        text=exact_dialogue,
        voice="en-US-AndrewMultilingualNeural",
    )

