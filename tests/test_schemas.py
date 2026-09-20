"""Tests for Pydantic data schemas and constraints.

Validates that all models in src/newsroom/models/schemas.py enforce
their type, value, and nested relationship rules.
"""
from datetime import date
import pytest
from pydantic import ValidationError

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


def make_valid_source() -> Source:
    return Source(
        title="Reuters: Central Bank Announcement",
        url="https://www.reuters.com/markets/rates",
        publisher="Reuters",
        publication_date=date(2026, 3, 1),
        source_type="news_article",
    )


def make_valid_evidence(rel: EvidenceRelationship = EvidenceRelationship.SUPPORTS) -> Evidence:
    return Evidence(
        source=make_valid_source(),
        excerpt="The central bank raised the benchmark interest rate by 25 basis points.",
        relationship=rel,
    )


def make_valid_claim(claim_id: str = "CLM-NEWS-001") -> NewsClaim:
    return NewsClaim(
        claim_id=claim_id,
        claim="Central bank raised interest rates by 25 bps.",
        researcher_confidence=0.95,
        evidence=[make_valid_evidence()],
    )


def test_valid_objects_creation():
    """Verify standard instantiation with valid data for all schema models."""
    inp = HumanEditorialInput(
        topic="Central Bank Rate Hike",
        editorial_direction="Focus on inflation impact and market reaction.",
    )
    assert inp.topic == "Central Bank Rate Hike"

    source = make_valid_source()
    assert source.publisher == "Reuters"

    evidence = make_valid_evidence()
    assert evidence.relationship == EvidenceRelationship.SUPPORTS

    claim = make_valid_claim()
    assert claim.researcher_confidence == 0.95
    assert len(claim.evidence) == 1

    junior_report = ResearchReport(
        researcher_role=ResearcherRole.NEWS_RESEARCHER,
        topic="Central Bank Rate Hike",
        claims=[claim],
        unresolved_questions=["Will mortgage rates follow immediately?"],
    )
    assert junior_report.researcher_role == ResearcherRole.NEWS_RESEARCHER
    assert len(junior_report.claims) == 1

    verified_claim = VerifiedClaim(
        claim_id=claim.claim_id,
        original_claim=claim,
        status=ClaimVerificationStatus.VERIFIED,
        explanation="Confirmed via official press release and multiple news sources.",
        relevant_evidence=[evidence],
    )
    assert verified_claim.status == ClaimVerificationStatus.VERIFIED

    senior_report = SeniorReport(
        headline="Central Bank Hikes Rates by 25 Bps",
        summary="A unanimous decision by policymakers to curb persistent inflation.",
        verified_claims=[verified_claim],
        final_article="Full article copy goes here detailing rate hikes...",
        unresolved_questions=[],
    )
    assert senior_report.headline == "Central Bank Hikes Rates by 25 Bps"

    jester_report = JesterReport(
        humorous_headline="Central Bank Decides Money Was Feeling Too Cheap Anyway",
        humorous_article="Satirical article detailing the misery of borrowing money...",
    )
    assert "Money Was Feeling Too Cheap" in jester_report.humorous_headline


def test_invalid_values_rejection():
    """Verify that validation errors are raised for invalid boundaries or missing fields."""
    # Empty topic
    with pytest.raises(ValidationError):
        HumanEditorialInput(topic="", editorial_direction="Valid direction")

    # Empty editorial direction
    with pytest.raises(ValidationError):
        HumanEditorialInput(topic="Valid topic", editorial_direction="")

    # Invalid confidence (> 1.0)
    with pytest.raises(ValidationError):
        NewsClaim(
            claim_id="CLM-001",
            claim="Some claim",
            researcher_confidence=1.5,
            evidence=[],
        )

    # Invalid confidence (< 0.0)
    with pytest.raises(ValidationError):
        NewsClaim(
            claim_id="CLM-001",
            claim="Some claim",
            researcher_confidence=-0.1,
            evidence=[],
        )

    # Empty claim_id
    with pytest.raises(ValidationError):
        NewsClaim(
            claim_id="",
            claim="Some claim",
            researcher_confidence=0.5,
            evidence=[],
        )

    # Empty excerpt
    with pytest.raises(ValidationError):
        Evidence(
            source=make_valid_source(),
            excerpt="",
            relationship=EvidenceRelationship.SUPPORTS,
        )


