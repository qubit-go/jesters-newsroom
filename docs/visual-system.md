# Visual System & Design Vocabulary: Jester's News

This document establishes the visual design system, vocabulary, and architectural contracts for **Jester's News**.
It defines what the video should look like and what visual information downstream components need, without implementing asset generation, asset preparation, or FFmpeg rendering.

---

## 1. Architectural Boundaries & Pipeline Flow

The video generation architecture enforces strict separation of concerns across components:

```
Newsroom (What is factually supported?)
    |
    v
SeniorReport
    |
    v
Jester (How should those facts be presented humorously?)
    |
    v
JesterVideoScript (7 Beats, canonical dialogue, claim_ids provenance)
    |
    +-----------------------------------+-----------------------------------+
    |                                   |                                   |
    v (Audio Layer)                     v (Visual Layer - Phase 6)          v (Timing Layer)
AudioManifest                       VisualPlan                          Audio-Measured Timing
(verbatim speech -> WAVs)           (declarative: what to show)         apply_audio_durations()
    |                                   |                                   |
    +-----------------------------------+-----------------------------------+
                                        |
                                        v
                              Phase 7: FFmpeg Renderer
                            (deterministic composite -> MP4)
```

### Core Invariants:
1. **Newsroom**: Determines what is factually true.
2. **Jester**: Determines how to present it.
3. **Audio Layer**: Synthesizes canonical dialogue verbatim into audio assets.
4. **Visual Layer**: Declaratively describes what should appear on screen.
   - It does **not** modify factual content.
   - It does **not** rewrite or mutate dialogue.
   - It does **not** decide or infer epistemic status (epistemic markers are passed through from the newsroom).
5. **Renderer (Phase 7)**: Compiles explicit visual and audio assets into an MP4 video.
   - Makes **zero** editorial decisions.

---

## 2. Visual Direction & Identity

Jester's News has a distinct, original visual identity:
- **Style**: Minimalist 2D cartoon, flat shapes, bold readable outlines.
- **Palette**: Limited, punchy editorial color palette (newsprint off-white, deep ink black, newsprint red, accent amber, cool verification cyan).
- **Proportions**: Deliberately simple character construction, slightly absurd proportions, exaggerated facial expressions.
- **Tone**: A ridiculous cartoon newspaper that takes facts seriously while taking itself very unseriously.
- **Medium**: Tailored for short-form vertical (9:16) video; readable on mobile phone screens.
- **Animation Philosophy**: Favoring **simplicity > consistency > recognizability > animation complexity**. Assets are reusable static primitives (characters, backgrounds, props, cards) composed with camera motion (zoom, pan) in FFmpeg.

*Note on originality: The project establishes an original identity for Jester's News. It does not copy or reproduce copyrighted characters, artwork, costumes, logos, or compositions from existing cartoon shows.*

---

## 3. Visual Vocabulary

### A. Characters

#### Jester (The Satirical Provocateur)
The primary recurring character embodying comedic skepticism:
- **Silhouette**: Lean, angular silhouette wearing an iconic simplified two-pointed jester cap (bell accents).
- **Face & Eyes**: Wide, expressive, highly cartoonish eyes with bold pupil shifts; rubbery, exaggerated mouth.
- **Outfit**: Simple color-blocked vest/tunic with clean geometric trim.
- **Initial Expression Variants**:
  - `NEUTRAL`: Default smugly curious stance.
  - `CONFUSED`: Asymmetrical brow, tilted head, squiggly mouth.
  - `SHOCKED`: Huge wide eyes, dropped jaw, bells bouncing.
  - `SMUG`: Half-lidded knowing smirk, raised eyebrow.
  - `ANGRY`: Tilted furrowed brows, sharp jagged mouth.
  - `EXCITED`: Wide beaming grin, star-burst eyes, energetic posture.
  - `THINKING`: Hand to chin, eyes rolled upward, contemplative smirk.
  - `DEADPAN`: Flat straight-line mouth, unblinking neutral stare.

#### Senior (The Factual Anchor)
Contrasts directly with Jester as calm, grounded, authoritative broadcast journalist:
- **Silhouette**: Boxy, upright, structured broadcast suit and tie; neat parted hair.
- **Face & Eyes**: Straight rectangular spectacles, measured, symmetrical facial features.
- **Initial Expression Variants**:
  - `NEUTRAL`: Composed broadcast anchor expression.
  - `EXPLAINING`: Open hands gesture, articulate mouth, authoritative eye contact.
  - `SKEPTICAL`: One eyebrow arched above glasses rim, pressed lips.
  - `CONCERNED`: Furrowed brow, adjusted spectacles, serious posture.

