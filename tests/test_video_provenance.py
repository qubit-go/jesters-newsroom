"""Tests for Phase 2: Video Script Generation & Provenance Preservation.

Guarantees the architectural principle:
- Newsroom decides WHAT is true.
- Jester decides HOW to present it.
- FFmpeg decides HOW to render it.

Never allow FFmpeg, TTS, or the visual layer to modify factual claims.
"""
from datetime import date
import pytest
from newsroom.flows import NewsroomFlow
from newsroom.models import (
    ClaimVerificationStatus,
    Evidence,
    EvidenceRelationship,
    HumanEditorialInput,
    JesterReport,
    JesterVideoScript,
    NewsClaim,
    NewsroomResult,
    ProvenanceIssueType,
    ScriptValidationResult,
    SeniorReport,
    Source,
    VerifiedClaim,
    VideoScene,
    VideoSpeaker,
)
from newsroom.tasks import (
    generate_script_from_newsroom,
    validate_script_provenance,
)


def build_sample_senior_and_jester_reports() -> tuple[SeniorReport, JesterReport]:
    """Helper creating a grounded SeniorReport with all 4 verification statuses."""
    source = Source(
        title="Municipal Transportation Authority Docket",
        url="https://transport.gov/docket/50",
        publisher="City Department of Transportation",
        publication_date=date(2025, 2, 1),
        source_type="official_gazette",
    )
    evidence_permit = Evidence(
        source=source,
        excerpt="Only 50 evaluation vehicles authorized under 60-day trial permit.",
        relationship=EvidenceRelationship.CONTRADICTS,
    )
    evidence_battery = Evidence(
        source=source,
        excerpt="Technical safety annex notes vehicle operates using solid-state lithium ceramic cells.",
        relationship=EvidenceRelationship.SUPPORTS,
    )

    # 1. VERIFIED claim
    c_verified = NewsClaim(
        claim_id="CLAIM-VERIFIED-001",
        claim="City DOT approved only 50 test vehicles for 60 days.",
        researcher_confidence=1.0,
        evidence=[evidence_permit],
    )
    vc_verified = VerifiedClaim(
        claim_id="CLAIM-VERIFIED-001",
        original_claim=c_verified,
        status=ClaimVerificationStatus.VERIFIED,
        explanation="Department of Transportation docket confirms permit is restricted to 50 test vehicles.",
        relevant_evidence=[evidence_permit],
    )

    # 2. PROBABLE claim
    c_probable = NewsClaim(
        claim_id="CLAIM-PROBABLE-002",
        claim="Delivery rover fleet uses solid-state lithium ceramic batteries.",
        researcher_confidence=0.85,
        evidence=[evidence_battery],
    )
    vc_probable = VerifiedClaim(
        claim_id="CLAIM-PROBABLE-002",
        original_claim=c_probable,
        status=ClaimVerificationStatus.PROBABLE,
        explanation="Technical submission indicates solid-state chemistry, pending third-party battery teardown.",
        relevant_evidence=[evidence_battery],
    )

    # 3. DISPUTED claim
    c_disputed = NewsClaim(
        claim_id="CLAIM-DISPUTED-003",
        claim="NextGen Robotics claims commercial launch of 500 autonomous rovers.",
        researcher_confidence=0.9,
        evidence=[evidence_permit],
    )
    vc_disputed = VerifiedClaim(
        claim_id="CLAIM-DISPUTED-003",
        original_claim=c_disputed,
        status=ClaimVerificationStatus.DISPUTED,
        explanation="NextGen claimed 500 units deployed, but official city records cap test authorization at 50.",
        relevant_evidence=[evidence_permit],
    )

    # 4. UNSUPPORTED claim
    c_unsupported = NewsClaim(
        claim_id="CLAIM-UNSUPPORTED-004",
        claim="Viral claim states robot fleet operates with zero insurance liability.",
        researcher_confidence=0.3,
        evidence=[],
    )
    vc_unsupported = VerifiedClaim(
        claim_id="CLAIM-UNSUPPORTED-004",
        original_claim=c_unsupported,
        status=ClaimVerificationStatus.UNSUPPORTED,
        explanation="No municipal or statutory provision waives commercial vehicle liability.",
        relevant_evidence=[],
    )

    senior_report = SeniorReport(
        headline="NextGen Delivery Fleet Launch Disputed by City Transportation Authority",
        summary="City records show only 50 delivery rovers were permitted, contradicting company claims of 500 units.",
        verified_claims=[vc_verified, vc_probable, vc_disputed, vc_unsupported],
        final_article="NextGen launched its delivery rovers this week, but municipal records dispute the 500 unit total.",
        unresolved_questions=["What is the legal status of the unauthorized 450 rovers?"],
    )

    jester_report = JesterReport(
        humorous_headline="NextGen Unveils 500 Robots, 450 of Which Officially Do Not Exist",
        humorous_article="NextGen added a zero to their permit and sent 500 rovers into the wild!",
    )

    return senior_report, jester_report


