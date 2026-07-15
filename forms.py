# forms.py
#
# Guided Form 105 / 108 helper.
#
# Turns a few answers about a hire into a personalized checklist: which form to
# use, the classification and enrollment/hours rules, the required signatures
# and routing path, and the concrete next steps. Everything here is grounded in
# the ingested source documents:
#   - Appendix A - Form 105 (Updated 09/2024)
#   - Appendix B - Form 108 (Rev. 09/24)
#   - NSME Student Assistant Hiring Process Documentation
#
# This is informational; individual hiring/eligibility decisions must still be
# confirmed with the Dean's Office, Payroll, or HR.

from dataclasses import dataclass, field


HIRE_NEW = "New hire (first time in this department)"
HIRE_CONTINUING = "Continuing hire (worked here before / returning)"

FUNDING_STATESIDE = "Stateside"
FUNDING_FOUNDATION = "Foundation"
FUNDING_GRANT = "Grant"

STUDENT_DOMESTIC = "Domestic student"
STUDENT_NONCITIZEN = "Non-citizen / international (F-1)"

TERM_ACADEMIC = "Academic year (Fall/Spring)"
TERM_SUMMER = "Summer"

LEVEL_UNDERGRAD = "Undergraduate"
LEVEL_GRAD = "Graduate"


@dataclass
class Checklist:
    form: str                      # "105" or "108"
    form_title: str
    why: str
    classification: str = ""       # 108 only
    enrollment: str = ""
    hours: str = ""
    sections: list = field(default_factory=list)   # (title, [fields])
    routing: list = field(default_factory=list)     # ordered steps
    steps: list = field(default_factory=list)       # action items
    warnings: list = field(default_factory=list)    # flags to confirm


# ---------------------------------------------------------------------------
# Routing (from the NSME process documentation)
# ---------------------------------------------------------------------------

def _routing(funding: str) -> list:
    """Ordered approval path from department through Payroll/CHRS."""
    if funding == FUNDING_GRANT:
        return [
            "Supervisor signs",
            "Principal Investigator (PI) signs  ← required for grant funding",
            "Department Chair / Director signs",
            "NSME Dean's Office review (completeness, chartfields, PI approval)",
            "Dean",
            "Grant Analyst",
            "AVP GRASP",
            "Payroll",
            "CHRS activation",
        ]
    # Stateside and Foundation share the same path.
    return [
        "Supervisor signs",
        "Department Chair / Director signs",
        "NSME Dean's Office review (completeness, chartfields, funding source)",
        "College Analyst",
        "Dean",
        "Payroll",
        "CHRS activation",
    ]


# ---------------------------------------------------------------------------
# 108 classification
# ---------------------------------------------------------------------------

def _classification_108(student_type: str, term: str) -> tuple:
    """Return (label, enrollment, hours) for the Form 108 classification."""
    if student_type == STUDENT_NONCITIZEN:
        return (
            "NCS S/A — Class 1868 (non-citizen student, academic year)",
            "Enroll in 12 units (undergraduate and graduate).",
            "Up to 20 hours/week across all student positions.",
        )
    if term == TERM_SUMMER:
        return (
            "Bridge / Summer S/A — Class 1874",
            "Must have been enrolled the previous Spring term "
            "(6 units undergrad / 4 units grad).",
            "May work up to full-time; over 40 hours/week is subject to overtime. "
            "A 7.5% retirement and 1.45% Medicare deduction applies each pay period.",
        )
    return (
        "Student Assistant — Class 1870 (academic year only)",
        "Enroll in at least 6 units (undergrad) or 4 units (grad).",
        "Up to 20 hours/week across all student positions.",
    )


def _enrollment_105(student_type: str, level: str) -> str:
    if student_type == STUDENT_NONCITIZEN:
        # Form 105 states 12 units undergrad / 8 units grad for F-1.
        base = "F-1 students: 12 units (undergrad) or 8 units (grad) per term."
        return base
    if level == LEVEL_GRAD:
        return "At least 4 units per term (graduate)."
    return "At least 6 units per term (undergraduate)."


# ---------------------------------------------------------------------------
# Checklist builder
# ---------------------------------------------------------------------------

