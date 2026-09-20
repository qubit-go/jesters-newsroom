"""Core Pydantic data schemas for the AI Newsroom system.

Defines the human input contract, intermediate research dispatches,
senior synthesized reports, and the satirical Jester output.
All inter-agent communication and system outputs MUST strictly conform
to these models.
"""
from datetime import date
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class ResearcherRole(str, Enum):
    """Junior Journalist research perspective roles."""
    NEWS_RESEARCHER = "NEWS_RESEARCHER"
    CONTEXT_RESEARCHER = "CONTEXT_RESEARCHER"
    SKEPTICAL_RESEARCHER = "SKEPTICAL_RESEARCHER"


class EvidenceRelationship(str, Enum):
    """Relationship of an evidence piece to a specific claim."""
    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    CONTEXTUALIZES = "CONTEXTUALIZES"
    NEUTRAL = "NEUTRAL"


class ClaimVerificationStatus(str, Enum):
    """Verification classification decided by Senior Journalist."""
    VERIFIED = "VERIFIED"
    DISPUTED = "DISPUTED"
    UNSUPPORTED = "UNSUPPORTED"
    PROBABLE = "PROBABLE"


class HumanEditorialInput(BaseModel):
    """Input payload provided by the human editor to drive the newsroom."""
    topic: str = Field(..., description="The main topic or subject to investigate.", min_length=1)
    editorial_direction: str = Field(
        ...,
        description="Human editor's instructions, framing, or specific angles to pursue.",
        min_length=1,
    )


class Source(BaseModel):
    """Metadata describing a published source cited in reporting."""
    title: str = Field(..., description="Title of the article or publication.", min_length=1)
    url: str | HttpUrl = Field(..., description="Web URL of the publication.")
    publisher: str = Field(..., description="Publishing organization or outlet.", min_length=1)
    publication_date: date = Field(..., description="Date the source was published.")
    source_type: str = Field(
        ...,
        description="Type of source, e.g., 'news_article', 'press_release', 'primary_document', 'academic_paper'.",
        min_length=1,
    )


class Evidence(BaseModel):
    """A specific excerpt or data point extracted from a source."""
    source: Source = Field(..., description="The source where the evidence was found.")
    excerpt: str = Field(..., description="Verbatim or precise factual excerpt from the source.", min_length=1)
    relationship: EvidenceRelationship = Field(
        ...,
        description="Whether this evidence SUPPORTS, CONTRADICTS, CONTEXTUALIZES, or is NEUTRAL towards the claim.",
    )


class NewsClaim(BaseModel):
    """An individual atomic claim identified by a Junior Journalist."""
    claim_id: str = Field(
        ...,
        description="Unique identifier for the claim (e.g. 'CLM-NEWS-001').",
        min_length=1,
    )
    claim: str = Field(..., description="Atomic factual claim statement.", min_length=1)
    researcher_confidence: float = Field(
        ...,
        description="Junior researcher's confidence in this claim between 0.0 and 1.0.",
        ge=0.0,
        le=1.0,
    )
    evidence: list[Evidence] = Field(
        default_factory=list,
        description="Collection of evidence supporting or contradicting this claim.",
    )


class ResearchReport(BaseModel):
    """Dispatch produced by an individual Junior Journalist."""
    researcher_role: ResearcherRole = Field(
        ...,
        description="The specialized perspective of the junior researcher.",
    )
    topic: str = Field(..., description="Topic of the research dispatch.", min_length=1)
    claims: list[NewsClaim] = Field(
        default_factory=list,
        description="List of atomic claims discovered during research.",
    )
    unresolved_questions: list[str] = Field(
        default_factory=list,
        description="Open questions or missing information discovered during reporting.",
    )