# ==============================================================================
# PROVENANCE VALIDATION TESTS
# ==============================================================================

def test_provenance_valid_senior_scene_referencing_verified_claim():
    """Valid Senior scene referencing an existing VERIFIED claim."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-001",
        target_duration=5.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-VERIFIED-001"],
        dialogue="City records officially confirm that only 50 test vehicles were permitted.",
        visual="Official DOT docket display with permit stamp.",
    )
    script = JesterVideoScript(
        title="Delivery Fleet Audit",
        hook="Breaking rover permit check",
        target_duration=5.0,
        scenes=[scene],
    )

    validation = validate_script_provenance(script, senior_report, strict=True)
    assert isinstance(validation, ScriptValidationResult)
    assert validation.is_valid is True
    assert len(validation.phantom_claims) == 0
    assert len(validation.issues) == 0
    assert validation.referenced_claims["CLAIM-VERIFIED-001"] == ClaimVerificationStatus.VERIFIED


def test_provenance_scene_referencing_multiple_valid_claims():
    """Scene referencing multiple valid claims."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-002",
        target_duration=7.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-VERIFIED-001", "CLAIM-PROBABLE-002"],
        dialogue="The 50 permitted vehicles are reportedly testing solid-state battery technology.",
        visual="Rover chassis graphic showing battery module and 50-unit permit counter.",
    )
    script = JesterVideoScript(
        title="Battery & Permits",
        hook="Tech inspection",
        target_duration=7.0,
        scenes=[scene],
    )

    validation = validate_script_provenance(script, senior_report, strict=True)
    assert validation.is_valid is True
    assert len(validation.phantom_claims) == 0
    assert "CLAIM-VERIFIED-001" in validation.referenced_claims
    assert "CLAIM-PROBABLE-002" in validation.referenced_claims


def test_provenance_scene_with_no_claims():
    """Scene with no claims (e.g. comedic reaction, intro, outro)."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-JESTER-001",
        target_duration=4.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="And that is why you should always read the terms and conditions before buying 500 rovers!",
        visual="Jester throwing confetti at a confused delivery robot.",
    )
    script = JesterVideoScript(
        title="Jester Punchline",
        hook="Comedic outro",
        target_duration=4.0,
        scenes=[scene],
    )

    validation = validate_script_provenance(script, senior_report, strict=True)
    assert validation.is_valid is True
    assert len(validation.issues) == 0
    assert len(validation.phantom_claims) == 0


def test_provenance_scene_referencing_phantom_claim():
    """Scene referencing a phantom claim not established in the newsroom report."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-ROGUE",
        target_duration=5.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-PHANTOM-999"],
        dialogue="Unverified rumor that robots fly at midnight.",
        visual="Unidentified flying robot.",
    )
    script = JesterVideoScript(
        title="Rogue Claim Test",
        hook="Unverified claim",
        target_duration=5.0,
        scenes=[scene],
    )

    validation = validate_script_provenance(script, senior_report, strict=False)
    assert validation.is_valid is False
    assert "CLAIM-PHANTOM-999" in validation.phantom_claims
    assert len(validation.phantom_issues) == 1
    assert validation.phantom_issues[0].issue_type == ProvenanceIssueType.PHANTOM_CLAIM


