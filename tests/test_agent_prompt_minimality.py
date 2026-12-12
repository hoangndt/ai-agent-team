"""Prompt contracts for the scope-minimality rules in the role files under .ai/agents.

The tests read the role files from disk and, for the fix-round precedence text, assemble
real fix prompts. They prove the text exists and reaches the prompts; they cannot prove a
model obeys it.

Run: python3 -m unittest discover -s tests
"""
import json
import re
import shutil
import unittest
from pathlib import Path

import test_epic_review_flow as base

ROOT = base.ROOT
AGENTS = ROOT / ".ai" / "agents"
ai_run = base.ai_run
quiet = base.quiet
EPIC = base.EPIC

MARKERS = {
    "epic_analyst": ["MVP SCOPE DISCIPLINE"],
    "epic_analysis_reviewer": ["ANALYSIS REVIEW MATERIALITY"],
    "epic_designer": ["MINIMUM VIABLE ARCHITECTURE", "ARCHITECTURAL DECISION SIGNIFICANCE"],
    "epic_reviewer": ["DESIGN REVIEW MATERIALITY"],
    "epic_planner": ["OUTCOME-FIRST STORY BREAKDOWN", "BACKLOG REDUCTION PASS",
                     "DEPENDENCY DISCIPLINE", "SCOPE PRESERVATION"],
    "epic_breakdown_reviewer": ["NECESSITY-FIRST BREAKDOWN REVIEW"],
    "architect": ["ASSUMPTION DISCIPLINE", "FILES TO TOUCH MAP", "CONTEXT PACK"],
    "architect_reviewer": ["TICKET DESIGN REVIEW SCOPE", "FILES TO TOUCH MAP CHECK", "CONTEXT PACK CHECK"],
    "developer": ["IMPLEMENTATION MINIMALITY", "FILES TO TOUCH MAP"],
    "distiller": ["ADR NECESSITY RULE"],
}
UNCHANGED_ROLES = ("arch_init",)
REVIEWERS = ("epic_analysis_reviewer", "epic_reviewer", "epic_breakdown_reviewer", "architect_reviewer")
PRODUCERS = ("epic_analyst", "epic_designer", "epic_planner", "architect")
JSON_REVIEWERS = REVIEWERS
FIVE_POINT = ("the requirement or invariant it protects", "the concrete failure scenario",
              "the impact if omitted", "the simplest acceptable mitigation",
              "why documenting the limitation or deferring is insufficient")


def role(name):
    return (AGENTS / f"{name}.md").read_text()


class MarkerTests(unittest.TestCase):
    def test_markers_present(self):
        for name, markers in MARKERS.items():
            text = role(name)
            for marker in markers:
                self.assertIn(marker, text, f"{name}: {marker}")

    def test_unchanged_roles_have_no_markers(self):
        every = [m for markers in MARKERS.values() for m in markers]
        for name in UNCHANGED_ROLES:
            text = role(name)
            for marker in every:
                self.assertNotIn(marker, text, f"{name}: {marker}")

    def test_safety_clause_in_edited_roles(self):
        for name in MARKERS:
            if name == "distiller":
                continue
            self.assertIn("mandatory security, financial", role(name).lower(), name)

    def test_no_numeric_sizing(self):
        for name in MARKERS:
            for rx in base.SIZING_NUMBER_RES:
                self.assertIsNone(rx.search(role(name)), f"{name}: {rx.pattern}")

    def test_no_count_or_length_caps(self):
        for name in MARKERS:
            low = role(name).lower()
            for phrase in ("ticket count of", "maximum number of tickets", "at most", "no more than",
                           "fewer tickets"):
                self.assertNotIn(phrase, low, f"{name}: {phrase}")


