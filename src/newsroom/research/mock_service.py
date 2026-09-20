from datetime import date
from newsroom.models import (
    Evidence,
    EvidenceRelationship,
    NewsClaim,
    ResearcherRole,
    ResearchReport,
    Source,
)


def get_mock_research(role: ResearcherRole, topic: str) -> ResearchReport:
    """Provides deterministic, multi-perspective mock research findings.

    This simulates the specialized findings of Junior Journalists for Phase 2 testing
    without making real web calls or external API queries.
    """
    if role == ResearcherRole.NEWS_RESEARCHER:
        # Breaking News Researcher: Who, what, when, primary official claims
        source_press = Source(
            title="NextGen Robotics Launches Fleet of 500 Autonomous Delivery Units in Metro Area",
            url="https://nextgenrobotics.example.com/press/delivery-launch",
            publisher="NextGen Robotics PR",
            publication_date=date(2025, 3, 1),
            source_type="press_release",
        )
        source_metro = Source(
            title="City Welcomes Autonomous Delivery Robots to Downtown Streets",
            url="https://metrodaily.example.com/news/tech/delivery-robots-arrive",
            publisher="Metro Daily Gazette",
            publication_date=date(2025, 3, 2),
            source_type="news_outlet",
        )

        claims = [
            NewsClaim(
                claim_id="CLM-NEWS-001",
                claim="NextGen Robotics deployed 500 sidewalk delivery robots across the central metro corridor on March 1, 2025.",
                evidence=[
                    Evidence(
                        source=source_press,
                        excerpt="NextGen Robotics officially deployed 500 autonomous units across the central metropolitan zone this Monday.",
                        relationship=EvidenceRelationship.SUPPORTS,
                    ),
                    Evidence(
                        source=source_metro,
                        excerpt="Eyewitnesses and city authorities observed several hundred robotic rovers operating along downtown sidewalks yesterday.",
                        relationship=EvidenceRelationship.SUPPORTS,
                    ),
                ],
                researcher_confidence=0.95,
            ),
            NewsClaim(
                claim_id="CLM-NEWS-002",
                claim="The delivery bots feature high-capacity solid-state batteries providing 18 hours of continuous operation per charge.",
                evidence=[
                    Evidence(
                        source=source_press,
                        excerpt="Each unit utilizes custom solid-state battery architecture yielding up to 18 hours of continuous delivery uptime.",
                        relationship=EvidenceRelationship.SUPPORTS,
                    )
                ],
                researcher_confidence=0.85,
            ),
            NewsClaim(
                claim_id="CLM-NEWS-003",
                claim="The municipal transport authority granted full commercial operational authorization for the fleet.",
                evidence=[
                    Evidence(
                        source=source_press,
                        excerpt="Operations have commenced under formal approval granted by the Department of Transportation.",
                        relationship=EvidenceRelationship.SUPPORTS,
                    )
                ],
                researcher_confidence=0.80,
            ),
        ]

        unresolved = [
            "What is the exact financial breakdown per delivery for local merchants?"
        ]

        return ResearchReport(
            researcher_role=role,
            topic=topic,
            claims=claims,
            unresolved_questions=unresolved,
        )

    elif role == ResearcherRole.CONTEXT_RESEARCHER:
        # Context and Background Researcher: Historical precedents, comparisons, sector dynamics
        source_archive = Source(
            title="Analysis: Two Years of Urban Robotic Delivery Trials in North America",
            url="https://techpolicyjournal.example.org/papers/autonomous-delivery-analysis",
            publisher="Tech Policy Journal",
            publication_date=date(2024, 11, 10),
            source_type="academic_paper",
        )
        source_industry = Source(
            title="FlashDelivery Shuts Down Robot Pilot Following Severe Winter Disruptions",
            url="https://industrywire.example.com/logistics/flashdelivery-pilot-ends",
            publisher="Logistics Industry Wire",
            publication_date=date(2024, 2, 14),
            source_type="news_outlet",
        )

        claims = [
            NewsClaim(
                claim_id="CLM-CTX-001",
                claim="Previous autonomous sidewalk delivery trials in 2024 generated significant pedestrian friction and municipal safety complaints.",
                evidence=[
                    Evidence(
                        source=source_archive,
                        excerpt="In 2024 pilot programs across three major metropolitan areas, pedestrian sidewalk blockage incidents surged 34% during peak transit hours.",
                        relationship=EvidenceRelationship.SUPPORTS,
                    ),
                    Evidence(
                        source=source_industry,
                        excerpt="Competitor FlashDelivery cancelled their 2024 sidewalk program citing repeated pedestrian conflicts and adverse weather performance.",
                        relationship=EvidenceRelationship.CONTEXTUALIZES,
                    ),
                ],
                researcher_confidence=0.90,
            ),
            NewsClaim(
                claim_id="CLM-CTX-002",
                claim="Solid-state battery claims in robotics routinely see a 40% reduction in effective operating time during sub-freezing temperatures.",
                evidence=[
                    Evidence(
                        source=source_archive,
                        excerpt="Empirical benchmarks indicate that low-temperature environments degrade advertised solid-state runtime by 35% to 45%.",
                        relationship=EvidenceRelationship.CONTEXTUALIZES,
                    )
                ],
                researcher_confidence=0.85,
            ),
        ]

        unresolved = [
            "Are there dedicated designated charging and maintenance depots within city limits?"
        ]

        return ResearchReport(
            researcher_role=role,
            topic=topic,
            claims=claims,
            unresolved_questions=unresolved,
        )

    elif role == ResearcherRole.SKEPTICAL_RESEARCHER:
        # Skeptical Investigative Researcher: Contradictions, missing permits, disputed claims
        source_dot_spokesperson = Source(
            title="City Transportation Board Statement on Commercial Sidewalk Permits",
            url="https://dot.gov.example/press/robot-permit-clarification",
            publisher="Department of Transportation",
            publication_date=date(2025, 3, 2),
            source_type="press_release",
        )
        source_whistleblower = Source(
            title="Leaked Supplier Test Data Questions NextGen Battery Claims",
            url="https://investigativetech.example.org/nextgen-battery-memo",
            publisher="Investigative Tech Watch",
            publication_date=date(2025, 2, 26),
            source_type="news_outlet",
        )

        claims = [
            NewsClaim(
                claim_id="CLM-SKEP-001",
                claim="NextGen Robotics does NOT have full commercial authorization; the city has only issued a temporary pilot evaluation permit for 50 vehicles.",
                evidence=[
                    Evidence(
                        source=source_dot_spokesperson,
                        excerpt="The Board has not authorized 500 commercial vehicles. NextGen Robotics was issued a 60-day test permit capped at 50 units only.",
                        relationship=EvidenceRelationship.CONTRADICTS,
                    )
                ],
                researcher_confidence=0.95,
            ),
            NewsClaim(
                claim_id="CLM-SKEP-002",
                claim="Internal supplier testing reports demonstrate battery life under real load averages 9 hours rather than the advertised 18 hours.",
                evidence=[
                    Evidence(
                        source=source_whistleblower,
                        excerpt="Bench tests conducted by tier-1 cell suppliers revealed average operating duration under active cargo load of 9.2 hours.",
                        relationship=EvidenceRelationship.CONTRADICTS,
                    )
                ],
                researcher_confidence=0.80,
            ),
        ]

        unresolved = [
            "Why did NextGen deploy 500 units if the municipal cap is legally set at 50?",
            "Has the city initiated an enforcement action or impound order?"
        ]

        return ResearchReport(
            researcher_role=role,
            topic=topic,
            claims=claims,
            unresolved_questions=unresolved,
        )

    raise ValueError(f"Unknown researcher role: {role}")