class VerifiedClaim(BaseModel):
    """A claim evaluated, resolved, and categorized by the Senior Journalist."""
    claim_id: str = Field(
        ...,
        description="Identifier matching the original NewsClaim ID.",
        min_length=1,
    )
    original_claim: NewsClaim = Field(
        ...,
        description="The original claim submitted by the Junior Journalist.",
    )
    status: ClaimVerificationStatus = Field(
        ...,
        description="Epistemic status of the claim (VERIFIED, DISPUTED, UNSUPPORTED, PROBABLE).",
    )
    explanation: str = Field(
        ...,
        description="Senior Journalist's editorial reasoning and evidence reconciliation.",
        min_length=1,
    )
    relevant_evidence: list[Evidence] = Field(
        default_factory=list,
        description="Specific evidence pieces that substantiate the Senior's conclusion.",
    )


class SeniorReport(BaseModel):
    """Finalized investigative news report produced by Senior Journalist."""
    headline: str = Field(..., description="Authoritative news headline.", min_length=1)
    summary: str = Field(..., description="Executive summary of verified findings.", min_length=1)
    verified_claims: list[VerifiedClaim] = Field(
        default_factory=list,
        description="Categorized and reconciled claims across all junior dispatches.",
    )
    final_article: str = Field(..., description="Full synthesized news article draft.", min_length=1)
    unresolved_questions: list[str] = Field(
        default_factory=list,
        description="Remaining unanswered questions after cross-checking research.",
    )


class JesterReport(BaseModel):
    """Satirical / humorous adaptation produced by the Jester agent.

    The Jester transforms the Senior Report into humor and does not independently
    verify facts or generate references/metadata.
    """
    humorous_headline: str = Field(
        ...,
        description="Humorous or satirical headline based on the Senior report.",
        min_length=1,
    )
    humorous_article: str = Field(
        ...,
        description="Humorous adaptation of the factual article.",
        min_length=1,
    )


class VideoSpeaker(str, Enum):
    """Supported speaker identities for video rendering."""
    SENIOR = "SENIOR"
    JESTER = "JESTER"


class VideoBeat(str, Enum):
    """Explicit narrative beats in the standard video format."""
    HOOK = "HOOK"
    LEAD_FACT = "LEAD_FACT"
    REACTION = "REACTION"
    CONTEXT_DISPUTE = "CONTEXT_DISPUTE"
    INTERPRETATION = "INTERPRETATION"
    TAKEAWAY = "TAKEAWAY"
    PUNCHLINE = "PUNCHLINE"


class VideoFormat(str, Enum):
    """Explicit video format identifier."""
    STANDARD_7_BEAT = "standard_7_beat"


class VideoScene(BaseModel):
    """An individual scene in a video script with timing, speaker, visual, and audio instructions."""
    scene_id: str = Field(
        ...,
        description="Unique identifier for the scene (e.g., 'SCENE-001').",
        min_length=1,
    )
    target_duration: float = Field(
        ...,
        description="Desired approximate duration of the scene in seconds. Eventual TTS audio duration will determine actual rendered timing.",
        gt=0,
    )
    speaker: VideoSpeaker = Field(
        ...,
        description="Speaker identity delivering the dialogue in this scene.",
    )
    beat: VideoBeat = Field(
        default=VideoBeat.HOOK,
        description="The editorial narrative beat purpose of this scene.",
    )
    dialogue: str = Field(
        ...,
        description="Spoken dialogue or voiceover content.",
    )
    visual: str = Field(
        ...,
        description="Visual description, asset prompt, or scene imagery instructions.",
        min_length=1,
    )
    claim_ids: list[str] = Field(
        default_factory=list,
        description="Optional list of claim IDs supporting this scene dialogue for traceability and auditing.",
    )
    caption: str | None = Field(
        default=None,
        description="On-screen text or subtitle caption.",
    )
    transition: str | None = Field(
        default=None,
        description="Visual transition into/out of the scene (e.g., 'cut', 'fade_in', 'cross_dissolve').",
    )
    sound_effect: str | None = Field(
        default=None,
        description="Audio cue or sound effect (e.g., 'record_scratch', 'bell', 'whoosh').",
    )