def test_provenance_phantom_claim_causes_failure_in_strict_mode():
    """Phantom claim causes hard failure in strict=True."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-ROGUE",
        target_duration=5.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-PHANTOM-999"],
        dialogue="Invented claim.",
        visual="Fabricated graphic.",
    )
    script = JesterVideoScript(
        title="Strict Mode Test",
        hook="Strict mode verification",
        target_duration=5.0,
        scenes=[scene],
    )

    with pytest.raises(ValueError, match="PHANTOM_CLAIM"):
        validate_script_provenance(script, senior_report, strict=True)


def test_provenance_phantom_claim_reported_without_raising_in_non_strict_mode():
    """Phantom claim is reported but does not raise in strict=False."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-ROGUE",
        target_duration=5.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-PHANTOM-999"],
        dialogue="Invented claim.",
        visual="Fabricated graphic.",
    )
    script = JesterVideoScript(
        title="Non-Strict Test",
        hook="Non-strict verification",
        target_duration=5.0,
        scenes=[scene],
    )

    # Does not raise
    validation = validate_script_provenance(script, senior_report, strict=False)
    assert validation.is_valid is False
    assert len(validation.phantom_claims) == 1
    assert "CLAIM-PHANTOM-999" in validation.phantom_claims


def test_provenance_existing_disputed_claim_can_be_referenced():
    """Existing DISPUTED claim can be referenced; strict mode does not fail on epistemic status."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-DISPUTED",
        target_duration=6.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-DISPUTED-003"],
        dialogue="NextGen's claim of 500 rovers is actively disputed by municipal regulators who permitted only 50.",
        visual="Dispute comparison graphic showing 50 vs 500.",
    )
    script = JesterVideoScript(
        title="Disputed Claim Script",
        hook="Debunking the 500 number",
        target_duration=6.0,
        scenes=[scene],
    )

    # In strict=True, must NOT raise because the claim exists in the SeniorReport!
    validation = validate_script_provenance(script, senior_report, strict=True)
    assert validation.is_valid is True
    assert len(validation.phantom_claims) == 0
    assert validation.referenced_claims["CLAIM-DISPUTED-003"] == ClaimVerificationStatus.DISPUTED

    # The validator exposes the DISPUTED status clearly
    disputed_issues = [i for i in validation.issues if i.issue_type == ProvenanceIssueType.DISPUTED_CLAIM]
    assert len(disputed_issues) == 1
    assert disputed_issues[0].claim_id == "CLAIM-DISPUTED-003"
    assert disputed_issues[0].status == ClaimVerificationStatus.DISPUTED


def test_provenance_existing_unsupported_claim_can_be_referenced():
    """Existing UNSUPPORTED claim can be referenced for debunking without failing validation."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-UNSUPPORTED",
        target_duration=5.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-UNSUPPORTED-004"],
        dialogue="Viral claims that the fleet carries zero insurance liability are completely unsupported by law.",
        visual="Fact check warning graphic over viral social media screenshot.",
    )
    script = JesterVideoScript(
        title="Debunking Liability Rumor",
        hook="Liability check",
        target_duration=5.0,
        scenes=[scene],
    )

    # Must NOT fail in strict=True
    validation = validate_script_provenance(script, senior_report, strict=True)
    assert validation.is_valid is True
    assert len(validation.phantom_claims) == 0
    assert validation.referenced_claims["CLAIM-UNSUPPORTED-004"] == ClaimVerificationStatus.UNSUPPORTED

    unsupported_issues = [i for i in validation.issues if i.issue_type == ProvenanceIssueType.UNSUPPORTED_CLAIM]
    assert len(unsupported_issues) == 1
    assert unsupported_issues[0].claim_id == "CLAIM-UNSUPPORTED-004"


