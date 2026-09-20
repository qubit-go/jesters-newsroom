"""Explicit production approval gates for Phase 8.

Enforces:
- Generation, validation, and authorization are separate concerns.
- A technically valid artifact is not automatically an approved artifact.
- Gates produce structured GateDecision records (PENDING, APPROVED, REJECTED).
- PENDING pauses execution safely without recording a failure.
"""
from pathlib import Path
from newsroom.models import (
    JesterVideoScript,
    SeniorReport,
)
from newsroom.tasks.video_tasks import (
    validate_dialogue_completeness,
    validate_dialogue_provenance,
    validate_script_provenance,
)
from newsroom.production.models import (
    GateDecision,
    GateDecisionStatus,
    GateType,
)
from video.rendering.models import RenderResult, RenderStatus


class EditorialGate:
    """Evaluates factual grounding and script provenance before authorizing production."""

    def evaluate(
        self,
        senior_report: SeniorReport,
        script: JesterVideoScript,
        auto_approve: bool = False,
        reviewer: str = "editorial_board",
        decision_notes: str = "",
    ) -> GateDecision:
        """Audit script claims and dialogue against the authoritative SeniorReport.

        If validation fails, returns REJECTED.
        If validation passes and auto_approve is True, returns APPROVED.
        If validation passes and auto_approve is False, returns PENDING.
        """
        # 1. Verify SeniorReport content
        if not senior_report.verified_claims:
            return GateDecision(
                gate_type=GateType.EDITORIAL,
                status=GateDecisionStatus.REJECTED,
                reviewer=reviewer,
                decision_notes="SeniorReport contains zero verified claims to ground the video script.",
            )

        # 2. Check script provenance (no phantom claims)
        prov_res = validate_script_provenance(script, senior_report, strict=False)
        if not prov_res.is_valid:
            return GateDecision(
                gate_type=GateType.EDITORIAL,
                status=GateDecisionStatus.REJECTED,
                reviewer=reviewer,
                decision_notes=f"Script provenance audit failed: phantom claims {prov_res.phantom_claims}",
            )

        # 3. Check dialogue provenance separation and completeness
        try:
            validate_dialogue_provenance(script)
            validate_dialogue_completeness(script)
        except ValueError as e:
            return GateDecision(
                gate_type=GateType.EDITORIAL,
                status=GateDecisionStatus.REJECTED,
                reviewer=reviewer,
                decision_notes=f"Dialogue audit failed: {e}",
            )

        # 4. Determine approval or pending state
        if auto_approve:
            return GateDecision(
                gate_type=GateType.EDITORIAL,
                status=GateDecisionStatus.APPROVED,
                reviewer=reviewer,
                decision_notes=decision_notes or "Editorial approval granted (automated authorization).",
            )

        return GateDecision(
            gate_type=GateType.EDITORIAL,
            status=GateDecisionStatus.PENDING,
            reviewer=reviewer,
            decision_notes=decision_notes or "Script validated successfully. Awaiting human editorial authorization.",
        )


class MediaReviewGate:
    """Evaluates rendered video output integrity before authorizing publication."""

    def evaluate(
        self,
        render_result: RenderResult,
        auto_approve: bool = False,
        reviewer: str = "broadcast_reviewer",
        decision_notes: str = "",
    ) -> GateDecision:
        """Verify render success and file presence before authorizing publication.

        If render failed or output missing, returns REJECTED.
        If render succeeded and auto_approve is True, returns APPROVED.
        If render succeeded and auto_approve is False, returns PENDING.
        """
        # 1. Verify render status
        if render_result.status != RenderStatus.SUCCESS:
            return GateDecision(
                gate_type=GateType.FINAL_MEDIA,
                status=GateDecisionStatus.REJECTED,
                reviewer=reviewer,
                decision_notes=(
                    f"Video rendering failed with status '{render_result.status.value}': "
                    f"{render_result.error_message or 'Unknown render error'}"
                ),
            )

        # 2. Verify physical output file exists and is non-empty
        out_path = render_result.output_path
        if not out_path or not out_path.is_file() or out_path.stat().st_size == 0:
            return GateDecision(
                gate_type=GateType.FINAL_MEDIA,
                status=GateDecisionStatus.REJECTED,
                reviewer=reviewer,
                decision_notes=f"Rendered video file is missing or empty at '{out_path}'.",
            )

        # 3. Determine approval or pending state
        if auto_approve:
            return GateDecision(
                gate_type=GateType.FINAL_MEDIA,
                status=GateDecisionStatus.APPROVED,
                reviewer=reviewer,
                decision_notes=decision_notes or "Final media review passed (automated authorization).",
            )

        return GateDecision(
            gate_type=GateType.FINAL_MEDIA,
            status=GateDecisionStatus.PENDING,
            reviewer=reviewer,
            decision_notes=decision_notes or "Render verified. Awaiting final broadcast sign-off.",
        )