class ReviewerContractTests(unittest.TestCase):
    def test_json_contract_kept(self):
        for name in JSON_REVIEWERS:
            text = role(name)
            self.assertIn("approve|request_changes|block", text, name)
            self.assertIn("high|medium|low", text, name)
            for key in ("decision", "issues", "severity", "area", "message", "summary"):
                self.assertIn(f'"{key}"', text, f"{name}: {key}")

    def test_approve_only_without_high(self):
        for name in ("epic_analysis_reviewer", "epic_breakdown_reviewer"):
            self.assertIn("Use `approve` only when there are no high severity issues", role(name), name)
            self.assertTrue(role(name).startswith("You are Epic"), name)

    def test_breakdown_area_list_is_original_plus_necessity(self):
        text = role("epic_breakdown_reviewer")
        m = re.search(r'"area": "([^"]+)"', text)
        areas = m.group(1).split("|")
        self.assertEqual(areas, ["coverage", "ticket_size", "domain_split", "checklist", "verification",
                                 "dependency", "sequencing", "overlap", "tracker", "necessity"])

    def test_prefix_literals_shared_by_reviewers_and_producers(self):
        for literal in ("[optional]", "[deferred]"):
            for name in REVIEWERS + PRODUCERS:
                self.assertIn(literal, role(name), f"{name}: {literal}")
        self.assertIn("[scope-concern]", role("epic_breakdown_reviewer"))
        self.assertIn("[scope-concern]", role("epic_planner"))
        self.assertIn("[out-of-scope]", role("architect_reviewer"))

    def test_materiality_mapping_and_approval_principle(self):
        for name in REVIEWERS:
            low = role(name).lower()
            self.assertIn("approve when", low, name)
            self.assertIn("`[optional]`", low, name)
            self.assertIn("`[deferred]`", low, name)
            self.assertRegex(low, r"never block", name)

    def test_breakdown_origin_split(self):
        text = role("epic_breakdown_reviewer")
        self.assertIn("never a reason for `request_changes` on its own", text)
        self.assertIn("never forces `block`", text)
        self.assertIn("Planner-originated excess", text)
        self.assertIn("May cause `request_changes`", text)
        self.assertIn("Design-originated excess", text)
        self.assertIn("If unsure which origin applies, use (b)", text)
        for q in range(1, 8):
            self.assertIn(f"Q{q}:", text)
        self.assertIn("A missing optional enhancement is not a defect", text)

    def test_analysis_reviewer_scope_inflation_question(self):
        text = role("epic_analysis_reviewer")
        self.assertIn("Does the analysis introduce capabilities not justified by the original epic?", text)
        self.assertIn("Do not introduce new product requirements", text)

    def test_design_reviewer_rules(self):
        text = role("epic_reviewer")
        self.assertIn("Do not introduce new business requirements", text)
        for point in FIVE_POINT:
            self.assertIn(point, text)
        self.assertIn("scope|architecture|dependency|sequencing|risk|rollout", text)


