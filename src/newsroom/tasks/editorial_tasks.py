from crewai import Agent, Task
from newsroom.models import (
    ClaimVerificationStatus,
    JesterReport,
    ResearchReport,
    SeniorReport,
    VerifiedClaim,
)


def create_junior_research_task(
    agent: Agent,
    topic: str,
    editorial_direction: str,
) -> Task:
    """Task definition for a Junior Journalist researching an assigned angle."""
    return Task(
        description=(
            f"Research the assigned topic '{topic}' in accordance with the direction: '{editorial_direction}'.\n"
            f"Adhere strictly to your specialized journalistic perspective: collect factual claims, assign "
            f"explicit provenance sources with excerpts, and flag unresolved questions.\n"
            f"Rules for Source: 'url' must be a valid http/https URL string (never 'N/A'), and 'publication_date' must be YYYY-MM-DD or null."
        ),
        expected_output="A structured ResearchReport conforming to the Pydantic data contract.",
        agent=agent,
        output_pydantic=ResearchReport,
    )


def create_senior_editorial_task(
    agent: Agent,
    junior_reports: list[ResearchReport],
) -> Task:
    """Task definition for the Senior Journalist reconciling Junior reports."""
    summary_input = "\n\n".join(
        f"--- {r.researcher_role.value} ---\n"
        + "\n".join(f"- [{c.claim_id}] {c.claim} (Confidence: {c.researcher_confidence})" for c in r.claims)
        for r in junior_reports
    )
    return Task(
        description=(
            f"Review the following Junior research reports and synthesize an authoritative SeniorReport:\n\n"
            f"{summary_input}\n\n"
            f"1. Compare claims and evidence from all three reporters.\n"
            f"2. Explicitly identify and resolve conflicts.\n"
            f"3. Classify each claim: 'status' MUST strictly be one of: 'VERIFIED', 'PROBABLE', 'DISPUTED', or 'UNSUPPORTED' (Do NOT use 'CONTEXTUALIZES' or other strings).\n"
            f"4. Compose a coherent article, headline, executive summary, and highlight open questions."
        ),
        expected_output="A structured SeniorReport conforming to the Pydantic data contract.",
        agent=agent,
        output_pydantic=SeniorReport,
    )


def create_jester_satire_task(
    agent: Agent,
    senior_report: SeniorReport,
) -> Task:
    """Task definition for the Jester satirizing the Senior report."""
    return Task(
        description=(
            f"Transform the following Senior Journalist report into a witty, satirical piece:\n\n"
            f"Headline: {senior_report.headline}\n"
            f"Summary: {senior_report.summary}\n"
            f"Article: {senior_report.final_article}\n\n"
            f"Rules:\n"
            f"- Modify comedic tone, metaphors, and punchlines.\n"
            f"- Strictly PRESERVE all names, numbers, dates, and disputed uncertainties.\n"
            f"- Do NOT invent new factual claims."
        ),
        expected_output="A structured JesterReport conforming to the Pydantic data contract.",
        agent=agent,
        output_pydantic=JesterReport,
    )


