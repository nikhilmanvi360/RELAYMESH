"""Default role-slot/rubric templates and task-scoped source card helpers (no demo data)."""

from __future__ import annotations

from typing import Any

DEFAULT_SLOTS: list[dict[str, Any]] = [
    {
        "slot": "researcher",
        "label": "Researcher",
        "required_capabilities": ["evidence_retrieval"],
        "preferred_capabilities": ["source_normalization", "quote_extraction"],
        "required_actions": ["fixture:read_cards", "artifact:write_evidence_packet"],
        "forbidden_actions": ["network:http", "shell:exec", "fs:arbitrary_write"],
    },
    {
        "slot": "analyst",
        "label": "Auditor",
        "required_capabilities": ["claim_verification"],
        "preferred_capabilities": ["counterpoint_analysis", "unsupported_claim_detection"],
        "required_actions": ["artifact:read_evidence_packet", "artifact:write_audit_report"],
        "forbidden_actions": ["network:http", "shell:exec", "fs:arbitrary_write"],
    },
    {
        "slot": "editor",
        "label": "Composer",
        "required_capabilities": ["brief_synthesis"],
        "preferred_capabilities": ["rubric_self_check", "recommendation_drafting"],
        "required_actions": ["artifact:read_audit_report", "artifact:write_final_brief"],
        "forbidden_actions": ["network:http", "shell:exec", "fs:arbitrary_write"],
    },
]

DEFAULT_RUBRIC: list[dict[str, Any]] = [
    {
        "id": "R1_ALL_PROPOSALS",
        "title": "Cover all target proposals/options",
        "description": "Every proposal declared in the task is addressed in the final brief.",
    },
    {
        "id": "R2_VALID_CITATIONS",
        "title": "Valid source citations",
        "description": "Every factual claim cites a card ID supplied with the task.",
    },
    {
        "id": "R3_COUNTERPOINTS",
        "title": "Counterpoints included",
        "description": "Each proposal includes at least one source-backed opposing point.",
    },
    {
        "id": "R4_UNSUPPORTED_LABELED",
        "title": "Unsupported claims labeled",
        "description": "Unverified claims supplied with the task are explicitly labeled unsupported.",
    },
    {
        "id": "R5_RECOMMENDATION_UNCERTAINTY",
        "title": "Recommendation & uncertainty",
        "description": "Ends with a single recommendation and explicit uncertainty statement.",
    },
]


def get_default_task_template() -> dict[str, Any]:
    return {
        "title": "",
        "objective": "",
        "desired_output": "Structured evidence-grounded brief with citations, counterpoints, unsupported claims, recommendation, and uncertainty.",
        "data_boundary": "sandboxed-task-inputs",
        "max_budget_calls": 26,
        "required_slots": DEFAULT_SLOTS,
        "rubric": DEFAULT_RUBRIC,
        "cards": [],
        "proposals": [],
    }