class ProducerContractTests(unittest.TestCase):
    def test_fix_round_precedence_sentence(self):
        for name in PRODUCERS:
            text = role(name)
            self.assertIn("takes precedence over any \"address medium and low where feasible\" wording", text, name)

    def test_five_point_justification(self):
        for name in ("epic_designer", "epic_planner"):
            low = role(name).lower()
            for point in FIVE_POINT:
                self.assertIn(point, low, f"{name}: {point}")

    def test_planner_required_content(self):
        text = role("epic_planner")
        for needle in ("## Domains", "## Domain Checklist", "## Verification", "## Quality Notes",
                       "per-domain", "per-layer",
                       "one independently verifiable feature/outcome per ticket, spanning all needed domains",
                       "Decision A", "Decision B", "Scope Necessity Check",
                       "Do not optimize for ticket count",
                       "at the latest milestone and raise under QUESTIONS",
                       "`## Deferred`", "not a new artifact or workflow state",
                       "Reuse the epic's own milestones"):
            self.assertIn(needle.lower(), text.lower(), needle)
        self.assertLess(text.index("Decision A"), text.index("## 2. Tickets"))
        self.assertLess(text.index("BACKLOG REDUCTION PASS"), text.index("## 2. Tickets"))

    def test_planner_deferred_never_holds_approved_requirements(self):
        self.assertIn("an approved requirement or mandatory invariant must never be listed there", role("epic_planner"))
        self.assertIn("approved requirement or mandatory invariant", role("epic_breakdown_reviewer"))

    def test_designer_structure(self):
        text = role("epic_designer")
        self.assertLess(text.index("MINIMUM VIABLE ARCHITECTURE"), text.index("## 1. Proposed Solution"))
        for n, title in enumerate(("Proposed Solution", "Architecture / System Impact",
                                   "Modules / Components Affected", "Data / API / Integration Changes",
                                   "Rollout / Migration Strategy", "Sequencing Strategy",
                                   "Risks / Trade-offs", "Open Questions"), start=1):
            self.assertIn(f"## {n}. {title}", text)
        self.assertIn("distiller stage turns this section into ADRs", text)
        self.assertIn(".ai/epics/<EPIC>/design/epic_design.md", text)
        self.assertNotIn("For each significant decision, state the alternatives", text)

    def test_analyst_keeps_ten_sections(self):
        text = role("epic_analyst")
        titles = ("Problem Statement", "Business Goal", "Success Criteria", "Scope", "Out of Scope",
                  "Stakeholders / Affected Areas", "Cross-Domain Dependencies", "External Dependencies",
                  "Key Risks", "Assumptions / Unknowns")
        positions = []
        for n, title in enumerate(titles, start=1):
            heading = f"## {n}. {title}"
            self.assertIn(heading, text)
            positions.append(text.index(heading))
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("## 11.", text)
        for tag in ("ESSENTIAL", "GUARDRAIL", "DEFERRABLE", "confirmed", "inferred"):
            self.assertIn(tag, text)

    def test_architect_contracts(self):
        text = role("architect")
        for needle in ("task_spec.md", "design_note.md", "acceptance_criteria.md", "assumptions.md",
                       "## Domain Checklist", "## Verification", "Wrapper path"):
            self.assertIn(needle, text)
        self.assertIn("Escalate only decisions that", text)
        self.assertIn("Raise only points that meet an ASSUMPTION DISCIPLINE escalation criterion", text)

    def test_architect_files_to_touch_map(self):
        text = role("architect")
        for needle in ("## Files To Touch", "do not run an extra exploration pass", "`unverified`",
                       "a trivial ticket gets one or two lines", "files/modules to modify or create",
                       "key entry points/symbols", "existing patterns or helpers to reuse",
                       "tests to extend", "one-line reason"):
            self.assertIn(needle, text)
        self.assertLess(text.index("2. design_note.md"), text.index("`## Files To Touch` section first"))
        self.assertIn("## Files To Touch", (ROOT / ".ai" / "templates" / "design_note.md").read_text())

    def test_developer_files_to_touch_map(self):
        text = role("developer")
        for needle in ("## Files To Touch", "one batched turn", "Verify cheaply", "`unverified`",
                       "Explore outside the map only when it is wrong or incomplete",
                       "## Map Deviations", "`none (no map)`", "`none` when the map held"):
            self.assertIn(needle, text)

    def test_architect_reviewer_files_to_touch_check(self):
        text = role("architect_reviewer")
        for needle in ("## Files To Touch", "a missing map is not an issue", "[optional]",
                       "Non-trivial ticket with no map: `medium`", "contradicting `task_spec.md`",
                       "Never `high` and never a reason for `block`"):
            self.assertIn(needle, text)

    def test_developer_contracts(self):
        text = role("developer")
        for needle in ("## Verification Evidence", "## Architecture Impact", "Code comments:",
                       "git commit -m"):
            self.assertIn(needle, text)

    def test_distiller_contracts(self):
        text = role("distiller")
        self.assertEqual(text.count("ADR NECESSITY RULE"), 2)
        self.assertLess(text.index("ADR NECESSITY RULE (both modes)"), text.index("## Mode: Ticket-land"))
        for needle in ("Writing zero ADRs is valid", "Do not create one ADR per numbered design decision",
                       "`[FLAG]`", "`[PRUNE]`", "## ADR Index", "Do NOT run `git add`"):
            self.assertIn(needle, text)