class JesterVideoScript(BaseModel):
    """Independent video script contract representing everything required to render a video.

    Decoupled from newsroom domain logic so video rendering systems can consume
    it directly without needing to understand editorial workflows or claims.
    """
    title: str = Field(
        ...,
        description="Video title.",
        min_length=1,
    )
    hook: str = Field(
        ...,
        description="Engaging opening hook or premise.",
        min_length=1,
    )
    target_duration: float = Field(
        ...,
        description="Target total duration of the video in seconds.",
        gt=0,
    )
    format: VideoFormat = Field(
        default=VideoFormat.STANDARD_7_BEAT,
        description="Explicit video format specification identifier.",
    )
    scenes: list[VideoScene] = Field(
        default_factory=list,
        description="Ordered sequence of video scenes.",
    )


class ProvenanceIssueType(str, Enum):
    """Classification of provenance and epistemic issues during script validation."""
    PHANTOM_CLAIM = "PHANTOM_CLAIM"
    UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"
    DISPUTED_CLAIM = "DISPUTED_CLAIM"
    PROBABLE_CLAIM = "PROBABLE_CLAIM"


class ProvenanceIssue(BaseModel):
    """An issue or warning identified during video script provenance validation."""
    issue_type: ProvenanceIssueType = Field(
        ...,
        description="Type of issue (PHANTOM_CLAIM for missing claims, or epistemic status for existing claims).",
    )
    claim_id: str = Field(..., description="The referenced claim ID.")
    scene_ids: list[str] = Field(
        default_factory=list,
        description="List of scene IDs referencing this claim.",
    )
    message: str = Field(..., description="Descriptive explanation of the provenance or epistemic warning.")
    status: ClaimVerificationStatus | None = Field(
        default=None,
        description="Epistemic status of the claim if known in SeniorReport.",
    )


class ScriptValidationResult(BaseModel):
    """Structured audit outcome evaluating video script claim provenance."""
    is_valid: bool = Field(
        ...,
        description="True if zero phantom claims exist. Epistemic warnings do not invalidate the script.",
    )
    has_warnings: bool = Field(
        ...,
        description="True if any referenced claim has non-verified status (UNSUPPORTED, DISPUTED, PROBABLE).",
    )
    issues: list[ProvenanceIssue] = Field(
        default_factory=list,
        description="Collection of all issues and warnings encountered during audit.",
    )
    phantom_claims: list[str] = Field(
        default_factory=list,
        description="List of claim_ids referenced by scenes that do NOT exist in the SeniorReport.",
    )
    referenced_claims: dict[str, ClaimVerificationStatus] = Field(
        default_factory=dict,
        description="Mapping of all valid referenced claim IDs to their SeniorReport epistemic status.",
    )
    claim_to_scenes: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Mapping from claim_id to list of scene_ids referencing it.",
    )

    @property
    def phantom_issues(self) -> list[ProvenanceIssue]:
        """Convenience property for filtering phantom claim issues."""
        return [i for i in self.issues if i.issue_type == ProvenanceIssueType.PHANTOM_CLAIM]

    @property
    def warnings(self) -> list[ProvenanceIssue]:
        """Convenience property for filtering epistemic warnings (non-phantom issues)."""
        return [i for i in self.issues if i.issue_type != ProvenanceIssueType.PHANTOM_CLAIM]


class NewsroomResult(BaseModel):
    """Final, complete payload returned at the conclusion of the NewsroomFlow."""
    human_input: HumanEditorialInput = Field(
        ...,
        description="The initial human input that triggered this newsroom run.",
    )
    junior_reports: list[ResearchReport] = Field(
        default_factory=list,
        description="Independent reports produced by the three Junior Journalists.",
    )
    senior_report: SeniorReport = Field(
        ...,
        description="Reconciled, authoritative investigative report from the Senior Journalist.",
    )
    jester_report: JesterReport = Field(
        ...,
        description="Satirical adaptation of the Senior report produced by the Jester.",
    )
    video_script: JesterVideoScript | None = Field(
        default=None,
        description="Candidate video script generated downstream from verified newsroom results.",
    )
