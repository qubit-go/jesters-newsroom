"""Presentation and export utilities for the Streamlit UI."""
from newsroom.models import (
    ClaimVerificationStatus,
    EvidenceRelationship,
    NewsroomResult,
)


def get_status_badge(status: ClaimVerificationStatus) -> str:
    """Returns a visual badge string with an emoji for verification status."""
    badges = {
        ClaimVerificationStatus.VERIFIED: "🟢 **VERIFIED**",
        ClaimVerificationStatus.PROBABLE: "🟡 **PROBABLE**",
        ClaimVerificationStatus.DISPUTED: "🔴 **DISPUTED**",
        ClaimVerificationStatus.UNSUPPORTED: "⚪ **UNSUPPORTED**",
    }
    return badges.get(status, f"**{status.value}**")


def get_relationship_badge(rel: EvidenceRelationship) -> str:
    """Returns an indicator badge for evidence relationship."""
    rel_badges = {
        EvidenceRelationship.SUPPORTS: "✅ SUPPORTS",
        EvidenceRelationship.CONTRADICTS: "❌ CONTRADICTS",
        EvidenceRelationship.CONTEXTUALIZES: "ℹ️ CONTEXTUALIZES",
    }
    return rel_badges.get(rel, rel.value)


def export_newsroom_result_markdown(result: NewsroomResult) -> str:
    """Renders the entire NewsroomResult into a clean, formatted Markdown document."""
    lines = []
    lines.append(f"# AI Newsroom Editorial Report: {result.senior_report.headline}\n")
    lines.append(f"**Topic:** {result.human_input.topic}")
    lines.append(f"**Editorial Direction:** {result.human_input.editorial_direction}\n")
    lines.append("---\n")

    lines.append("## Executive Summary\n")
    lines.append(f"{result.senior_report.summary}\n")

    lines.append("## Synthesized News Article\n")
    lines.append(f"{result.senior_report.final_article}\n")

    lines.append("## Fact-Checked Claims\n")
    for vc in result.senior_report.verified_claims:
        lines.append(f"### [{vc.status.value}] {vc.claim_id}")
        lines.append(f"**Original Claim:** {vc.original_claim.claim}")
        lines.append(f"**Senior Explanation:** {vc.explanation}")
        if vc.relevant_evidence:
            lines.append("\n**Supporting Evidence:**")
            for ev in vc.relevant_evidence:
                lines.append(
                    f"- *{ev.relationship.value}* from [{ev.source.title}]({ev.source.url}) ({ev.source.publisher}):"
                )
                lines.append(f"  > \"{ev.excerpt}\"")
        lines.append("")

    if result.senior_report.unresolved_questions:
        lines.append("## Unresolved Questions\n")
        for q in result.senior_report.unresolved_questions:
            lines.append(f"- {q}")
        lines.append("")

    lines.append("---\n")
    lines.append("## Jester Satirical Adaptation\n")
    lines.append(f"### {result.jester_report.humorous_headline}\n")
    lines.append(f"{result.jester_report.humorous_article}\n")

    lines.append("---\n")
    lines.append("## Junior Research Dispatches\n")
    for report in result.junior_reports:
        lines.append(f"### Dispatches: {report.researcher_role.value}")
        for c in report.claims:
            lines.append(f"- **[{c.claim_id}]** {c.claim} *(Confidence: {c.researcher_confidence})*")
            for ev in c.evidence:
                lines.append(f"  - Source: [{ev.source.title}]({ev.source.url}) ({ev.source.publisher})")
                lines.append(f"  - Excerpt: \"{ev.excerpt}\"")
        if report.unresolved_questions:
            lines.append("  - *Open Questions:*")
            for q in report.unresolved_questions:
                lines.append(f"    * {q}")
        lines.append("")

    if result.video_script:
        lines.append("---\n")
        lines.append("## Jester Video Production Script\n")
        lines.append(f"**Title:** {result.video_script.title}")
        lines.append(f"**Hook:** {result.video_script.hook}")
        lines.append(f"**Target Duration:** {result.video_script.target_duration}s\n")
        lines.append("### Scene Breakdown\n")
        status_map = {}
        if result.senior_report and result.senior_report.verified_claims:
            status_map = {vc.claim_id: vc.status.value for vc in result.senior_report.verified_claims}

        for sc in result.video_script.scenes:
            if sc.claim_ids:
                claim_items = [
                    f"{cid} ({status_map[cid]})" if cid in status_map else cid
                    for cid in sc.claim_ids
                ]
                provenance = f"*(Claims: {', '.join(claim_items)})*"
            else:
                provenance = "*(Comedic reaction)*"
            lines.append(f"- **[{sc.scene_id}] {sc.speaker.value}** ({sc.target_duration}s) {provenance}")
            lines.append(f"  - **Dialogue:** \"{sc.dialogue}\"")
            lines.append(f"  - **Visual:** {sc.visual}")
            if sc.caption:
                lines.append(f"  - **Caption:** \"{sc.caption}\"")
        lines.append("")

    return "\n".join(lines)