def reconcile_mock_reports(junior_reports: list[ResearchReport]) -> SeniorReport:
    """Deterministic editorial reconciliation logic for offline execution & testing.

    Reconciliation rules:
    - If specific mock benchmark IDs match, apply known conflict resolutions.
    - Otherwise, for generic reports, automatically map each claim to a VerifiedClaim:
      * Multiple supporting sources -> VERIFIED
      * Single supporting source with high confidence -> PROBABLE
      * Contradictions detected -> DISPUTED
      * Zero evidence -> UNSUPPORTED
    """
    verified_claims: list[VerifiedClaim] = []
    all_unresolved: list[str] = []

    claims_by_id = {}
    for report in junior_reports:
        all_unresolved.extend(report.unresolved_questions)
        for c in report.claims:
            claims_by_id[c.claim_id] = c

    # Controlled scenario matching
    if "CLM-NEWS-001" in claims_by_id:
        c1 = claims_by_id["CLM-NEWS-001"]
        verified_claims.append(
            VerifiedClaim(
                claim_id=c1.claim_id,
                original_claim=c1,
                status=ClaimVerificationStatus.VERIFIED,
                explanation="Confirmed by both NextGen company press release and independent eyewitness reports in Metro Daily.",
                relevant_evidence=c1.evidence,
            )
        )

    if "CLM-NEWS-003" in claims_by_id and "CLM-SKEP-001" in claims_by_id:
        c_news = claims_by_id["CLM-NEWS-003"]
        c_skep = claims_by_id["CLM-SKEP-001"]
        combined_evidence = c_news.evidence + c_skep.evidence
        verified_claims.append(
            VerifiedClaim(
                claim_id=c_news.claim_id,
                original_claim=c_news,
                status=ClaimVerificationStatus.DISPUTED,
                explanation=(
                    "NextGen asserts full commercial operational authorization, but the Department of Transportation "
                    "issued a statement declaring only a temporary 60-day evaluation permit for 50 vehicles."
                ),
                relevant_evidence=combined_evidence,
            )
        )

    if "CLM-NEWS-002" in claims_by_id and "CLM-SKEP-002" in claims_by_id:
        c_news = claims_by_id["CLM-NEWS-002"]
        c_skep = claims_by_id["CLM-SKEP-002"]
        c_ctx = claims_by_id.get("CLM-CTX-002")
        combined_ev = c_news.evidence + c_skep.evidence + (c_ctx.evidence if c_ctx else [])
        verified_claims.append(
            VerifiedClaim(
                claim_id=c_news.claim_id,
                original_claim=c_news,
                status=ClaimVerificationStatus.DISPUTED,
                explanation=(
                    "The advertised 18-hour continuous runtime is disputed by leaked supplier bench tests showing "
                    "~9.2 hours under active load, alongside historical industry data showing steep drops in winter."
                ),
                relevant_evidence=combined_ev,
            )
        )

    if "CLM-CTX-001" in claims_by_id:
        c_ctx = claims_by_id["CLM-CTX-001"]
        verified_claims.append(
            VerifiedClaim(
                claim_id=c_ctx.claim_id,
                original_claim=c_ctx,
                status=ClaimVerificationStatus.PROBABLE,
                explanation="Historical studies by Tech Policy Journal and industry records document consistent sidewalk friction in prior trials.",
                relevant_evidence=c_ctx.evidence,
            )
        )

    # Generic claims fallback (if reports contain custom or web-discovered claims not in the mock list)
    already_evaluated_ids = {vc.claim_id for vc in verified_claims}
    for claim_id, claim in claims_by_id.items():
        if claim_id not in already_evaluated_ids:
            if not claim.evidence or claim.researcher_confidence < 0.4:
                status = ClaimVerificationStatus.UNSUPPORTED
                explanation = "Insufficient or missing evidence attached to substantiate this claim."
            elif len(claim.evidence) >= 2 and claim.researcher_confidence >= 0.85:
                status = ClaimVerificationStatus.VERIFIED
                explanation = f"Corroborated by {len(claim.evidence)} distinct evidence items with high confidence."
            else:
                status = ClaimVerificationStatus.PROBABLE
                explanation = f"Supported by preliminary reporting with confidence {claim.researcher_confidence}."

            verified_claims.append(
                VerifiedClaim(
                    claim_id=claim.claim_id,
                    original_claim=claim,
                    status=status,
                    explanation=explanation,
                    relevant_evidence=claim.evidence,
                )
            )

    headline = "NextGen Robotics Deploys Metro Delivery Fleet Amid Regulatory and Battery Disputes"
    summary = (
        "NextGen Robotics launched delivery robots downtown, but municipal authorities dispute the legality "
        "of deploying 500 units under an authorization capped at 50, while supplier records challenge battery claims."
    )
    final_article = (
        "NextGen Robotics officially deployed delivery units across downtown sidewalks this week, hailing the rollout "
        "as a major leap forward for urban logistics. However, an examination of municipal and supplier records reveals "
        "substantial friction. While the company claimed full commercial authorization, the City Transportation Board "
        "confirmed NextGen was granted only a 60-day test permit for 50 vehicles, leaving the status of the remaining 450 "
        "vehicles unclear. Furthermore, leaked supplier benchmarks indicate battery longevity under real load is roughly half "
        "the advertised 18 hours, mirroring difficulties that shuttered rival FlashDelivery in 2024."
    )

    return SeniorReport(
        headline=headline,
        summary=summary,
        verified_claims=verified_claims,
        final_article=final_article,
        unresolved_questions=all_unresolved,
    )


def transform_mock_satire(senior_report: SeniorReport) -> JesterReport:
    """Deterministic satirical transformation for Phase 2 offline execution.

    Applies witty framing and comedic metaphors while preserving every underlying
    fact, name, number, and status of dispute.
    """
    humorous_headline = (
        "City Streets Welcomed by 500 Adorable NextGen Robots, 450 of Which Officially Do Not Exist"
    )
    humorous_article = (
        "In a dazzling feat of entrepreneurial math, NextGen Robotics unveiled 500 autonomous sidewalk rovers this week, "
        "proudly demonstrating that when the City Transportation Board authorizes 50 test permits, the obvious response "
        "is to simply add a zero and hit the road! Company executives promised an astonishing 18 hours of continuous battery "
        "life, though pesky supplier bench tests suggest the bots will likely take a permanent nap after 9.2 hours—just in "
        "time to block crosswalks alongside pedestrian complaints reminiscent of the late, lamented FlashDelivery. "
        "City officials are currently trying to determine whether 450 unauthorized rovers count as a municipal violation "
        "or an impromptu sidewalk revolution."
    )
    return JesterReport(
        humorous_headline=humorous_headline,
        humorous_article=humorous_article,
    )