def test_claim_status_and_evidence_relationship_constrained_to_enum():
    """Verify that arbitrary strings for statuses are rejected."""
    claim = make_valid_claim()
    evidence = make_valid_evidence()

    # Invalid status string
    with pytest.raises(ValidationError):
        VerifiedClaim(
            claim_id=claim.claim_id,
            original_claim=claim,
            status="TOTALLY_TRUE",  # type: ignore[arg-type]
            explanation="Explanation",
            relevant_evidence=[evidence],
        )

    # Invalid relationship string
    with pytest.raises(ValidationError):
        Evidence(
            source=make_valid_source(),
            excerpt="Excerpt",
            relationship="DISPROVES",  # type: ignore[arg-type]
        )


def test_nested_models_work_correctly():
    """Verify serializing and deserializing deeply nested structures."""
    source = make_valid_source()
    ev1 = Evidence(
        source=source,
        excerpt="First evidence piece.",
        relationship=EvidenceRelationship.SUPPORTS,
    )
    ev2 = Evidence(
        source=source,
        excerpt="Second contradictory piece.",
        relationship=EvidenceRelationship.CONTRADICTS,
    )
    claim = NewsClaim(
        claim_id="CLM-SKEP-001",
        claim="There are conflicting reports on the vote tally.",
        researcher_confidence=0.6,
        evidence=[ev1, ev2],
    )
    vc = VerifiedClaim(
        claim_id=claim.claim_id,
        original_claim=claim,
        status=ClaimVerificationStatus.DISPUTED,
        explanation="Official transcripts disagree with initial leaked memos.",
        relevant_evidence=[ev1, ev2],
    )
    senior = SeniorReport(
        headline="Disputed Tally in Rate Decision",
        summary="Internal dissent revealed in rate decision minutes.",
        verified_claims=[vc],
        final_article="Article body...",
        unresolved_questions=["Was there a formal objection filed?"],
    )

    # Check JSON roundtrip
    json_str = senior.model_dump_json()
    reloaded = SeniorReport.model_validate_json(json_str)

    assert reloaded.headline == senior.headline
    assert len(reloaded.verified_claims) == 1
    assert reloaded.verified_claims[0].status == ClaimVerificationStatus.DISPUTED
    assert len(reloaded.verified_claims[0].relevant_evidence) == 2
    assert (
        reloaded.verified_claims[0].relevant_evidence[1].relationship
        == EvidenceRelationship.CONTRADICTS
    )


def test_complete_newsroom_result_construction():
    """Verify end-to-end payload model assembly representing a finished newsroom pipeline."""
    human_in = HumanEditorialInput(
        topic="Breakthrough in Quantum Computing",
        editorial_direction="Examine practical application timelines vs hype.",
    )
    source = Source(
        title="Tech Dispatch Media",
        url="https://techdispatch.io/quantum-2026",
        publisher="Tech Dispatch Media",
        publication_date=date(2026, 1, 15),
        source_type="news_article",
    )
    ev = Evidence(
        source=source,
        excerpt="Researchers demonstrated a 10,000 qubit logical processor with error mitigation.",
        relationship=EvidenceRelationship.SUPPORTS,
    )
    claim = NewsClaim(
        claim_id="CLM-NEWS-001",
        claim="10,000 logical qubits achieved with real-time error correction.",
        researcher_confidence=0.9,
        evidence=[ev],
    )
    r1 = ResearchReport(
        researcher_role=ResearcherRole.NEWS_RESEARCHER,
        topic=human_in.topic,
        claims=[claim],
        unresolved_questions=[],
    )
    r2 = ResearchReport(
        researcher_role=ResearcherRole.CONTEXT_RESEARCHER,
        topic=human_in.topic,
        claims=[],
        unresolved_questions=["What is the physical vs logical qubit ratio?"],
    )
    r3 = ResearchReport(
        researcher_role=ResearcherRole.SKEPTICAL_RESEARCHER,
        topic=human_in.topic,
        claims=[],
        unresolved_questions=["Has this been independently replicated outside the vendor lab?"],
    )

    vc = VerifiedClaim(
        claim_id="CLM-NEWS-001",
        original_claim=claim,
        status=ClaimVerificationStatus.PROBABLE,
        explanation="Peer-reviewed preprint looks solid but independent replication is pending.",
        relevant_evidence=[ev],
    )
    senior = SeniorReport(
        headline="Major Quantum Milestone Claimed by Lab",
        summary="A milestone in quantum computing claims 10,000 logical qubits, awaiting independent replication.",
        verified_claims=[vc],
        final_article="In an announcement that could reshape cryptography and materials science...",
        unresolved_questions=[
            "Has this been independently replicated outside the vendor lab?",
            "What is the physical vs logical qubit ratio?",
        ],
    )
    jester = JesterReport(
        humorous_headline="Scientists Claim Quantum Computer Can Now Break Encryption and Ruin Your Day Faster",
        humorous_article="Good news: quantum supremacy is here. Bad news: your password 'password123' was cracked before you even typed it.",
    )

    result = NewsroomResult(
        human_input=human_in,
        junior_reports=[r1, r2, r3],
        senior_report=senior,
        jester_report=jester,
    )

    assert result.human_input.topic == "Breakthrough in Quantum Computing"
    assert len(result.junior_reports) == 3
    assert result.senior_report.verified_claims[0].status == ClaimVerificationStatus.PROBABLE
    assert "ruin your day faster" in result.jester_report.humorous_headline.lower()

    payload = result.model_dump()
    assert (
        payload["senior_report"]["verified_claims"][0]["relevant_evidence"][0]["source"]["publisher"]
        == "Tech Dispatch Media"
    )


