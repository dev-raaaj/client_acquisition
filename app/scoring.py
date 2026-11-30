
import re


def _text(value):
    return str(value or "").lower()


def calculate_lead_score(lead):
    """
    Deterministic 100-point prospect prioritization score.

    Scores available evidence, not assumed internal business problems.
    """

    notes = _text(lead.get("notes"))
    website = _text(lead.get("website"))
    category = _text(lead.get("business_type"))

    website_data = lead.get("website_research") or {}

    website_success = bool(website_data.get("success"))

    website_text = " ".join([
        _text(website_data.get("title")),
        _text(website_data.get("description")),
        _text(" ".join(website_data.get("headings") or [])),
        _text(website_data.get("text")),
    ])

    combined = f"{notes} {website_text}"

    breakdown = {}

    def add(name, score, maximum, reason):
        breakdown[name] = {
            "score": min(score, maximum),
            "maximum": maximum,
            "reason": reason,
        }

    # 1. Evidence of relevant workflows: 25 points.
    workflow_groups = [
        ["enquiry", "inquiry", "lead capture"],
        ["booking", "appointment", "reservation"],
        ["follow-up", "follow up", "reminder"],
        ["onboarding", "registration", "enrolment", "enrollment"],
        ["order", "delivery", "customer support", "ticket"],
    ]

    workflow_matches = sum(
        any(term in combined for term in group)
        for group in workflow_groups
    )

    workflow_score = min(workflow_matches * 5, 25)

    add(
        "Workflow evidence",
        workflow_score,
        25,
        (
            f"{workflow_matches} relevant workflow signal group(s) "
            "found in supplied observations or public website content."
            if workflow_matches
            else "No specific workflow signals found."
        ),
    )

    # 2. Potential automation fit: 20 points.
    automation_groups = [
        ["online booking", "book online", "schedule online"],
        ["contact form", "enquiry form", "inquiry form", "registration form"],
        ["whatsapp", "live chat", "chat support"],
        ["online payment", "checkout", "payment gateway"],
        ["automated", "automation", "self-service"],
    ]

    automation_matches = sum(
        any(term in combined for term in group)
        for group in automation_groups
    )

    automation_score = min(automation_matches * 4, 20)

    add(
        "Automation fit",
        automation_score,
        20,
        (
            f"{automation_matches} public or user-provided digital "
            "workflow indicator group(s) found."
            if automation_matches
            else "No specific digital workflow indicators found."
        ),
    )

    # 3. Public business information quality: 15 points.
    title = _text(website_data.get("title"))
    description = _text(website_data.get("description"))
    headings = website_data.get("headings") or []
    visible_text = _text(website_data.get("text"))

    info_score = 0
    info_reasons = []

    if title:
        info_score += 3
        info_reasons.append("Page title available")

    if description:
        info_score += 3
        info_reasons.append("Meta description available")

    if headings:
        info_score += 4
        info_reasons.append("Page headings available")

    if len(visible_text) >= 200:
        info_score += 5
        info_reasons.append("Substantial visible page text available")

    add(
        "Public information quality",
        info_score,
        15,
        (
            ", ".join(info_reasons)
            if info_reasons
            else "No usable website information retrieved."
        ),
    )

    # 4. Contactability: 15 points.
    contact_score = 0
    contact_reasons = []

    if lead.get("email"):
        contact_score += 10
        contact_reasons.append("Public email supplied")

    if lead.get("instagram"):
        contact_score += 3
        contact_reasons.append("Instagram profile supplied")

    if website:
        contact_score += 2
        contact_reasons.append("Website URL supplied")

    add(
        "Contactability",
        contact_score,
        15,
        (
            ", ".join(contact_reasons)
            if contact_reasons
            else "No contact channel supplied."
        ),
    )

    # 5. Public offering/activity signals: 15 points.
    activity_groups = [
        ["services", "our services", "what we offer"],
        ["products", "shop", "online store"],
        ["classes", "courses", "programs", "programmes"],
        ["treatments", "consultations", "appointments"],
        ["pricing", "packages", "book now", "contact us"],
    ]

    activity_matches = sum(
        any(term in website_text for term in group)
        for group in activity_groups
    )

    activity_score = min(activity_matches * 3, 15)

    add(
        "Public offering signals",
        activity_score,
        15,
        (
            f"{activity_matches} public offering or customer-action "
            "signal group(s) found on the website."
            if activity_matches
            else "No specific public offering signals found."
        ),
    )

    # 6. Research completeness: 10 points.
    completeness_score = 0
    completeness_reasons = []

    if category:
        completeness_score += 3
        completeness_reasons.append("Business category supplied")

    if website_success:
        completeness_score += 4
        completeness_reasons.append("Website research successful")

    if notes:
        completeness_score += 3
        completeness_reasons.append("User observations supplied")

    add(
        "Research completeness",
        completeness_score,
        10,
        (
            ", ".join(completeness_reasons)
            if completeness_reasons
            else "Very little research context supplied."
        ),
    )

    total = sum(item["score"] for item in breakdown.values())

    priority = (
        "High" if total >= 70
        else "Medium" if total >= 45
        else "Low"
    )

    return {
        "total": total,
        "priority": priority,
        "breakdown": breakdown,
    }