### B. Background Vocabulary
Reusable generic environmental backdrops:
1. `NEWSROOM`: Broadcast news desk with world map or monitor graphic.
2. `PARLIAMENT`: Classical pillared legislative hall or parliamentary chamber.
3. `CITY`: Stylized urban skyline with geometric high-rises.
4. `STREET`: Pavement perspective with newsstand or traffic silhouettes.
5. `COURTROOM`: Wood-paneled legal bench or witness stand.
6. `BANK_FINANCE`: Vault doors, ticker tape banner, or economic charts.
7. `OFFICE`: Filing cabinets, office desk, cork bulletin board.
8. `ARCHIVAL`: Dusty library shelves, stacked dossiers, microfilm reader.
9. `ABSTRACT`: Dynamic halftone dot pattern, sunburst, or geometric motion grid.
10. `NEUTRAL`: Minimalist flat color wash with subtle newsprint paper texture.

### C. Prop Vocabulary
Reusable graphic primitives for scene storytelling:
1. `NEWSPAPER`: Broadsheet folded paper with headline text.
2. `DOCUMENT`: Official paper with seal, stamp, or legal header.
3. `EVIDENCE_FOLDER`: Manila dossier folder stamped with verification badges.
4. `MICROPHONE`: Vintage broadcast reporter microphone.
5. `LAPTOP`: Sleek flat-vector open notebook computer.
6. `PHONE`: Vertical smartphone screen showing feed or notification.
7. `MONEY`: Green/rupee bills, floating coins, or money sacks.
8. `CHART`: Bar graph or line chart indicating trend lines.
9. `TIMELINE`: Horizontal or vertical axis with date nodes.
10. `THOUGHT_BUBBLE`: Cloud-shaped bubble displaying conceptual icons.
11. `SPEECH_BUBBLE`: Sharp dialogue bubble emphasizing dialogue exclamation.

### D. Epistemic / Fact-Lab Visual Vocabulary
Visual indicators representing upstream newsroom verification states:
- **`VERIFIED`**: Crisp green/cyan seal or shield stamped with checkmark.
- **`PROBABLE`**: Amber balance scale or confidence meter.
- **`DISPUTED`**: Contrasting split arrows or yellow warning hexagon.
- **`UNSUPPORTED`**: Red hexagonal stamp reading "UNSUPPORTED" / slashed circle.

> **CRITICAL INVARIANT**: The visual layer never determines or infers epistemic status. It strictly passes through the upstream `ClaimVerificationStatus` supplied by the newsroom report. If `epistemic_marker` is `None`, it signifies no marker was requested, **never** an assumed `VERIFIED`.

### E. Newspaper Card Vocabulary
Components reflecting the "ridiculous cartoon newspaper" motif:
1. `MASTHEAD`: "JESTER'S NEWS" newspaper banner with date and edition details.
2. `HEADLINE`: Bold high-impact lead headline text block.
3. `SUBHEADLINE`: Clarifying editorial subhead.
4. `ARTICLE_CARD`: Newspaper column container framing scene text.
5. `SOURCE_CARD`: Verified citation badge citing publication and URL.
6. `BREAKING_NEWS_CARD`: Red high-priority ticker tape card.
7. `FACT_CARD`: Clean dossier card displaying verified factual points.
8. `CORRECTION_CARD`: Formal retraction / debunking newspaper block.
9. `DISPUTED_CARD`: Dueling-column card highlighting conflicting claims.
10. `BOTTOM_LINE_CARD`: Executive takeaway card framing final conclusions.

---

## 4. Seven-Beat Visual Grammar

Default visual conventions mapped to the canonical `VideoBeat` narrative sequence:

| Beat | Speaker | Default Visual Vocabulary | Editorial & Motion Purpose |
| :--- | :--- | :--- | :--- |
| **HOOK** (~5s) | `JESTER` | `NEWSPAPER`, `HEADLINE`, `JESTER` (shocked/excited), dramatic graphic | High-energy cold open. Camera: `slow_zoom_in` or graphic reveal. |
| **LEAD_FACT** (~10s) | `SENIOR` | `SENIOR` (explaining), `NEWSROOM`, `DOCUMENT`, `SOURCE_CARD` | Factual grounding. Camera: `static` or subtle `slow_zoom_in`. |
| **REACTION** (~10s) | `JESTER` | `JESTER` (smug/confused/shocked), `NEUTRAL` backdrop, `PROP` | Comedic physical reaction. Camera: `pan_left` or `static`. |
| **CONTEXT_DISPUTE** (~10s) | `SENIOR` | `DOCUMENT`, `TIMELINE`, `FACT_CARD`, `EPISTEMIC_MARKER` | Factual context or genuine dispute (never fabricated). Camera: `static` or `slow_zoom_out`. |
| **INTERPRETATION** (~10s) | `JESTER` | `JESTER` (thinking/deadpan), `THOUGHT_BUBBLE`, `ABSTRACT` | Satirical breakdown of implications. Camera: `slow_zoom_in`. |
| **TAKEAWAY** (~10s) | `SENIOR` | `SENIOR` (neutral), `BOTTOM_LINE_CARD`, `VERIFIED_MARKER` | Core conclusion and open questions. Camera: `static`. |
| **PUNCHLINE** (~5s) | `JESTER` | `JESTER` (excited/smug), visual gag, `SPEECH_BUBBLE`, `MASTHEAD` | Final comedic punchline and sign-off. Camera: `slow_zoom_out`. |

*Note: These are standard defaults; they are not rigid constraints. Narrative identity belongs strictly to `VideoBeat` and `JesterVideoScript`.*

---

## 5. Visual Layer Data Contracts

The visual system is formalized in `src/video/visuals/models.py`:

```python
class VisualAssetType(str, Enum):
    CHARACTER = "character"
    BACKGROUND = "background"
    PROP = "prop"
    CARD = "card"
    MARKER = "marker"

class VisualMotion(str, Enum):
    STATIC = "static"
    SLOW_ZOOM_IN = "slow_zoom_in"
    SLOW_ZOOM_OUT = "slow_zoom_out"
    PAN_LEFT = "pan_left"
    PAN_RIGHT = "pan_right"

class VisualAsset(BaseModel):
    asset_id: str
    asset_path: Path
    asset_type: VisualAssetType

class VisualPlan(BaseModel):
    scene_id: str
    assets: list[VisualAsset] = Field(default_factory=list)
    primary_asset: str | None = None
    motion: VisualMotion = VisualMotion.STATIC
    caption: str | None = None
    epistemic_marker: ClaimVerificationStatus | None = None

class AssetManifest(BaseModel):
    assets: list[VisualAsset] = Field(default_factory=list)
```

---

## 6. Phase 6B: Visual Asset Library Architecture & Guarantees

### Immutability & Version Semantics
Approved visual assets in the production library are strictly immutable:
```
APPROVED ASSET
     │
     ├── correction ──→ NEW VERSION (e.g. v1 -> v2)
     ├── modification ─→ NEW ASSET (e.g. new asset_id)
     └── promotion ────→ NEW REUSABLE ASSET (lineage preserved)
```
- **Frozen Records**: `VisualAsset` instances cannot be mutated in place (`frozen=True`).
- **Immutable Versions**: An asset version is a permanently approved artifact. Candidate regenerations are attempts (`{request_id}_cand_{attempt}_{idx}`), not versions. Changing visual content creates a new version/asset rather than overwriting existing versions, guaranteeing historical reproducibility of published videos.

### Foundation Seeding: Visual Vocabulary vs. Story-Specific Assets
- **Vocabulary-Level Seeding**: `seed_foundation_assets()` seeds only generic visual primitives:
  - Canonical master references (`JESTER_001_REF_MASTER`, `SENIOR_001_REF_MASTER`)
  - Generic expression primitives (`smug`, `outraged`, `deadpan`, `skeptical`)
  - Generic environments (`ENV_NEWSROOM_001`, `ENV_STREET_001`)
  - Generic props (`PROP_MICROPHONE_001`, `PROP_NEWSPAPER_001`)
  - Standard cards and markers (`CARD_LOWER_THIRD_001`, `MARKER_VERIFIED_001`)
- **No Story Anticipation**: Foundation seeding must **never** attempt to anticipate episodic story requirements (e.g. specific politicians, event-specific scandals, burning buildings). Story-specific assets belong strictly downstream in Phase 6C via explicit `AssetRequest`.