def test_jester_video_script_valid_construction():
    """Test video script models construct properly with both SENIOR and JESTER speakers, target_duration, beat, and format."""
    scene1 = VideoScene(
        scene_id="SCENE-001",
        beat=VideoBeat.LEAD_FACT,
        target_duration=4.5,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-001", "CLM-002"],
        dialogue="Breaking: NextGen Robotics claims full regulatory approval for 500 delivery drones.",
        visual="Senior anchor sitting at a formal news desk with breaking news lower-third graphics.",
        caption="BREAKING: NextGen claims full drone approval",
        transition="fade_in",
        sound_effect="news_intro_chime",
    )
    scene2 = VideoScene(
        scene_id="SCENE-002",
        beat=VideoBeat.REACTION,
        target_duration=6.0,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="Hold on to your coffee cups! Turns out the DOT only authorized 50 drones for a 60-day trial.",
        visual="Jester popping into frame holding a rubber drone with red alert sirens flashing.",
        caption="Wait... 50 drones, not 500?!",
        transition="whip_pan",
        sound_effect="record_scratch",
    )

    script = JesterVideoScript(
        title="Drone Delivery Showdown: Fact vs Fiction",
        hook="Did NextGen just launch 500 autonomous drones, or is someone exaggerating by 10x?",
        target_duration=10.5,
        format=VideoFormat.STANDARD_7_BEAT,
        scenes=[scene1, scene2],
    )

    assert script.title == "Drone Delivery Showdown: Fact vs Fiction"
    assert script.target_duration == 10.5
    assert script.format == VideoFormat.STANDARD_7_BEAT
    assert script.format.value == "standard_7_beat"
    assert len(script.scenes) == 2
    assert script.scenes[0].speaker == VideoSpeaker.SENIOR
    assert script.scenes[0].beat == VideoBeat.LEAD_FACT
    assert script.scenes[0].target_duration == 4.5
    assert script.scenes[0].claim_ids == ["CLM-001", "CLM-002"]
    assert script.scenes[1].speaker == VideoSpeaker.JESTER
    assert script.scenes[1].beat == VideoBeat.REACTION
    assert script.scenes[1].target_duration == 6.0
    assert script.scenes[1].claim_ids == []

    # Test serialization and deserialization
    json_data = script.model_dump_json()
    reloaded = JesterVideoScript.model_validate_json(json_data)
    assert reloaded.scenes[0].scene_id == "SCENE-001"
    assert reloaded.scenes[0].beat == VideoBeat.LEAD_FACT
    assert reloaded.scenes[0].claim_ids == ["CLM-001", "CLM-002"]
    assert reloaded.scenes[1].sound_effect == "record_scratch"
    assert reloaded.scenes[1].beat == VideoBeat.REACTION
    assert reloaded.scenes[1].claim_ids == []
    assert reloaded.format == VideoFormat.STANDARD_7_BEAT


def test_jester_video_script_invalid_values():
    """Test validation constraints on JesterVideoScript and VideoScene."""
    # Invalid speaker
    with pytest.raises(ValidationError):
        VideoScene(
            scene_id="SCENE-001",
            target_duration=5.0,
            speaker="ROBOT_ANCHOR",  # type: ignore[arg-type]
            dialogue="Hello",
            visual="Robot on screen",
        )

    # Non-positive target_duration in scene
    with pytest.raises(ValidationError):
        VideoScene(
            scene_id="SCENE-001",
            target_duration=0.0,
            speaker=VideoSpeaker.SENIOR,
            dialogue="Hello",
            visual="Anchor at desk",
        )

    # Non-positive target duration in script
    with pytest.raises(ValidationError):
        JesterVideoScript(
            title="Title",
            hook="Hook",
            target_duration=-5.0,
            scenes=[],
        )

    # Empty string validation
    with pytest.raises(ValidationError):
        JesterVideoScript(
            title="",
            hook="Hook",
            target_duration=10.0,
            scenes=[],
        )

    with pytest.raises(ValidationError):
        VideoScene(
            scene_id="",
            target_duration=5.0,
            speaker=VideoSpeaker.JESTER,
            dialogue="Hello",
            visual="Anchor",
        )


