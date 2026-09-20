"""Streamlit Presentation Layer for AI Newsroom.

Architectural Rule:
This app is strictly a presentation and input layer.
It does NOT orchestrate agents or duplicate business logic.
Workflow:
  HumanEditorialInput -> NewsroomFlow -> NewsroomResult -> Streamlit rendering.
"""
import logging
import os
import streamlit as st
from dotenv import load_dotenv

# Ensure environment variables and HttpUrl serialization patch are loaded
import newsroom
from newsroom.flows import NewsroomFlow
from newsroom.models import (
    ClaimVerificationStatus,
    HumanEditorialInput,
    NewsroomResult,
)
from newsroom.research import get_search_provider
from newsroom.tasks import (
    generate_script_from_newsroom,
    validate_script_provenance,
)
from video import generate_video_script
from newsroom.ui_helpers import (
    export_newsroom_result_markdown,
    get_relationship_badge,
    get_status_badge,
)

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# Page Configuration
st.set_page_config(
    page_title="AI Newsroom",
    page_icon="📰",
    layout="wide",
)

st.title("📰 AI Newsroom")
st.caption("Agentic Newsroom Architecture with Pydantic, CrewAI, and Multi-Perspective Verification")

# -------------------------------------------------------------
# SIDEBAR: SETTINGS & CONFIGURATION
# -------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Editorial Settings")

    execution_mode = st.radio(
        "Execution Mode",
        options=["Fast Deterministic Mode", "Live LLM Agent Mode"],
        index=0,
        help="Fast Mode executes search and uses deterministic reconciliation. Live LLM Mode calls CrewAI agents via Gemini/OpenAI.",
    )

    search_provider_choice = st.selectbox(
        "Search Provider",
        options=["duckduckgo", "mock", "serper"],
        index=0,
        help="DuckDuckGo is free and requires no API key. Mock uses controlled offline data.",
    )

    st.divider()
    st.markdown("### Agent Roster")
    st.markdown("- **Junior 1**: Breaking News Researcher")
    st.markdown("- **Junior 2**: Context & Background")
    st.markdown("- **Junior 3**: Skeptical Fact-Checker")
    st.markdown("- **Senior**: Chief Reconciler & Editor")
    st.markdown("- **Jester**: Satirical Commentator")

# -------------------------------------------------------------
# SECTION 1: HUMAN EDITOR INPUT
# -------------------------------------------------------------
st.subheader("✍️ Human Editorial Directive")

col_input1, col_input2 = st.columns([1, 1])

default_topic = "How would India's economy benefit from the recent decision by Parliament to legalize marijuana? Use official sources to identify the size of the newly legalized market and estimate the expected tax revenue."
default_direction = "Verify if Parliament has actually legalized marijuana under the NDPS Act. Scrutinize official government gazettes, check historical industrial hemp policies vs illicit cannabis trade estimates, and flag false premises."

with col_input1:
    topic_input = st.text_area(
        "News Topic",
        value=default_topic,
        height=110,
        help="Enter the central news topic, question, or breaking event.",
    )

with col_input2:
    direction_input = st.text_area(
        "Editorial Direction & Angle",
        value=default_direction,
        height=110,
        help="Provide instructions, angles to explore, or specific lines of inquiry for the newsroom.",
    )

run_button = st.button("🚀 Run Newsroom", type="primary", use_container_width=True)

# -------------------------------------------------------------
# EXECUTION & RESULTS RENDERING
# -------------------------------------------------------------
if run_button:
    if not topic_input.strip() or not direction_input.strip():
        st.warning("Please provide both a News Topic and an Editorial Direction.")
    else:
        # Create HumanEditorialInput contract
        editorial_input = HumanEditorialInput(
            topic=topic_input.strip(),
            editorial_direction=direction_input.strip(),
        )

        progress_container = st.status("Newsroom Pipeline Active...", expanded=True)
        status_log = []

        def update_status(msg: str):
            status_log.append(msg)
            progress_container.write(f"• {msg}")

        try:
            # Instantiate SearchProvider
            provider = get_search_provider(search_provider_choice)
            use_mock = (search_provider_choice == "mock")
            use_llm = (execution_mode == "Live LLM Agent Mode")

            # Initialize and execute NewsroomFlow
            flow = NewsroomFlow(
                human_input=editorial_input,
                search_provider=provider,
                use_mock_data=use_mock,
                use_live_llm=use_llm,
                status_callback=update_status,
            )

            result: NewsroomResult = flow.kickoff()
            progress_container.update(label="✅ Newsroom Workflow Complete!", state="complete", expanded=False)
            st.session_state["newsroom_result"] = result

        except Exception as e:
            progress_container.update(label="❌ Pipeline Encountered an Error", state="error", expanded=True)
            st.error(f"Execution failed: {str(e)}")
            st.info("Tip: If running in Live LLM Mode and encountering API quota limits, switch to 'Fast Deterministic Mode' in the sidebar.")

