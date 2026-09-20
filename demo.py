"""Demo runner for Phase 2 AI Newsroom."""
import logging
from newsroom.flows import NewsroomFlow
from newsroom.models import HumanEditorialInput

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

def main():
    print("\n" + "=" * 70)
    print("AI NEWSROOM - PHASE 2 AGENT LOGIC DEMONSTRATION")
    print("=" * 70 + "\n")

    editorial_input = HumanEditorialInput(
        topic="NextGen Robotics announces autonomous delivery robot fleet",
        editorial_direction="Scrutinize safety records, municipal permits, and technical battery claims.",
    )

    flow = NewsroomFlow(human_input=editorial_input)
    result = flow.kickoff()

    print("\n" + "-" * 70)
    print("1. JUNIOR RESEARCH REPORTS")
    print("-" * 70)
    for report in result.junior_reports:
        print(f"\n[Role: {report.researcher_role.value}]")
        for claim in report.claims:
            print(f"  - Claim ({claim.claim_id}): {claim.claim}")
            print(f"    Confidence: {claim.researcher_confidence} | Evidence items: {len(claim.evidence)}")

    print("\n" + "-" * 70)
    print("2. SENIOR JOURNALIST RECONCILED REPORT")
    print("-" * 70)
    print(f"Headline: {result.senior_report.headline}")
    print(f"Summary:  {result.senior_report.summary}\n")
    print("Verified/Disputed Claims:")
    for vc in result.senior_report.verified_claims:
        print(f"  - [{vc.status.value}] {vc.claim_id}: {vc.explanation}")
    print(f"\nUnresolved Questions: {result.senior_report.unresolved_questions}")

    print("\n" + "-" * 70)
    print("3. JESTER SATIRICAL REPORT")
    print("-" * 70)
    print(f"Humorous Headline: {result.jester_report.humorous_headline}\n")
    print(f"Humorous Article:\n{result.jester_report.humorous_article}")
    print("\n" + "=" * 70)
    print("DEMO COMPLETE: Full NewsroomResult constructed.")
    print("=" * 70 + "\n")

if __name__ == "__main__":
    main()