def test_jester_video_script_renderer_decoupling():
    """Verify the model contains everything for video rendering without newsroom dependencies."""
    renderer_payload = {
        "title": "Autonomous Tech Debunked",
        "hook": "Can a robot deliver your burrito?",
        "target_duration": 15.0,
        "format": "standard_7_beat",
        "scenes": [
            {
                "scene_id": "SCENE-001",
                "beat": "LEAD_FACT",
                "target_duration": 5.0,
                "speaker": "SENIOR",
                "claim_ids": ["CLM-NEWS-001", "CLM-SKEP-001"],
                "dialogue": "Official filings contradict the company statement.",
                "visual": "Split screen of corporate PR vs transportation department memo.",
                "caption": "Filings contradict company PR",
                "transition": "cut",
                "sound_effect": "paper_rustle",
            },
            {
                "scene_id": "SCENE-002",
                "beat": "REACTION",
                "target_duration": 10.0,
                "speaker": "JESTER",
                "claim_ids": [],
                "dialogue": "In other words, their self-driving fleet is mostly driving itself into legal trouble.",
                "visual": "Animated cartoon robot shrugging behind caution tape.",
                "caption": "Driving into legal trouble!",
                "transition": "fade_out",
                "sound_effect": "rimshot",
            },
        ],
    }

    script = JesterVideoScript.model_validate(renderer_payload)
    assert script.target_duration == 15.0
    assert script.format == VideoFormat.STANDARD_7_BEAT
    assert len(script.scenes) == 2
    assert script.scenes[0].speaker == VideoSpeaker.SENIOR
    assert script.scenes[0].beat == VideoBeat.LEAD_FACT
    assert script.scenes[0].target_duration == 5.0
    assert script.scenes[0].claim_ids == ["CLM-NEWS-001", "CLM-SKEP-001"]
    assert script.scenes[1].speaker == VideoSpeaker.JESTER
    assert script.scenes[1].beat == VideoBeat.REACTION
    assert script.scenes[1].target_duration == 10.0
    assert script.scenes[1].claim_ids == []
    assert script.scenes[1].sound_effect == "rimshot"


def test_video_scene_claim_provenance_and_target_duration_coverage():
    """Explicit coverage for Senior scene with multiple claim_ids and Jester scene with empty claim_ids."""
    senior_scene = VideoScene(
        scene_id="SCENE-SENIOR-1",
        beat=VideoBeat.CONTEXT_DISPUTE,
        target_duration=8.0,
        speaker=VideoSpeaker.SENIOR,
        claim_ids=["CLM-CTX-006", "CLM-CTX-008", "CLM-SKEP-001"],
        dialogue="The NDPS Act 1985 remains in force; state hemp rules only cover industrial hemp.",
        visual="Documentary style b-roll with official gazette document overlay.",
    )
    assert len(senior_scene.claim_ids) == 3
    assert "CLM-CTX-006" in senior_scene.claim_ids
    assert senior_scene.target_duration == 8.0
    assert senior_scene.beat == VideoBeat.CONTEXT_DISPUTE

    jester_scene = VideoScene(
        scene_id="SCENE-JESTER-1",
        beat=VideoBeat.INTERPRETATION,
        target_duration=4.2,
        speaker=VideoSpeaker.JESTER,
        claim_ids=[],
        dialogue="And WhatsApp legal experts strike again!",
        visual="Jester holding a magnifying glass to a smoking smartphone.",
    )
    assert jester_scene.claim_ids == []
    assert jester_scene.target_duration == 4.2
    assert jester_scene.beat == VideoBeat.INTERPRETATION

    # Default claim_ids when omitted is empty list and default beat is HOOK
    default_scene = VideoScene(
        scene_id="SCENE-DEFAULT",
        target_duration=3.0,
        speaker=VideoSpeaker.JESTER,
        dialogue="Quick punchline.",
        visual="Visual cue.",
    )
    assert default_scene.claim_ids == []
    assert default_scene.target_duration == 3.0
    assert default_scene.beat == VideoBeat.HOOK