CASE_STUDIES: list[dict[str, Any]] = [
    {
        "id": "bay-harbor-cold-case",
        "label": "Bay Harbor Cold Case",
        "tag": "Mystery",
        "summary": "A wholly fictional cold case. Compare three possible leads against supplied records; no internet or real personal data.",
        "title": "Bay Harbor: The Cold Case Files",
        "objective": "Review only the supplied fictional case files. Build a timeline for the three victims, compare the three leads against supporting and opposing evidence, flag unverified claims, and recommend which lead warrants further review. Do not assert guilt or seek outside records. Cite card IDs and state uncertainty.",
        "data_boundary": "sandboxed-task-inputs",
        "max_budget_calls": 26,
        "proposals": [
            {"id": "lead-rowan", "name": "Lead A: Rowan Vale, records clerk"},
            {"id": "lead-morgan", "name": "Lead B: Morgan Pike, night attendant"},
            {"id": "lead-ellis", "name": "Lead C: Ellis Reed, ferry dispatcher"},
        ],
        "cards": [
            {"card_id": "BH-01", "proposal_id": "general", "title": "Harbor Gazette · June 4", "source": "Fictional news archive", "stance": "neutral", "quote": "In the fictional year 2014, victim Lena Marr was last seen at the harbor arts hall on June 2. Her disappearance was reported June 3."},
            {"card_id": "BH-02", "proposal_id": "general", "title": "Evening Ledger · July 19", "source": "Fictional news archive", "stance": "neutral", "quote": "Victim Tomas Bell was reported missing July 17 after a public concert. The article gives July 18 as the date the investigation began."},
            {"card_id": "BH-03", "proposal_id": "general", "title": "Harbor Gazette · August 12", "source": "Fictional news archive", "stance": "neutral", "quote": "Victim Ada North was reported missing August 10. A later correction says the last confirmed public sighting was August 9."},
            {"card_id": "BH-04", "proposal_id": "lead-rowan", "title": "Visitor register summary", "source": "Fictional police case file", "stance": "supporting", "quote": "Rowan Vale's name appears in the arts hall visitor register on June 2. The register does not establish when Rowan left."},
            {"card_id": "BH-05", "proposal_id": "lead-rowan", "title": "Staff meeting minutes", "source": "Fictional municipal archive", "stance": "opposing", "quote": "A signed attendance sheet places Rowan at a staff meeting elsewhere during the confirmed July 17 sighting of Tomas. The sheet has not been independently verified."},
            {"card_id": "BH-06", "proposal_id": "lead-rowan", "title": "Redacted clinical summary", "source": "Fictional medical record extract", "stance": "unsupported", "quote": "An anonymous note alleges an alias appeared in a veterinary sedative record. The redacted clinical summary contains no verified link between the alias and Rowan.", "notes": "Unverified allegation; do not infer identity from medical information."},
            {"card_id": "BH-07", "proposal_id": "lead-morgan", "title": "Shift roster summary", "source": "Fictional police case file", "stance": "supporting", "quote": "Morgan Pike was rostered at the arts hall on June 2 and at the concert venue on July 17. A roster is not proof of presence."},
            {"card_id": "BH-08", "proposal_id": "lead-morgan", "title": "Independent shift correction", "source": "Fictional employer record", "stance": "opposing", "quote": "A corrected roster shows Morgan traded the July 17 shift. The correction is dated July 20 and requires confirmation."},
            {"card_id": "BH-09", "proposal_id": "lead-morgan", "title": "Redacted laboratory summary", "source": "Fictional police lab report", "stance": "neutral", "quote": "Blood evidence from multiple scenes was recorded as inconclusive for identifying any of the three leads. The summary does not establish a match."},
            {"card_id": "BH-10", "proposal_id": "lead-ellis", "title": "Ferry dispatch log", "source": "Fictional police case file", "stance": "supporting", "quote": "Ellis Reed signed a dispatch entry near the harbor on August 9. The entry establishes a work assignment, not contact with Ada North."},
            {"card_id": "BH-11", "proposal_id": "lead-ellis", "title": "Travel record summary", "source": "Fictional case supplement", "stance": "opposing", "quote": "A staff travel record places Ellis on an out-of-district training trip on June 2. Its date is consistent with a training attendance sheet."},
            {"card_id": "BH-12", "proposal_id": "general", "title": "Case review correction", "source": "Fictional police case supplement", "stance": "neutral", "quote": "The initial report described the August sighting as August 10. The corrected witness statement gives August 9; the report date and sighting date must be kept separate."},
        ],
    },
    {
        "id": "college-laptop",
        "label": "Choose a College Laptop",
        "tag": "Beginner",
        "summary": "Compare two laptops using price, battery life and student needs.",
        "title": "Choose a Laptop for College",
        "objective": "Compare Laptop A and Laptop B for a student with a ₹50,000 budget. Use the supplied records, explain the trade-offs, flag unverified claims and recommend one option with uncertainty.",
        "data_boundary": "sandboxed-task-inputs",
        "max_budget_calls": 26,
        "proposals": [
            {"id": "laptop-a", "name": "Laptop A"},
            {"id": "laptop-b", "name": "Laptop B"},
        ],
        "cards": [
            {"card_id": "LAP-01", "proposal_id": "laptop-a", "title": "Price list", "source": "Fictional shop quote", "stance": "supporting", "quote": "Laptop A costs ₹42,000, leaving ₹8,000 in the student's budget."},
            {"card_id": "LAP-02", "proposal_id": "laptop-a", "title": "Battery test", "source": "Fictional student lab", "stance": "opposing", "quote": "Laptop A lasted 4 hours during the class simulation."},
            {"card_id": "LAP-03", "proposal_id": "laptop-b", "title": "Battery test", "source": "Fictional student lab", "stance": "supporting", "quote": "Laptop B lasted 8 hours during the same class simulation."},
            {"card_id": "LAP-04", "proposal_id": "laptop-b", "title": "Price list", "source": "Fictional shop quote", "stance": "opposing", "quote": "Laptop B costs ₹49,500, leaving only ₹500 for accessories."},
            {"card_id": "LAP-05", "proposal_id": "laptop-b", "title": "Advertisement", "source": "Fictional brochure", "stance": "unsupported", "quote": "The brochure claims 16 hours of battery life without providing a test."},
        ],
    },
    {
        "id": "college-fest",
        "label": "Pick a Fest Venue",
        "tag": "Beginner",
        "summary": "Compare two venues for a college festival.",
        "title": "Pick a Venue for the College Fest",
        "objective": "Compare the auditorium and courtyard for a college fest using the supplied costs, capacity and weather notes. Explain both options and recommend one with uncertainty.",
        "data_boundary": "sandboxed-task-inputs",
        "max_budget_calls": 26,
        "proposals": [
            {"id": "auditorium", "name": "Auditorium"},
            {"id": "courtyard", "name": "Courtyard"},
        ],
        "cards": [
            {"card_id": "FEST-01", "proposal_id": "auditorium", "title": "Venue capacity", "source": "Fictional campus office", "stance": "supporting", "quote": "The auditorium seats 250 people and can be used during rain."},
            {"card_id": "FEST-02", "proposal_id": "auditorium", "title": "Booking cost", "source": "Fictional booking sheet", "stance": "opposing", "quote": "The auditorium costs ₹18,000 to book."},
            {"card_id": "FEST-03", "proposal_id": "courtyard", "title": "Booking cost", "source": "Fictional booking sheet", "stance": "supporting", "quote": "The courtyard costs ₹6,000 and holds 350 people."},
            {"card_id": "FEST-04", "proposal_id": "courtyard", "title": "Weather note", "source": "Fictional campus office", "stance": "opposing", "quote": "The courtyard has no roof and outdoor events may be cancelled in rain."},
            {"card_id": "FEST-05", "proposal_id": "courtyard", "title": "Student rumour", "source": "Fictional message", "stance": "unsupported", "quote": "A message claims the courtyard has a retractable roof, but no booking record confirms it."},
        ],
    },
    {
        "id": "library-hours",
        "label": "Extend Library Hours",
        "tag": "Beginner",
        "summary": "Compare two study schedules using simple attendance records.",
        "title": "Choose Library Opening Hours",
        "objective": "Compare opening the library earlier with keeping it open later. Use the supplied student survey and staffing notes, explain trade-offs and recommend one schedule with uncertainty.",
        "data_boundary": "sandboxed-task-inputs",
        "max_budget_calls": 26,
        "proposals": [
            {"id": "early", "name": "Open Earlier"},
            {"id": "late", "name": "Close Later"},
        ],
        "cards": [
            {"card_id": "LIB-01", "proposal_id": "early", "title": "Morning survey", "source": "Fictional student survey", "stance": "supporting", "quote": "Forty students said they would use the library before 9 AM."},
            {"card_id": "LIB-02", "proposal_id": "early", "title": "Staff schedule", "source": "Fictional library roster", "stance": "opposing", "quote": "Opening earlier requires an additional morning shift."},
            {"card_id": "LIB-03", "proposal_id": "late", "title": "Evening survey", "source": "Fictional student survey", "stance": "supporting", "quote": "Sixty students said they would use the library after 6 PM."},
            {"card_id": "LIB-04", "proposal_id": "late", "title": "Transport note", "source": "Fictional campus timetable", "stance": "opposing", "quote": "The last campus bus leaves at 7 PM, limiting access for some students."},
            {"card_id": "LIB-05", "proposal_id": "late", "title": "Unverified estimate", "source": "Fictional noticeboard", "stance": "unsupported", "quote": "An unsigned note predicts 300 evening visitors without a survey."},
        ],
    },
]


def list_case_studies() -> list[dict[str, Any]]:
    return CASE_STUDIES