class FixPromptAssemblyTests(base.EpicProject):
    PRECEDENCE = "takes precedence over any \"address medium and low where feasible\" wording"

    def request_changes(self):
        return [{"severity": "high", "area": "a", "message": "mm"}]

    def test_role_text_reaches_prompts_and_fix_prompts(self):
        self.write_analysis()
        self.write_design()
        self.write_breakdown()

        self.write_review("analysis", "request_changes", self.request_changes())
        quiet(ai_run.epic_analysis_review_complete, EPIC)
        quiet(ai_run.epic_analysis_fix_prepare, EPIC)
        prompt = ai_run.epic_analysis_fix_prompt_path(EPIC).read_text()
        self.assertIn("MVP SCOPE DISCIPLINE", prompt)
        self.assertIn(self.PRECEDENCE, prompt)

        self.write_design_review("request_changes")
        quiet(ai_run.epic_review_complete, EPIC)
        quiet(ai_run.epic_design_fix_prepare, EPIC)
        prompt = ai_run.epic_design_fix_prompt_path(EPIC).read_text()
        self.assertIn("MINIMUM VIABLE ARCHITECTURE", prompt)
        self.assertIn(self.PRECEDENCE, prompt)
        for point in FIVE_POINT:
            self.assertIn(point, prompt.lower())

        self.write_review("breakdown", "request_changes", self.request_changes())
        quiet(ai_run.epic_breakdown_review_complete, EPIC)
        quiet(ai_run.epic_breakdown_fix_prepare, EPIC)
        prompt = ai_run.epic_breakdown_fix_prompt_path(EPIC).read_text()
        self.assertIn("SCOPE PRESERVATION", prompt)
        self.assertIn(self.PRECEDENCE, prompt)
        for point in FIVE_POINT:
            self.assertIn(point, prompt.lower())

    def test_reviewer_prompts_carry_materiality_text(self):
        self.write_analysis()
        self.write_design()
        self.write_breakdown()
        quiet(ai_run.epic_analysis_review_prepare, EPIC)
        self.assertIn("ANALYSIS REVIEW MATERIALITY", ai_run.epic_analysis_review_prompt_path(EPIC).read_text())
        quiet(ai_run.epic_review_prepare, EPIC)
        self.assertIn("DESIGN REVIEW MATERIALITY", ai_run.epic_review_prompt_path(EPIC).read_text())
        quiet(ai_run.epic_breakdown_review_prepare, EPIC)
        self.assertIn("NECESSITY-FIRST BREAKDOWN REVIEW",
                      ai_run.epic_breakdown_review_prompt_path(EPIC).read_text())

    def test_architect_fix_prompt_carries_precedence(self):
        quiet(ai_run.init_ticket, "T-1", "req")
        for path in (ai_run.input_file("T-1"), ai_run.task_spec_path("T-1"), ai_run.design_note_path("T-1"),
                     ai_run.acceptance_criteria_path("T-1"), ai_run.assumptions_path("T-1")):
            self.w(path, "x")
        quiet(ai_run.architect_fix_prepare, "T-1")
        prompt = ai_run.architect_fix_prompt_path("T-1").read_text()
        self.assertIn("ASSUMPTION DISCIPLINE", prompt)
        self.assertIn(self.PRECEDENCE, prompt)


SKILL_REL = ".ai/skills/workflow/recurring_findings/SKILL.md"
SKILL_PATH = ROOT / SKILL_REL
SKILL_MAX_CHARS = 4500
SKILL_MAX_LINES = 60
REAL_CONFIG = json.loads((ROOT / ".ai" / "project_config.json").read_text())
WORKFLOW_SKILLS = REAL_CONFIG["domains"]["workflow"]["skills"]
OVERRIDE_SUBSTRINGS = ("any substantiated finding not in the previous report",
                       "the verification pass does not exempt it")
ROUND_ONE_ROLES = ("architect_reviewer", "reviewer", "qa")
BANNED_PHRASES = ("at most", "no more than", "ticket count of", "maximum number of tickets", "fewer tickets")


def skill_bullets(section):
    text = SKILL_PATH.read_text()
    body = text.split(f"## {section}\n", 1)[1]
    body = re.split(r"\n## ", body, maxsplit=1)[0]
    return [line for line in body.splitlines() if line.startswith("- ")]


def block_of(text, heading):
    """Bullet block that follows `heading` (heading line, blank line, contiguous bullets)."""
    return text.split(heading, 1)[1].split("\n\n")[1]