def build_checklist(
    *,
    hire_type: str,
    funding: str,
    student_type: str,
    term: str,
    level: str,
    background_check: bool,
    other_campus_job: bool,
) -> Checklist:
    is_continuing = hire_type == HIRE_CONTINUING
    form = "108" if is_continuing else "105"

    if is_continuing:
        cls_label, enrollment, hours = _classification_108(student_type, term)
        cl = Checklist(
            form="108",
            form_title="Continuing Student Hire — Form 108 (Rev. 09/24)",
            why="The student has worked in your department before and is returning, "
                "so this is a continuing hire.",
            classification=cls_label,
            enrollment=enrollment,
            hours=hours,
        )
        cl.sections = [
            ("Section A — Student & funding", [
                "Student name (First / MI / Last, exactly as on the Social Security card)",
                "CSUB ID #",
                "Hiring Dept/Area or Grant, PeopleSoft Position #",
                "Student phone #, Start date, End date",
                "Salary Rate $ (for a rate change, submit Form 117 instead)",
                "Last pay period/term employed in this department",
                "Current enrollment status (units/year for Summer / Fall / Spring)",
                "PeopleSoft funding chartfield: Fund, Dept. ID, Program, Project, Class, Reporting Unit",
                "Background check question (Yes/No)",
                "Supervisor signature + Department Head signature (with printed names)",
            ]),
            ("Section B — Payroll Services (Payroll fills this)", [
                "Payroll Tech signature + date",
                "Chartfield line and classification code",
            ]),
            ("Page 3 — additional forms (mainly Bridge/NCS)", [
                "Full legal name, date, CSUB ID",
                "Prior/Current PERS employee or retiree? (name agency if yes)",
                "International student (NCS)? Yes/No",
                "Highest education level (letter code H/A/Q/T/B/P/C/M/D)",
                "Veteran self-identification (voluntary)",
            ]),
        ]
    else:
        cl = Checklist(
            form="105",
            form_title="Student Assistant Hiring — Form 105 (Updated 09/2024)",
            why="This is the student's first appointment in your department, so it is a new hire.",
            enrollment=_enrollment_105(student_type, level),
            hours="20 cumulative hours/week for on-campus jobs while school is in session; "
                  "40 hours/week during breaks.",
        )
        cl.sections = [
            ("Student information", [
                "Student name, phone #, email",
                "CSUB ID # (as it appears on the Social Security card) — PR/HR use",
                "Hourly rate",
                "Hiring Dept/Area and contact person",
                "Background check question (Yes/No)",
            ]),
            ("Section A — CECE / Student Employment Referral", [
                "Student status verified for the term (Year/Units for Summer/Fall/Spring)",
                "Note: students in Extended University courses only do not qualify",
            ]),
            ("Section B — Department / Hiring Area (funding)", [
                "Position #, Job Title, Dept. ID",
                "Chartfield: Fund, Program, Project, Class, Job Code, Reporting Unit (RU)",
                "Proposed start date, end date, position posted, hours/week",
                "Building/room, contact ext.",
                "Department Head signature + date",
            ]),
            ("Section C — Payroll Office (Payroll fills this)", [
                "Payroll Services signature",
            ]),
        ]

    cl.routing = _routing(funding)

    # --- Action steps common + conditional ---------------------------------
    cl.steps.append(
        "Student reports to Payroll within 3 days of employment with photo ID, the "
        "original Social Security card, and completes the I-9."
    )
    cl.steps.append(
        "Keep a copy of the hiring form in the department files."
    )

    if background_check:
        cl.steps.insert(0, (
            "Background check needed: coordinate with Human Resources (ext. 2266) before "
            "the student begins. HR notifies the department when clearance is complete. "
            "See the form's page-2 attachment for Level I data details."
        ))

    if not is_continuing and other_campus_job:
        cl.steps.insert(0, (
            "Student works in another on-campus area: visit the Tax Analyst Specialist (TAS) "
            "in Accounting (ADM-108) and obtain the TAS signature."
        ))

    if student_type == STUDENT_NONCITIZEN:
        cl.steps.append(
            "International (F-1) student: present passport, I-94, and I-20 to Payroll within "
            "3 days. Contact International Students & Programs (x6113, SA 42) with questions."
        )
        cl.warnings.append(
            "International unit requirements differ between forms (Form 105 lists 8 units for "
            "F-1 grads; Form 108 NCS lists 12). Confirm the exact requirement with HR/ISP."
        )

    if funding == FUNDING_GRANT:
        cl.warnings.append(
            "Grant-funded hires require the PI signature and route through the Grant Analyst "
            "and AVP GRASP. Verify the grant chartfield with the Grants Office."
        )

    return cl


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def checklist_markdown(cl: Checklist) -> str:
    """Plain-text/markdown version for download or printing."""
    lines = [
        f"NSME Student Hiring — Form {cl.form} Checklist",
        "=" * 44,
        "",
        f"Form: {cl.form_title}",
        f"Why this form: {cl.why}",
    ]
    if cl.classification:
        lines.append(f"Classification: {cl.classification}")
    if cl.enrollment:
        lines.append(f"Enrollment: {cl.enrollment}")
    if cl.hours:
        lines.append(f"Hours: {cl.hours}")

    for title, fields in cl.sections:
        lines.append("")
        lines.append(f"{title}")
        for f in fields:
            lines.append(f"  [ ] {f}")

    lines.append("")
    lines.append("Approval routing")
    for i, step in enumerate(cl.routing, start=1):
        lines.append(f"  {i}. {step}")

    if cl.steps:
        lines.append("")
        lines.append("Action items")
        for s in cl.steps:
            lines.append(f"  - {s}")

    if cl.warnings:
        lines.append("")
        lines.append("Confirm with the appropriate office")
        for w in cl.warnings:
            lines.append(f"  ! {w}")

    lines.append("")
    lines.append(
        "Informational only. Final hiring, payroll, eligibility, and background-check "
        "decisions must be confirmed with the Dean's Office, Payroll, or HR (ext. 2266)."
    )
    return "\n".join(lines)
