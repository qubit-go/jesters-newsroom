"""Continuity and Dependency Graph Validator for Phase 6C StoryVisualPlan.

Validates:
- Story and Scene integrity (uniqueness of IDs, non-empty metadata).
- Character continuity across scenes (same canonical version, prohibited changes).
- Scope integrity (real-world entities cannot be REUSABLE).
- Dependency graph DAG integrity and cycle detection.
- Emits structured VisualPlanValidationResult with ERROR, WARNING, and INFO issues.
"""
from video.visuals.character import get_canonical_character
from video.visuals.models import AssetScope
from video.visuals.planner_models import (
    StoryVisualPlan,
    ValidationSeverity,
    VisualPlanValidationIssue,
    VisualPlanValidationResult,
)


def validate_story_visual_plan(plan: StoryVisualPlan) -> VisualPlanValidationResult:
    """Validate a StoryVisualPlan against continuity, character, and dependency constraints."""
    errors: list[VisualPlanValidationIssue] = []
    warnings: list[VisualPlanValidationIssue] = []
    infos: list[VisualPlanValidationIssue] = []

    # 1. Story and Scene Integrity
    if not plan.story_id or not plan.story_id.strip():
        errors.append(
            VisualPlanValidationIssue(
                code="ERR_MISSING_STORY_ID",
                severity=ValidationSeverity.ERROR,
                message="StoryVisualPlan must have a non-empty story_id.",
            )
        )

    seen_scene_ids: set[str] = set()
    seen_req_ids: set[str] = set()

    for scene in plan.scenes:
        if scene.scene_id in seen_scene_ids:
            errors.append(
                VisualPlanValidationIssue(
                    code="ERR_DUPLICATE_SCENE_ID",
                    severity=ValidationSeverity.ERROR,
                    message=f"Duplicate scene_id '{scene.scene_id}' detected in plan.",
                )
            )
        seen_scene_ids.add(scene.scene_id)

        for req in scene.requirements:
            if req.requirement_id in seen_req_ids:
                errors.append(
                    VisualPlanValidationIssue(
                        code="ERR_DUPLICATE_REQ_ID",
                        severity=ValidationSeverity.ERROR,
                        requirement_id=req.requirement_id,
                        message=f"Duplicate requirement_id '{req.requirement_id}' detected.",
                    )
                )
            seen_req_ids.add(req.requirement_id)

    # 2. Character Continuity and Canonical Version Stability
    char_versions_per_scene: dict[str, list[tuple[str, str]]] = {}
    continuity_overrides = set()
    for s in plan.scenes:
        for note in s.visual_continuity_notes:
            continuity_overrides.add(note.strip().lower())

    for scene in plan.scenes:
        for req in scene.requirements:
            if req.character_id:
                version = req.target_version or plan.canonical_versions.get(req.character_id, "v1")
                char_versions_per_scene.setdefault(req.character_id, []).append((scene.scene_id, version))

                # Check canonical character existence
                char = get_canonical_character(req.character_id)
                if not char:
                    warnings.append(
                        VisualPlanValidationIssue(
                            code="WARN_UNKNOWN_CHARACTER",
                            severity=ValidationSeverity.WARNING,
                            requirement_id=req.requirement_id,
                            message=f"Character '{req.character_id}' is not in canonical registry.",
                        )
                    )

    # Detect version flips across scenes
    for char_id, scene_versions in char_versions_per_scene.items():
        distinct_versions = {v for _, v in scene_versions}
        if len(distinct_versions) > 1:
            override_key = f"override_version_{char_id}".lower()
            if not any(override_key in note for note in continuity_overrides):
                first_scene, first_v = scene_versions[0]
                for sc_id, v in scene_versions:
                    if v != first_v:
                        errors.append(
                            VisualPlanValidationIssue(
                                code="ERR_CHAR_VERSION_MISMATCH",
                                severity=ValidationSeverity.ERROR,
                                message=(
                                    f"Character '{char_id}' changes canonical version from '{first_v}' "
                                    f"in {first_scene} to '{v}' in {sc_id} without explicit continuity override."
                                ),
                            )
                        )
                        break

    # 3. Scope and Real-World Entity Integrity
    for req in plan.requirements:
        if req.entity_id and req.scope == AssetScope.REUSABLE:
            errors.append(
                VisualPlanValidationIssue(
                    code="ERR_ENTITY_SCOPE_POLLUTION",
                    severity=ValidationSeverity.ERROR,
                    requirement_id=req.requirement_id,
                    message=(
                        f"Requirement '{req.requirement_id}' references real-world entity '{req.entity_id}' "
                        "but is marked as REUSABLE. Topical entities must be STORY_SPECIFIC."
                    ),
                )
            )

    # 4. Dependency Graph & Cycle Detection
    graph: dict[str, list[str]] = {}
    all_known_ids = set(seen_req_ids)
    # Foundation known asset prefixes/IDs
    foundation_prefixes = ("JESTER_001", "SENIOR_001", "ENV_", "PROP_", "CARD_", "MARKER_")

    for req in plan.requirements:
        graph[req.requirement_id] = list(req.dependencies)

    # Cycle Detection (DFS)
    visited: dict[str, int] = {}  # 0: unvisited, 1: visiting, 2: visited

    def has_cycle(node: str) -> bool:
        visited[node] = 1
        for neighbor in graph.get(node, []):
            if neighbor in graph:
                state = visited.get(neighbor, 0)
                if state == 1:
                    return True
                if state == 0 and has_cycle(neighbor):
                    return True
        visited[node] = 2
        return False

    for node in graph:
        if visited.get(node, 0) == 0:
            if has_cycle(node):
                errors.append(
                    VisualPlanValidationIssue(
                        code="ERR_CIRCULAR_DEPENDENCY",
                        severity=ValidationSeverity.ERROR,
                        requirement_id=node,
                        message=f"Circular dependency detected involving requirement '{node}'.",
                    )
                )
                break

    # Check for unresolvable dependencies
    for req in plan.requirements:
        for dep in req.dependencies:
            is_internal = dep in all_known_ids
            is_foundation = any(dep.startswith(p) for p in foundation_prefixes)
            if not is_internal and not is_foundation:
                warnings.append(
                    VisualPlanValidationIssue(
                        code="WARN_UNRESOLVED_DEPENDENCY",
                        severity=ValidationSeverity.WARNING,
                        requirement_id=req.requirement_id,
                        message=f"Requirement '{req.requirement_id}' depends on unresolvable reference '{dep}'.",
                    )
                )

    valid = len(errors) == 0
    return VisualPlanValidationResult(
        valid=valid,
        errors=errors,
        warnings=warnings,
        infos=infos,
    )