class RecurringFindingsTests(base.EpicProject):
    def test_skill_file_shape_and_size(self):
        text = SKILL_PATH.read_text()
        self.assertTrue(text.strip())
        self.assertLess(len(text), SKILL_MAX_CHARS)
        self.assertLess(len(text.splitlines()), SKILL_MAX_LINES)
        for heading in ("## Use this skill for", "## Goals", "## Design checks", "## Avoid"):
            self.assertIn(heading, text)

    def test_every_category_cites_a_run(self):
        bullets = skill_bullets("Design checks")
        if "## Code checks" in SKILL_PATH.read_text():
            bullets += skill_bullets("Code checks")
        self.assertGreaterEqual(len(bullets), 3)
        for bullet in bullets:
            self.assertRegex(bullet, r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+: ", bullet)

    def test_config_wiring_matches_code_checks(self):
        self.assertIn(SKILL_REL, WORKFLOW_SKILLS["architect"])
        has_code_checks = "## Code checks" in SKILL_PATH.read_text()
        self.assertEqual(SKILL_REL in WORKFLOW_SKILLS["developer"], has_code_checks)
        for other in ("reviewer", "qa"):
            self.assertNotIn(SKILL_REL, WORKFLOW_SKILLS[other])

    def project(self):
        cfg = {"project_name": "Demo", "default_domain": "workflow", "vault": {"enabled": False},
               "domains": {"workflow": {"paths": ["x/"], "skills": {
                   "architect": WORKFLOW_SKILLS["architect"], "developer": WORKFLOW_SKILLS["developer"]}}}}
        (self.tmp / ".ai" / "project_config.json").write_text(json.dumps(cfg))
        for rel in set(WORKFLOW_SKILLS["architect"] + WORKFLOW_SKILLS["developer"]):
            self.w(self.tmp / rel, (ROOT / rel).read_text())
        quiet(ai_run.init_ticket, "T-1", "req")
        for path in (ai_run.task_spec_path("T-1"), ai_run.design_note_path("T-1"),
                     ai_run.acceptance_criteria_path("T-1"), ai_run.assumptions_path("T-1")):
            self.w(path, "x")

    def test_skill_injected_verbatim_into_architect_prompts(self):
        self.project()
        skill = SKILL_PATH.read_text().strip()
        quiet(ai_run.architect_prepare, "T-1")
        prompt = ai_run.architect_prompt_path("T-1").read_text()
        self.assertIn("## Skill: recurring_findings", prompt)
        self.assertIn(skill, prompt)
        for marker in MARKERS["architect"]:
            self.assertIn(marker, prompt)
        quiet(ai_run.architect_review_prepare, "T-1")
        prompt = ai_run.architect_review_prompt_path("T-1").read_text()
        self.assertIn("## Skill: recurring_findings", prompt)
        self.assertIn(skill, prompt)
        for marker in MARKERS["architect_reviewer"] + ["ROUND-ONE COMPLETENESS"]:
            self.assertIn(marker, prompt)

    def test_skill_injected_into_developer_prompt_when_wired(self):
        self.project()
        quiet(ai_run.dev_prepare, "T-1")
        prompt = ai_run.dev_prompt_path("T-1").read_text()
        self.assertEqual(SKILL_REL in WORKFLOW_SKILLS["developer"],
                         SKILL_PATH.read_text().strip() in prompt)
        for marker in MARKERS["developer"]:
            self.assertIn(marker, prompt)


class RoundOneRuleTests(unittest.TestCase):
    def test_rule_text_present(self):
        for name in ROUND_ONE_ROLES:
            text = role(name)
            for needle in ("ROUND-ONE COMPLETENESS:", "[missed in round 1]", "low included",
                           "unchanged since round one", "true severity", "never lowers or reclassifies severity",
                           "never suppresses", "comes first") + OVERRIDE_SUBSTRINGS:
                self.assertIn(needle, text, f"{name}: {needle}")
            self.assertEqual(text.count("ROUND-ONE COMPLETENESS:"), 1, name)

    def test_resumed_reviewer_wording(self):
        for name in ("reviewer", "architect_reviewer"):
            self.assertIn("still reports new findings", role(name), name)

    def test_override_sentence_sits_inside_block(self):
        for name in ROUND_ONE_ROLES:
            block = block_of(role(name), "ROUND-ONE COMPLETENESS:")
            for needle in OVERRIDE_SUBSTRINGS + ("takes precedence over narrower wording",
                                                 "[missed in round 1]"):
                self.assertIn(needle, block, f"{name}: {needle}")

    def test_qa_rules_are_conditional_on_previous_report(self):
        block = block_of(role("qa"), "ROUND-ONE COMPLETENESS:")
        self.assertIn("When the prompt lists a previous QA report", block)
        self.assertIn("`missing_tests` or `risks`", block)

    def test_architect_reviewer_keeps_scope_classes(self):
        text = role("architect_reviewer")
        block = block_of(text, "ROUND-ONE COMPLETENESS:")
        self.assertIn("`[out-of-scope]`", block)
        self.assertIn("`[optional]` or `[deferred]`", block)
        self.assertLess(text.index("Classify findings"), text.index("ROUND-ONE COMPLETENESS:"))
        self.assertLess(text.index("ROUND-ONE COMPLETENESS:"), text.index("FILES TO TOUCH MAP CHECK:"))

    def test_no_banned_phrases(self):
        for name in ROUND_ONE_ROLES:
            low = role(name).lower()
            for phrase in BANNED_PHRASES:
                self.assertNotIn(phrase, low, f"{name}: {phrase}")

    def test_json_shapes_unchanged(self):
        self.assertIn('"decision": "approve|request_changes|block"', role("architect_reviewer"))
        self.assertIn('"decision": "approve|request_changes|block"', role("reviewer"))
        self.assertIn('"decision": "pass|fail"', role("qa"))
        for name in ("architect_reviewer", "reviewer"):
            self.assertIn('"severity": "high|medium|low"', role(name), name)
        self.assertIn('"missing_tests": []', role("qa"))
        self.assertIn('"risks": []', role("qa"))


FROZEN_RUBRIC = {
    "architect_reviewer": (
        "- approve: design sound and implementable, criteria testable and unambiguous, assumptions reasonable, no important gaps or infeasible elements",
        "- request_changes: meaningful gaps, unclear criteria, or risky assumptions, fixable within current approach",
        "- block: severe flaws, dangerous assumptions, fundamentally misaligned with requirement, or so incomplete implementation would fail",
        "TICKET DESIGN REVIEW SCOPE:",
        "- Report a broader architecture issue separately, as a `low` issue with the message prefixed `[out-of-scope]`, not as a requirement of this ticket",
        "- Do not block approval for optional refinements",
        "- Blocking defect, `high`: violates a requirement, breaks a critical invariant, or makes the ticket infeasible",
        "- Material risk, `medium`: credible risk with meaningful impact on the ticket; request mitigation unless the design already records mitigation or explicit risk acceptance",
        "- Optional improvement, `low`, message prefixed `[optional]`: never blocks",
        "- Future enhancement, `low`, message prefixed `[deferred]`: never blocks",
        "FILES TO TOUCH MAP CHECK:",
        "- Never `high` and never a reason for `block` on its own",
        "CONTEXT PACK CHECK:",
        "- Non-trivial ticket with no pack: `low`, `area` `design_note`, message prefixed `[optional]`; never `request_changes` on its own",
        "Safety: broken or missing mandatory security, financial or correctness invariants, approval gates and recovery requirements stay `high` regardless of cost.",
        "- Do not comment on code style or implementation details — this is design review, not code review",
    ),
    "reviewer": (
        "- approve: criteria satisfied, no important issues",
        "- request_changes: meaningful gaps, fixable within current approach",
        "- block: severe flaws, dangerous regressions, or fundamentally misaligned",
        "INPUT INDEPENDENCE RULE:",
        "Architecture Impact plausibility check:",
        "is a `medium` issue and means `request_changes`, because a wrong `none` skips the distill step",
        "Test evidence:",
        "- Failing tests on changed code in `test_results.md` mean `request_changes` at minimum",
        "Checklist and verification coverage:",
        "- Report uncovered items as issues; a missing high-impact item means `request_changes`",
        "Comment check (scan every file changed in the diff in full, not only the added lines, so pre-existing comments in touched files are covered):",
        "- Any such issue means decision must be `request_changes`, even if everything else is clean",
        "- Only comments are in scope: never request behavior changes because of this check",
    ),
    "qa": (
        "- pass: important scenarios covered, no major gap or release blocker",
        "- fail: important scenarios missing, validation/permissions/data integrity/regression risks remain",
        "INPUT INDEPENDENCE RULE:",
        "Architecture Impact plausibility check:",
        "Test evidence:",
        "- Failing tests on changed code in `test_results.md` mean `fail`",
        "Checklist and verification coverage:",
        "- List uncovered items under `missing_tests` or `risks`; important uncovered items mean `fail`",
        "Focus areas:",
        "- Regression risk to nearby features",
    ),
    "epic_planner": (
        "OUTCOME-FIRST STORY BREAKDOWN", "BACKLOG REDUCTION PASS", "DEPENDENCY DISCIPLINE", "SCOPE PRESERVATION",
        "Remove, merge or defer tickets that fail all of these. Do not optimize for ticket count; optimize for the shortest dependency path to the first meaningful business outcome.",
        "## 2. Tickets (IMPORTANT)",
        "Sizing is qualitative. Do not estimate durations and do not target a ticket count",
        "Ticket filename format:",
        "# 📄 Ticket format",
        "A review-driven scope addition needs (1) the requirement or invariant it protects",
        "This takes precedence over any \"address medium and low where feasible\" wording in the task instruction",
    ),
    "epic_breakdown_reviewer": (
        "## NECESSITY-FIRST BREAKDOWN REVIEW",
        "Approve when the breakdown is sufficient to safely generate tickets, not when every conceivable improvement is incorporated.",
        "- Blocking defect, `high`: violates requirements, breaks a critical invariant, or makes the milestone infeasible",
        "- Material risk, `medium`: credible risk with meaningful impact on the current milestone; request mitigation unless the backlog already records it",
        "- Optional improvement, `low`, message prefixed `[optional]`: never blocks",
        "- Future enhancement, `low`, message prefixed `[deferred]`: never blocks",
        "## What to produce",
        "- Acceptance Criteria describe end-to-end behavior and are testable",
        "## Rules",
        "- Use `approve` only when there are no high severity issues",
        "- Q1: What is the earliest meaningful business demonstration?",
        "- Q7: Are all mandatory requirements still covered by the appropriate milestone?",
        "- If unsure which origin applies, use (b)",
        "## Success criteria",
        '"area": "coverage|ticket_size|domain_split|checklist|verification|dependency|sequencing|overlap|tracker|necessity"',
    ),
}


class RubricPreservedTests(unittest.TestCase):
    def test_frozen_rubric_lines_still_present(self):
        for name, lines in FROZEN_RUBRIC.items():
            text = role(name)
            for line in lines:
                self.assertIn(line, text, f"{name}: {line}")


class SpecCriteriaTests(unittest.TestCase):
    CRITERIA = ("testable", "failure or rejection case", "## Out of Scope", "`TBD`", "`to be decided`",
                "`architect decides`", "Implementation-level choices", "QUESTIONS",
                "## Verification", "expected observable result")

    def test_planner_block(self):
        text = role("epic_planner")
        self.assertIn("TICKET SPECIFICATION CRITERIA:", text)
        block = text.split("TICKET SPECIFICATION CRITERIA:", 1)[1].split("Ticket filename format:", 1)[0]
        for needle in self.CRITERIA:
            self.assertIn(needle, block, needle)
        self.assertLess(text.index("BACKLOG REDUCTION PASS"), text.index("TICKET SPECIFICATION CRITERIA:"))
        self.assertGreater(text.index("TICKET SPECIFICATION CRITERIA:"), text.index("## 2. Tickets"))
        self.assertLess(text.index("TICKET SPECIFICATION CRITERIA:"), text.index("# 📄 Ticket format"))

    def test_breakdown_reviewer_block(self):
        text = role("epic_breakdown_reviewer")
        self.assertIn("TICKET SPECIFICATION CHECK:", text)
        block = text.split("TICKET SPECIFICATION CHECK:", 1)[1].split("## What to produce", 1)[0]
        for needle in self.CRITERIA + ("`medium`", "ticket ID", "criterion number", "never needs `block`",
                                       "`verification` for criteria 1 and 4", "`coverage` for criteria 2 and 3"):
            self.assertIn(needle, block, needle)
        self.assertLess(text.index("Tie each `high` or `medium` finding"), text.index("TICKET SPECIFICATION CHECK:"))
        self.assertEqual(re.search(r'"area": "([^"]+)"', text).group(1).count("|"), 9)

    def test_no_banned_phrases(self):
        for name in ("epic_planner", "epic_breakdown_reviewer"):
            low = role(name).lower()
            for phrase in BANNED_PHRASES:
                self.assertNotIn(phrase, low, f"{name}: {phrase}")


if __name__ == "__main__":
    unittest.main()