### Tripartite Resolution Semantics
`VisualAssetLibrary.resolve(requirement)` enforces explicit tripartite contract states:
- **`FOUND`**: The requested asset exists and is approved, AND all requested dependencies exist and are approved.
- **`PARTIAL`**: The requested asset itself exists and is approved, BUT one or more requested dependencies are missing or unapproved.
- **`NOT_FOUND`**: The requested asset itself does not exist in the approved library index.

---

## 7. Phase 6C: Story-Driven Visual Requirement Planning

Phase 6C translates a finalized story, script, and scene plan into a deterministic `StoryVisualPlan` and `AssetRequirement` dependency graph.

### Architectural Principle
Phase 6C decides **what visual assets the story needs**. Phase 6B decides **whether those assets already exist in the approved library and manages their generation/approval lifecycle**.

```
Narrative Intent (Story / Scene)
          ↓
[VisualPlanningPolicy + Declarative Templates]
          ↓
VisualRequirementPlanner (Pure Planning)
          ↓
StoryVisualPlan (Structured Graph)
          ↓
validate_story_visual_plan() (VisualPlanValidationResult)
          ↓
to_asset_requirement() (Bridge)
          ↓
VisualPlanningService.plan_and_resolve()
          ↓
VisualAssetLibrary.resolve()
    ├── FOUND      → Reuse approved AssetReference
    ├── PARTIAL    → Report missing dependencies
    └── NOT_FOUND  → Report unresolved requirements
          ↓
[Explicit Orchestration Decision]
          ↓
VisualPlanningService.create_missing_requests()
          ↓
Phase 6B AssetRequest → HITL Review
```

### Key Guarantees
1. **Pure Planning Decoupled from Library**: `VisualRequirementPlanner` is completely unaware of `VisualAssetLibrary`.
2. **Safety Barrier**: `plan_and_resolve()` strictly executes **PLAN $\to$ RESOLVE $\to$ REPORT**. It never creates `AssetRequest`s automatically. Creating requests requires explicit invocation of `create_missing_requests()`.
3. **Planning Story ID vs. Scope**: `VisualRequirement.planning_story_id` captures which story planned the requirement. When converted via `to_asset_requirement()`, `scope == REUSABLE` sets `story_id = None`, while `scope == STORY_SPECIFIC` sets `story_id = planning_story_id`.
4. **Policy & Rule Layer**: Extraction rules are declarative `VisualPlanningPolicy` objects (speaker mappings, keyword prop mappings, beat card mappings, visual templates) rather than hardcoded core logic.
5. **No Creative Hallucination**: The planner extracts *minimum sufficient visual requirements*, never inventing extraneous elements (crowds, flags, buildings) unless explicitly specified in story text or templates.
6. **Character Continuity**: Canonical characters (`JESTER_001`, `SENIOR_001`) preserve version stability (`v1`) across all scenes. Alterations to locked attributes fail deterministic validation.
7. **Topical Entity Isolation**: Real-world entities are scoped as `STORY_SPECIFIC`, never canonical fictional characters.
8. **Asset Deduplication vs. Narrative Occurrence Invariant**:
   Asset deduplication operates strictly at the asset dependency resolution layer (`StoryVisualPlan.requirements`), **never** at the narrative scene occurrence layer (`SceneVisualPlan.requirements`).
   If Scene 1, Scene 4, and Scene 7 all take place in the newsroom:
   - Each individual `SceneVisualPlan` retains its own requirement documenting that the scene requires `ENV_NEWSROOM_001`. This ensures downstream video composition (Phase 7) has full scene-by-scene context.
   - The story-level dependency graph deduplicates the underlying asset:
     ```
                       ENV_NEWSROOM_001
                       /       |       \
                   Scene 1  Scene 4  Scene 7
     ```
     This allows `VisualAssetLibrary.resolve()` to resolve `ENV_NEWSROOM_001` once without redundant queries or requests.

---

## 8. What Is Intentionally Deferred

Phases 6A, 6B, and 6C establish the complete visual contract, canonical character system, production asset library, and story visual planning engine. The following remains deferred:
- **Phase 7 (FFmpeg Rendering)**:
  - FFmpeg filter graphs, composition of visual plans and audio tracks, pan/zoom motion rendering, transitions, and final MP4 export.