def test_provenance_existing_probable_claim_can_be_referenced():
    """Existing PROBABLE claim can be referenced and exposes PROBABLE_CLAIM status."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    scene = VideoScene(
        scene_id="SCENE-PROBABLE",
        target_duration=5.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLAIM-PROBABLE-002"],
        dialogue="Preliminary disclosures indicate the rovers are likely powered by solid-state battery cells.",
        visual="Battery cell blueprint illustration.",
    )
    script = JesterVideoScript(
        title="Battery Tech Report",
        hook="Battery analysis",
        target_duration=5.0,
        scenes=[scene],
    )

    validation = validate_script_provenance(script, senior_report, strict=True)
    assert validation.is_valid is True
    assert validation.referenced_claims["CLAIM-PROBABLE-002"] == ClaimVerificationStatus.PROBABLE

    probable_issues = [i for i in validation.issues if i.issue_type == ProvenanceIssueType.PROBABLE_CLAIM]
    assert len(probable_issues) == 1
    assert probable_issues[0].claim_id == "CLAIM-PROBABLE-002"


# ==============================================================================
# GENERATION TESTS
# ==============================================================================

def test_generation_produces_valid_jester_video_script():
    """generate_script_from_newsroom() produces a valid JesterVideoScript with target duration."""
    senior_report, jester_report = build_sample_senior_and_jester_reports()

    script = generate_script_from_newsroom(
        senior_report=senior_report,
        jester_report=jester_report,
        target_duration=60.0,
    )

    assert isinstance(script, JesterVideoScript)
    assert len(script.scenes) >= 4
    assert script.title == senior_report.headline
    assert script.hook == jester_report.humorous_headline
    assert script.target_duration > 0


def test_generation_scene_durations_use_target_duration():
    """Generated scene durations use target_duration without assuming final audio timing."""
    senior_report, jester_report = build_sample_senior_and_jester_reports()

    script = generate_script_from_newsroom(senior_report, jester_report)

    for scene in script.scenes:
        assert hasattr(scene, "target_duration")
        assert scene.target_duration > 0.0
        assert isinstance(scene.target_duration, float)


def test_generation_does_not_require_exact_final_audio_timing():
    """The generator treats durations as approximate allocations and does not compress/force timing."""
    senior_report, jester_report = build_sample_senior_and_jester_reports()

    script = generate_script_from_newsroom(senior_report, jester_report, target_duration=60.0)

    # Sum of target durations gives the candidate script target duration
    total_scene_time = sum(s.target_duration for s in script.scenes)
    assert script.target_duration == pytest.approx(total_scene_time, 0.01)
    # The generator leaves final timing resolution to downstream TTS
    assert len(script.scenes[0].dialogue) > 0


def test_generator_does_not_automatically_attach_video_script_to_newsroom_result():
    """The core NewsroomFlow produces NewsroomResult without automatically generating a video script."""
    human_in = HumanEditorialInput(
        topic="NextGen Robotics announces autonomous delivery robot fleet",
        editorial_direction="Scrutinize safety records and municipal permits.",
    )

    flow = NewsroomFlow(human_input=human_in, use_mock_data=True)
    result = flow.kickoff()

    assert isinstance(result, NewsroomResult)
    # Canonical NewsroomFlow must NOT automatically attach a video script
    assert result.video_script is None

    # Downstream generation occurs separately:
    downstream_script = generate_script_from_newsroom(result.senior_report, result.jester_report)
    assert isinstance(downstream_script, JesterVideoScript)
    validation = validate_script_provenance(downstream_script, result.senior_report, strict=True)
    assert validation.is_valid is True


# ==============================================================================
# RENDERER DECOUPLING TEST
# ==============================================================================

def test_renderer_consumes_approved_dialogue_without_newsroom_logic():
    """Verify that the renderer contract is self-contained: claim -> approved dialogue -> render."""
    senior_report, jester_report = build_sample_senior_and_jester_reports()
    script = generate_script_from_newsroom(senior_report, jester_report)

    renderer_payload = script.model_dump()

    for scene_data in renderer_payload["scenes"]:
        assert "target_duration" in scene_data
        assert scene_data["target_duration"] > 0
        assert scene_data["speaker"] in ["SENIOR", "JESTER"]
        assert len(scene_data["dialogue"]) > 0
        assert len(scene_data["visual"]) > 0
        assert isinstance(scene_data["claim_ids"], list)


# ==============================================================================
# PERFORMANCE & WARNING SEMANTICS HARDENING TESTS
# ==============================================================================

def test_provenance_multiple_scenes_referencing_same_claim_and_deduplication():
    """Verify that multiple scenes referencing the same claim evaluate claim status once while retaining scene mapping."""
    senior_report, _ = build_sample_senior_and_jester_reports()

    # Three scenes referencing the same disputed claim, plus intra-scene duplicate
    scenes = [
        VideoScene(
            scene_id="SCENE-001",
            target_duration=5.0,
            speaker=VideoSpeaker.SENIOR,
            claim_ids=["CLAIM-DISPUTED-003", "CLAIM-DISPUTED-003"],  # Duplicate inside scene
            dialogue="Disputed claim statement 1.",
            visual="Visual 1.",
        ),
        VideoScene(
            scene_id="SCENE-002",
            target_duration=4.0,
            speaker=VideoSpeaker.JESTER,
            claim_ids=["CLAIM-DISPUTED-003"],  # Same claim across scene
            dialogue="Comedic comment on disputed claim.",
            visual="Visual 2.",
        ),
        VideoScene(
            scene_id="SCENE-003",
            target_duration=5.0,
            speaker=VideoSpeaker.SENIOR,
            claim_ids=["CLAIM-DISPUTED-003", "CLAIM-VERIFIED-001"],  # Disputed + Verified
            dialogue="Summarizing dispute and verified permit.",
            visual="Visual 3.",
        ),
    ]
    script = JesterVideoScript(
        title="Multi-scene Claim Reuse",
        hook="Testing deduplicated evaluation",
        target_duration=14.0,
        scenes=scenes,
    )

    validation = validate_script_provenance(script, senior_report, strict=False)

    assert validation.is_valid is True
    assert validation.has_warnings is True

    # The disputed claim should be evaluated and classified once in issues (no duplicate warnings)
    disputed_issues = [i for i in validation.issues if i.claim_id == "CLAIM-DISPUTED-003"]
    assert len(disputed_issues) == 1
    assert disputed_issues[0].issue_type == ProvenanceIssueType.DISPUTED_CLAIM

    # Traceability preserves all referencing scenes
    assert "SCENE-001" in validation.claim_to_scenes["CLAIM-DISPUTED-003"]
    assert "SCENE-002" in validation.claim_to_scenes["CLAIM-DISPUTED-003"]
    assert "SCENE-003" in validation.claim_to_scenes["CLAIM-DISPUTED-003"]
    assert "SCENE-003" in validation.claim_to_scenes["CLAIM-VERIFIED-001"]


def test_validation_semantics_matrix():
    """Verify semantic model:
    - VERIFIED    -> is_valid=True, has_warnings=False
    - PROBABLE    -> is_valid=True, has_warnings=True
    - DISPUTED    -> is_valid=True, has_warnings=True
    - UNSUPPORTED -> is_valid=True, has_warnings=True
    - PHANTOM     -> is_valid=False
    """
    senior_report, _ = build_sample_senior_and_jester_reports()

    # 1. VERIFIED only
    s_verified = JesterVideoScript(
        title="T", hook="H", target_duration=5.0,
        scenes=[VideoScene(scene_id="S1", target_duration=5.0, speaker=VideoSpeaker.SENIOR, claim_ids=["CLAIM-VERIFIED-001"], dialogue="D", visual="V")]
    )
    v_ver = validate_script_provenance(s_verified, senior_report, strict=True)
    assert v_ver.is_valid is True
    assert v_ver.has_warnings is False
    assert len(v_ver.issues) == 0
    assert len(v_ver.warnings) == 0

    # 2. PROBABLE only
    s_probable = JesterVideoScript(
        title="T", hook="H", target_duration=5.0,
        scenes=[VideoScene(scene_id="S2", target_duration=5.0, speaker=VideoSpeaker.SENIOR, claim_ids=["CLAIM-PROBABLE-002"], dialogue="D", visual="V")]
    )
    v_prob = validate_script_provenance(s_probable, senior_report, strict=True)
    assert v_prob.is_valid is True
    assert v_prob.has_warnings is True
    assert len(v_prob.warnings) == 1
    assert v_prob.warnings[0].issue_type == ProvenanceIssueType.PROBABLE_CLAIM

    # 3. DISPUTED only
    s_disputed = JesterVideoScript(
        title="T", hook="H", target_duration=5.0,
        scenes=[VideoScene(scene_id="S3", target_duration=5.0, speaker=VideoSpeaker.SENIOR, claim_ids=["CLAIM-DISPUTED-003"], dialogue="D", visual="V")]
    )
    v_disp = validate_script_provenance(s_disputed, senior_report, strict=True)
    assert v_disp.is_valid is True
    assert v_disp.has_warnings is True
    assert len(v_disp.warnings) == 1
    assert v_disp.warnings[0].issue_type == ProvenanceIssueType.DISPUTED_CLAIM

    # 4. UNSUPPORTED only
    s_unsupported = JesterVideoScript(
        title="T", hook="H", target_duration=5.0,
        scenes=[VideoScene(scene_id="S4", target_duration=5.0, speaker=VideoSpeaker.SENIOR, claim_ids=["CLAIM-UNSUPPORTED-004"], dialogue="D", visual="V")]
    )
    v_unsup = validate_script_provenance(s_unsupported, senior_report, strict=True)
    assert v_unsup.is_valid is True
    assert v_unsup.has_warnings is True
    assert len(v_unsup.warnings) == 1
    assert v_unsup.warnings[0].issue_type == ProvenanceIssueType.UNSUPPORTED_CLAIM

    # 5. PHANTOM only
    s_phantom = JesterVideoScript(
        title="T", hook="H", target_duration=5.0,
        scenes=[VideoScene(scene_id="S5", target_duration=5.0, speaker=VideoSpeaker.SENIOR, claim_ids=["CLAIM-PHANTOM-404"], dialogue="D", visual="V")]
    )
    v_phan = validate_script_provenance(s_phantom, senior_report, strict=False)
    assert v_phan.is_valid is False
    assert len(v_phan.phantom_claims) == 1

    # In strict=True, phantom raises but warnings do not
    with pytest.raises(ValueError, match="PHANTOM_CLAIM"):
        validate_script_provenance(s_phantom, senior_report, strict=True)


def test_streamlit_workflow_lifecycle_no_accidental_regeneration():
    """Verify that viewing NewsroomResult does not trigger video script generation,
    and once generated explicitly, it is safely retained and reused without regeneration."""
    human_in = HumanEditorialInput(
        topic="NextGen Autonomous Delivery",
        editorial_direction="Verify permit authorization.",
    )

    # 1. Pipeline executes and produces canonical NewsroomResult
    flow = NewsroomFlow(human_input=human_in, use_mock_data=True)
    result = flow.kickoff()

    assert isinstance(result, NewsroomResult)
    # Viewing result: No automatic video script generation
    assert result.video_script is None

    # Simulate Streamlit session state
    session_state = {"newsroom_result": result}

    # Streamlit initial rerun before user action: script remains None
    assert session_state["newsroom_result"].video_script is None

    # 2. User explicitly clicks "Generate Jester Video Script"
    generated_script = generate_script_from_newsroom(result.senior_report, result.jester_report)
    val = validate_script_provenance(generated_script, result.senior_report, strict=False)
    assert val.is_valid is True

    session_state["newsroom_result"].video_script = generated_script

    # 3. Subsequent Streamlit UI reruns (e.g. user toggles a tab, downloads markdown)
    # Script is present and reused; no new generation call occurs
    reused_script = session_state["newsroom_result"].video_script
    assert reused_script is not None
    assert reused_script is generated_script