# Load pre-computed sample results if available and no active run in session state
if "newsroom_result" not in st.session_state and os.path.exists("sample_marijuana_result.json"):
    try:
        with open("sample_marijuana_result.json", "r") as f:
            st.session_state["newsroom_result"] = NewsroomResult.model_validate_json(f.read())
    except Exception:
        pass

# Render stored results if present in session state
if "newsroom_result" in st.session_state:
    result: NewsroomResult = st.session_state["newsroom_result"]

    st.divider()

    # -------------------------------------------------------------
    # SECTION 2: INTERMEDIATE JUNIOR RESEARCH REPORTS
    # -------------------------------------------------------------
    st.subheader("🕵️ Junior Journalist Dispatches")
    st.caption("Each Junior Journalist independently gathers evidence aligned with their specialized mandate.")

    tab_news, tab_ctx, tab_skep = st.tabs([
        "Junior 1 — News Researcher",
        "Junior 2 — Context Researcher",
        "Junior 3 — Skeptical Researcher",
    ])

    junior_tabs = [
        (tab_news, "NEWS_RESEARCHER"),
        (tab_ctx, "CONTEXT_RESEARCHER"),
        (tab_skep, "SKEPTICAL_RESEARCHER"),
    ]

    for tab, role_val in junior_tabs:
        with tab:
            matching_reports = [r for r in result.junior_reports if r.researcher_role.value == role_val]
            if matching_reports:
                report = matching_reports[0]
                st.markdown(f"**Topic:** {report.topic}")
                st.markdown(f"**Total Claims Discovered:** {len(report.claims)}")

                if not report.claims:
                    st.info("No claims were extracted for this angle.")

                for claim in report.claims:
                    with st.expander(f"📌 [{claim.claim_id}] {claim.claim[:90]}...", expanded=False):
                        st.markdown(f"**Full Claim:** {claim.claim}")
                        st.markdown(f"**Researcher Confidence:** `{claim.researcher_confidence:.2f}`")
                        st.markdown("#### Evidence & Sources:")
                        for ev in claim.evidence:
                            st.markdown(f"- **{get_relationship_badge(ev.relationship)}** from [{ev.source.title}]({ev.source.url})")
                            st.caption(f"Publisher: {ev.source.publisher} | Date: {ev.source.publication_date}")
                            st.info(f"\"{ev.excerpt}\"")

                if report.unresolved_questions:
                    st.markdown("#### ❓ Unresolved Questions:")
                    for q in report.unresolved_questions:
                        st.markdown(f"- {q}")
            else:
                st.write("No report available for this role.")

    st.divider()

    # -------------------------------------------------------------
    # SECTION 3: SENIOR JOURNALIST FACT-CHECKING & RECONCILIATION
    # -------------------------------------------------------------
    st.subheader("⚖️ Senior Journalist Fact-Checked Report")
    st.caption("The Senior Journalist cross-examines Junior reports, resolves conflicting claims, and classifies facts.")

    st.markdown(f"## {result.senior_report.headline}")
    st.markdown(f"> **Executive Summary:** {result.senior_report.summary}")

    st.markdown("### Classified Claims & Reconciliation")
    for vc in result.senior_report.verified_claims:
        with st.container():
            col_b, col_t = st.columns([1, 4])
            with col_b:
                st.markdown(get_status_badge(vc.status))
                st.caption(f"ID: {vc.claim_id}")
            with col_t:
                st.markdown(f"**Claim:** {vc.original_claim.claim}")
                st.markdown(f"**Senior Explanation:** {vc.explanation}")
                if vc.relevant_evidence:
                    with st.expander("View Grounding Evidence", expanded=False):
                        for ev in vc.relevant_evidence:
                            st.markdown(f"- **{get_relationship_badge(ev.relationship)}** [{ev.source.title}]({ev.source.url}) ({ev.source.publisher})")
                            st.caption(f"Excerpt: \"{ev.excerpt}\"")
            st.divider()

    if result.senior_report.unresolved_questions:
        with st.expander("❓ Open Questions Remaining", expanded=False):
            for q in result.senior_report.unresolved_questions:
                st.markdown(f"- {q}")

    # -------------------------------------------------------------
    # SECTION 4: SIDE-BY-SIDE SENIOR VS JESTER COMPARISON
    # -------------------------------------------------------------
    st.subheader("🎭 Side-by-Side: Fact vs Satire")
    st.caption("Demonstrating presentation transformation: serious factual reporting contrasted with sharp satire, with underlying facts strictly preserved.")

    col_senior, col_jester = st.columns(2)

    with col_senior:
        st.markdown("### 👔 Senior Journalist Article")
        st.markdown(f"**{result.senior_report.headline}**")
        st.markdown(result.senior_report.final_article)

    with col_jester:
        st.markdown("### 🃏 Jester Satirical Adaptation")
        st.markdown(f"**{result.jester_report.humorous_headline}**")
        st.markdown(result.jester_report.humorous_article)

    # -------------------------------------------------------------
    # SECTION 5: VIDEO PRODUCTION SCRIPT & PROVENANCE
    # -------------------------------------------------------------
    if result.video_script:
        st.divider()
        st.subheader("🎬 Jester Video Script (Renderer Decoupled)")
        st.caption(
            "Factual Senior claims and Jester comedic dialogue serialized for rendering with strict claim provenance."
        )

        st.markdown(f"**Title:** {result.video_script.title}")
        st.markdown(f"**Hook:** {result.video_script.hook}")
        st.markdown(f"**Target Duration:** `{result.video_script.target_duration}s` across `{len(result.video_script.scenes)}` scenes")

        status_map = {vc.claim_id: vc.status.value for vc in result.senior_report.verified_claims}

        for idx, scene in enumerate(result.video_script.scenes, start=1):
            speaker_badge = "👔 **SENIOR**" if scene.speaker.value == "SENIOR" else "🃏 **JESTER**"
            if scene.claim_ids:
                claim_badges = [
                    f"🔗 `{cid}` — **{status_map.get(cid, 'UNKNOWN')}**"
                    for cid in scene.claim_ids
                ]
                provenance_badge = " &nbsp; | &nbsp; ".join(claim_badges)
            else:
                provenance_badge = "🎭 *Comedic Commentary*"

            with st.expander(f"Scene {idx}: [{scene.scene_id}] — {scene.speaker.value} (~{scene.target_duration}s)", expanded=True):
                col_diag, col_vis = st.columns([3, 2])
                with col_diag:
                    st.markdown(f"**Speaker:** {speaker_badge}")
                    st.markdown(f"**Dialogue:** *\"{scene.dialogue}\"*")
                    st.markdown(provenance_badge)
                with col_vis:
                    st.markdown(f"**Visual:** {scene.visual}")
                    if scene.caption:
                        st.markdown(f"**Caption:** `{scene.caption}`")
                    if scene.sound_effect:
                        st.markdown(f"**SFX:** `{scene.sound_effect}`")
    else:
        st.divider()
        st.subheader("🎬 Video Presentation Layer")
        st.caption("The core journalism pipeline has finished. Generate a video script candidate downstream from verified claims.")
        if st.button("🎬 Generate Jester Video Script"):
            candidate_script = generate_video_script(
                newsroom_result=result,
            )
            validation = validate_script_provenance(
                script=candidate_script,
                senior_report=result.senior_report,
                strict=False,
            )
            if validation.is_valid:
                result.video_script = candidate_script
                st.session_state["newsroom_result"] = result
                st.rerun()

    st.divider()

    # -------------------------------------------------------------
    # SECTION 6: HUMAN REVIEW & EXPORT
    # -------------------------------------------------------------
    st.subheader("📥 Human Review & Export")
    st.caption("Review the complete synthesized outcome or download as clean Markdown.")

    md_content = export_newsroom_result_markdown(result)

    st.download_button(
        label="📄 Download Newsroom Report (.md)",
        data=md_content,
        file_name="newsroom_editorial_report.md",
        mime="text/markdown",
        use_container_width=True,
    )
