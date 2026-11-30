
import json

import streamlit as st
from app.gmail_sender import send_email

from app.db import (
    claim_email_send,
    complete_email_send,
    fail_email_send,
)
import re
from urllib.parse import urlparse
from app.db import (
    init_db,
    list_leads,
    get_lead,
    create_lead,
    update_lead,
    dashboard_stats,
    export_leads_csv,
    enqueue_research,
    list_research_jobs,
)

from app.discovery import (
    init_discovery,
    list_targets,
    update_target,
    list_runs,
    run_discovery_target,
)

from app.agents import generate_outreach


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="Acquisition OS",
    page_icon="🎯",
    layout="wide",
)

init_db()
init_discovery()

st.markdown("""
<style>
.block-container {
    padding-top: 2rem;
    padding-bottom: 3rem;
}

[data-testid="stMetric"] {
    background: rgba(120,120,120,.07);
    padding: 14px;
    border-radius: 12px;
}

.small-muted {
    color: #888;
    font-size: .88rem;
}
</style>
""", unsafe_allow_html=True)


st.title("🎯 Acquisition OS")

st.caption(
    "Your private AI workspace for finding businesses, "
    "identifying automation opportunities, and preparing personalized outreach."
)


# --------------------------------------------------
# NAVIGATION
# --------------------------------------------------

page = st.sidebar.radio(
    "Workspace",
    [
        "Overview",
        "Lead manager",
        "Prospect workspace",
        "Research Queue",
        "Discovery",
        "Approval queue",
        "Settings",
    ],
)

st.sidebar.divider()
st.sidebar.caption("V0.2 · Local-first · Human-approved outreach")

stats = dashboard_stats()


# --------------------------------------------------
# OVERVIEW
# --------------------------------------------------

if page == "Overview":

    st.subheader("Your pipeline at a glance")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total leads", stats["total"])
    c2.metric("Needs research", stats["needs_research"])
    c3.metric("Drafts awaiting review", stats["pending"])
    c4.metric("Interested", stats["interested"])

    st.divider()

    left, right = st.columns([1.2, 1])

    with left:

        st.markdown("#### Recent prospects")

        leads = list_leads(limit=8)

        if leads:

            st.dataframe(
                [
                    {
                        "Business": x["name"],
                        "Type": x["business_type"] or "—",
                        "Status": x["status"],
                        "Score": (
                            x["lead_score"]
                            if x["lead_score"] is not None
                            else "—"
                        ),
                        "Added": x["created_at"][:10],
                    }
                    for x in leads
                ],
                use_container_width=True,
                hide_index=True,
            )

        else:

            st.info(
                "No prospects yet. Add your first lead in Lead manager."
            )

    with right:

        st.markdown("#### Recommended workflow")

        st.markdown(
            "1. Add a business and its public-facing context.\n"
            "2. Queue research for one or more prospects.\n"
            "3. Let the background worker process the queue.\n"
            "4. Review automation opportunities.\n"
            "5. Generate and approve personalized outreach."
        )

        st.warning(
            "Approval records your decision only. "
            "It does not send a message."
        )


# --------------------------------------------------
# LEAD MANAGER
# --------------------------------------------------

elif page == "Lead manager":

    st.subheader("Lead manager")

    with st.expander(
        "＋ Add a prospect",
        expanded=not bool(list_leads(limit=1)),
    ):

        with st.form("new_lead", clear_on_submit=True):

            a, b = st.columns(2)

            name = a.text_input("Business / creator name *")

            business_type = b.text_input(
                "Business category",
                placeholder="e.g. fitness coach, ecommerce, agency",
            )

            website = a.text_input("Website URL")
            instagram = b.text_input("Instagram profile URL")

            email = a.text_input("Public business email")

            source = b.selectbox(
                "Lead source",
                [
                    "Manual research",
                    "Referral",
                    "Directory",
                    "Website",
                    "Other",
                ],
            )

            notes = st.text_area(
                "What have you observed?",
                placeholder=(
                    "Describe their offer, public workflow signals, tools, "
                    "FAQs, booking or enquiry process..."
                ),
            )

            submitted = st.form_submit_button(
                "Save prospect",
                type="primary",
            )

            if submitted:

                if not name.strip():

                    st.error("Business / creator name is required.")

                else:

                    create_lead(
                        name.strip(),
                        business_type,
                        website,
                        instagram,
                        email,
                        source,
                        notes,
                    )

                    st.success("Prospect saved.")
                    st.rerun()

    leads = list_leads()

    st.markdown(f"#### All prospects · {len(leads)}")

    if leads:

        search = st.text_input(
            "Search prospects",
            placeholder="Search by name, category or email",
        )

        filtered = [
            x for x in leads
            if search.lower() in (
                x["name"]
                + " "
                + (x["business_type"] or "")
                + " "
                + (x["email"] or "")
            ).lower()
        ]

        st.dataframe(
            [
                {
                    "Business": x["name"],
                    "Category": x["business_type"] or "—",
                    "Email": x["email"] or "—",
                    "Status": x["status"],
                    "Lead score": (
                        x["lead_score"]
                        if x["lead_score"] is not None
                        else "—"
                    ),
                }
                for x in filtered
            ],
            use_container_width=True,
            hide_index=True,
        )

        st.download_button(
            "Export leads as CSV",
            export_leads_csv(),
            "leads.csv",
            "text/csv",
        )

        st.divider()

        st.markdown("#### Queue multiple prospects for research")

        lead_labels = {
            f'{x["name"]} · #{x["id"]}': x["id"]
            for x in filtered
        }

        selected_leads = st.multiselect(
            "Choose prospects",
            options=list(lead_labels.keys()),
            placeholder="Select one or more prospects",
        )

        if st.button(
            "Add selected prospects to research queue",
            type="primary",
            disabled=not selected_leads,
        ):

            queued = 0
            skipped = 0

            for label in selected_leads:

                lead_id = lead_labels[label]

                if enqueue_research(lead_id):
                    queued += 1
                else:
                    skipped += 1

            st.success(
                f"{queued} prospect(s) added to the queue."
            )

            if skipped:
                st.info(
                    f"{skipped} prospect(s) were already queued or running."
                )

            st.rerun()

    else:

        st.info("Your lead list is empty.")


# --------------------------------------------------
# PROSPECT WORKSPACE
# --------------------------------------------------

elif page == "Prospect workspace":

    st.subheader("Prospect workspace")

    leads = list_leads()

    if not leads:

        st.info("Add a prospect first in Lead manager.")

    else:

        labels = {
            f'{x["name"]} · #{x["id"]}': x["id"]
            for x in leads
        }

        chosen = st.selectbox(
            "Choose a prospect",
            list(labels),
        )

        lead = get_lead(labels[chosen])

        st.markdown(f"### {lead['name']}")

        cols = st.columns(3)

        cols[0].write(
            f"**Category**\n\n{lead['business_type'] or 'Not specified'}"
        )

        cols[1].write(
            f"**Website**\n\n{lead['website'] or 'Not provided'}"
        )

        cols[2].write(
            f"**Instagram**\n\n{lead['instagram'] or 'Not provided'}"
        )

        with st.expander("Prospect context", expanded=True):

            st.write(
                lead["notes"] or "No observations added yet."
            )

            st.caption(
                f"Lead source: {lead['source'] or 'Not specified'}"
            )

        st.markdown("#### Research and opportunity analysis")

        if st.button(
            "🧠 Queue research for this prospect",
            type="primary",
        ):

            try:

                added = enqueue_research(lead["id"])

                if added:

                    st.success(
                        "Prospect added to the research queue."
                    )

                else:

                    st.info(
                        "This prospect is already queued or being researched."
                    )

            except ValueError as error:

                st.error(str(error))

        if lead["research"]:

            st.markdown("**Business analysis**")
            st.write(lead["research"])

            st.markdown("**Potential automation opportunities**")
            st.write(lead["opportunities"])

            # --------------------------------------
            # ACQUISITION SCORE
            # --------------------------------------

            st.divider()

            st.markdown("#### Acquisition scoring")

            score = lead["lead_score"]

            if score is not None:

                try:

                    score_data = json.loads(
                        lead.get("score_breakdown") or "{}"
                    )

                except (ValueError, TypeError):

                    score_data = {}

                priority = score_data.get(
                    "priority",
                    "Unclassified",
                )

                st.metric(
                    "Lead acquisition score",
                    f"{score}/100",
                    priority,
                )

                breakdown = score_data.get("breakdown", {})

                if breakdown:

                    st.markdown(
                        "##### Why this prospect received this score"
                    )

                    score_rows = []

                    for name, item in breakdown.items():

                        if not isinstance(item, dict):
                            continue

                        score_rows.append(
                            {
                                "Scoring factor": name,
                                "Points": (
                                    f"{item.get('score', 0)}/"
                                    f"{item.get('maximum', 0)}"
                                ),
                                "Explanation": item.get(
                                    "reason",
                                    "",
                                ),
                            }
                        )

                    if score_rows:

                        st.dataframe(
                            score_rows,
                            use_container_width=True,
                            hide_index=True,
                        )

                else:

                    st.info(
                        "No scoring breakdown is available for this research result. "
                        "Queue research again to calculate it."
                    )

                st.caption(
                    "This score is an evidence-based prioritization heuristic, "
                    "not a verified assessment of the business's internal "
                    "operations or its likelihood of becoming a client."
                )

            else:

                st.info(
                    "This prospect has not been scored yet."
                )

        else:

            st.info(
                "No analysis yet. Add useful public observations, "
                "then queue this prospect for research."
            )

        # ------------------------------------------
        # OUTREACH GENERATION
        # ------------------------------------------

        st.divider()

        st.markdown("#### Generate personalized outreach")

        channel = st.radio(
            "Channel",
            ["Email", "Instagram DM"],
            horizontal=True,
        )

        draft_field = (
            "draft_email"
            if channel == "Email"
            else "draft_dm"
        )

        channel_value = (
            "email"
            if channel == "Email"
            else "instagram"
        )

        if st.button("Generate outreach draft"):

            if not lead["research"]:

                st.error("Research the prospect first.")

            else:

                with st.spinner(
                    "Preparing a personalized draft..."
                ):

                    draft = generate_outreach(
                        lead,
                        channel_value,
                    )

                    update_lead(
                        lead["id"],
                        **{draft_field: draft},
                        draft_channel=channel_value,
                        approval_status="Draft",
                    )

                st.rerun()

        current_draft = lead[draft_field]

        if current_draft:

            edited = st.text_area(
                "Edit your draft",
                value=current_draft,
                height=240,
                key=f"draft_{lead['id']}_{channel}",
            )

            x, y = st.columns(2)

            if x.button(
                "Save edits",
                key=f"save_{lead['id']}_{channel}",
            ):

                update_lead(
                    lead["id"],
                    **{draft_field: edited},
                    draft_channel=channel_value,
                )

                st.success("Draft saved.")

            if y.button(
                "Submit for approval",
                type="primary",
                key=f"approve_{lead['id']}_{channel}",
            ):

                update_lead(
                    lead["id"],
                    **{draft_field: edited},
                    draft_channel=channel_value,
                    approval_status="Pending approval",
                )

                st.success(
                    "Draft added to approval queue. Nothing has been sent."
                )


# --------------------------------------------------
# DISCOVERY
# --------------------------------------------------

elif page == "Discovery":

    st.title("Business Discovery")

    st.caption(
        "Discover Bengaluru businesses using OpenStreetMap."
    )

    st.info(
        "Discovery runs separately from research. "
        "New businesses are automatically added and queued for research."
    )

    targets = list_targets()

    for target in targets:

        with st.container(border=True):

            st.subheader(target["name"])

            enabled = st.toggle(
                "Enable discovery",
                value=bool(target["enabled"]),
                key=f"discovery_enabled_{target['id']}",
            )

            interval = st.number_input(
                "Hours between runs (minimum 24)",
                min_value=24,
                max_value=720,
                value=int(target["interval_hours"]),
                key=f"discovery_interval_{target['id']}",
            )

            maximum = st.number_input(
                "Maximum results per run",
                min_value=1,
                max_value=100,
                value=int(target["max_results"]),
                key=f"discovery_max_{target['id']}",
            )

            if st.button(
                "Save settings",
                key=f"save_discovery_{target['id']}",
            ):

                update_target(
                    target["id"],
                    enabled=enabled,
                    interval_hours=interval,
                    max_results=maximum,
                )

                st.success("Settings saved.")
                st.rerun()

            if st.button(
                "Run discovery now",
                key=f"run_discovery_{target['id']}",
            ):

                with st.spinner("Discovering businesses..."):

                    try:

                        result = run_discovery_target(
                            target["id"]
                        )

                        st.success(
                            f"Found {result['found']}, "
                            f"added {result['added']}, "
                            f"duplicates {result['duplicates']}."
                        )

                    except Exception as error:

                        st.error(str(error))

    st.divider()

    st.subheader("Discovery history")

    runs = list_runs()

    if runs:

        st.dataframe(
            runs,
            use_container_width=True,
            hide_index=True,
        )

    else:

        st.caption("No discovery runs yet.")

    st.caption(
        "Data © OpenStreetMap contributors · "
        "Licensed under the Open Database License (ODbL)."
    )


# --------------------------------------------------
# RESEARCH QUEUE
# --------------------------------------------------

elif page == "Research Queue":

    st.subheader("Background research queue")

    st.caption(
        "Monitor research jobs handled by your separate worker process."
    )

    if st.button("↻ Refresh queue"):

        st.rerun()

    jobs = list_research_jobs(limit=100)

    queued_count = sum(
        job["status"] == "queued"
        for job in jobs
    )

    running_count = sum(
        job["status"] == "running"
        for job in jobs
    )

    completed_count = sum(
        job["status"] == "completed"
        for job in jobs
    )

    failed_count = sum(
        job["status"] == "failed"
        for job in jobs
    )

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Queued", queued_count)
    c2.metric("Running", running_count)
    c3.metric("Completed", completed_count)
    c4.metric("Failed", failed_count)

    st.divider()

    if not jobs:

        st.info(
            "No research jobs yet. Queue prospects from Lead manager "
            "or Prospect workspace."
        )

    else:

        st.markdown("#### Recent research jobs")

        st.dataframe(
            [
                {
                    "Job ID": job["id"],
                    "Business": job["lead_name"],
                    "Status": job["status"].title(),
                    "Created": job["created_at"][:19],
                    "Started": (
                        job["started_at"][:19]
                        if job["started_at"]
                        else "—"
                    ),
                    "Finished": (
                        job["finished_at"][:19]
                        if job["finished_at"]
                        else "—"
                    ),
                }
                for job in jobs
            ],
            use_container_width=True,
            hide_index=True,
        )

        failed_jobs = [
            job for job in jobs
            if job["status"] == "failed"
        ]

        if failed_jobs:

            st.markdown("#### Failed jobs")

            for job in failed_jobs:

                with st.expander(
                    f"Job #{job['id']} · {job['lead_name']}"
                ):

                    st.error(
                        job["error"] or "No error details available."
                    )

        st.caption(
            "The queue refreshes when you interact with the page "
            "or click Refresh queue. It does not automatically poll."
        )


# --------------------------------------------------
# APPROVAL QUEUE
# --------------------------------------------------


# --------------------------------------------------
# APPROVAL QUEUE
# --------------------------------------------------

elif page == "Approval queue":

    st.subheader("Outreach approval queue")

    leads = [
        x for x in list_leads()
        if x["approval_status"] in (
            "Pending approval",
            "Approved",
            "Rejected",
        )
    ]

    if not leads:
        st.info("No drafts in the approval queue yet.")

    else:
        for lead in leads:

            with st.container(border=True):

                st.markdown(
                    f"**{lead['name']}** · {lead['approval_status']}"
                )

                draft_channel = lead.get("draft_channel")

                if not draft_channel:
                    draft_channel = (
                        "email"
                        if lead["draft_email"]
                        else "instagram"
                    )

                is_email = draft_channel == "email"

                channel = "Email" if is_email else "Instagram DM"

                draft = (
                    lead["draft_email"]
                    if is_email
                    else lead["draft_dm"]
                )

                st.caption(f"Channel: {channel}")

                if not draft:
                    st.warning("Draft unavailable.")
                    continue

                st.markdown("**Message preview**")
                st.write(draft)

                # ----------------------------------
                # PENDING APPROVAL
                # ----------------------------------

                if lead["approval_status"] == "Pending approval":

                    a, b = st.columns(2)

                    if a.button(
                        "Approve draft",
                        key=f"ok_{lead['id']}",
                        type="primary",
                    ):
                        update_lead(
                            lead["id"],
                            approval_status="Approved",
                        )
                        st.rerun()

                    if b.button(
                        "Reject draft",
                        key=f"no_{lead['id']}",
                    ):
                        update_lead(
                            lead["id"],
                            approval_status="Rejected",
                        )
                        st.rerun()

                # ----------------------------------
                # APPROVED INSTAGRAM DM
                # ----------------------------------

                elif (
                    lead["approval_status"] == "Approved"
                    and not is_email
                ):

                    st.divider()
                    st.markdown("#### Instagram outreach")

                    st.caption(
                        "Use the copy icon on the message below, "
                        "then open the prospect's Instagram profile."
                    )

                    st.code(draft, language=None)

                    instagram_value = (
                        lead.get("instagram") or ""
                    ).strip()

                    profile_url = None

                    if instagram_value:

                        if instagram_value.startswith(
                            ("https://", "http://")
                        ):
                            parsed = urlparse(instagram_value)

                            if parsed.hostname in (
                                "instagram.com",
                                "www.instagram.com",
                            ):
                                profile_url = instagram_value

                        else:
                            handle = instagram_value.lstrip("@").strip()

                            if re.fullmatch(
                                r"[A-Za-z0-9._]+",
                                handle,
                            ):
                                profile_url = (
                                    f"https://www.instagram.com/{handle}/"
                                )

                    a, b = st.columns(2)

                    with a:
                        if profile_url:
                            st.link_button(
                                "Open Instagram Profile",
                                profile_url,
                                use_container_width=True,
                            )
                        else:
                            st.warning(
                                "No valid Instagram profile URL or handle "
                                "is saved for this prospect."
                            )

                    with b:
                        if st.button(
                            "Mark contacted",
                            key=f"contacted_ig_{lead['id']}",
                            use_container_width=True,
                        ):
                            update_lead(
                                lead["id"],
                                status="Contacted",
                                approval_status="Contacted",
                            )
                            st.rerun()

                # ----------------------------------
                # APPROVED EMAIL
                # ----------------------------------

                
                # ----------------------------------
                # APPROVED EMAIL
                # ----------------------------------

                elif (
                    lead["approval_status"] == "Approved"
                    and is_email
                ):

                    st.divider()
                    st.markdown("#### Gmail outreach")

                    recipient = (lead.get("email") or "").strip()

                    if not recipient:
                        st.error(
                            "No recipient email is saved. "
                            "Add a verified public business email first."
                        )
                        continue

                    st.write(f"**Recipient:** {recipient}")

                    subject = st.text_input(
                        "Email subject",
                        value=(
                            lead.get("send_subject")
                            or f"A quick idea for {lead['name']}"
                        ),
                        key=f"email_subject_{lead['id']}",
                    )

                    st.markdown("**Email body**")
                    st.code(draft, language=None)

                    send_status = lead.get("send_status") or "not_sent"

                    if send_status == "sent":
                        st.success("This email has already been sent.")

                        st.caption(
                            f"Sent at: {lead.get('sent_at') or 'Unknown'}"
                        )

                        st.caption(
                            f"Gmail message ID: "
                            f"{lead.get('gmail_message_id') or 'Unavailable'}"
                        )

                    elif send_status == "sending":
                        st.warning(
                            "A send operation is marked as in progress. "
                            "Check your Gmail Sent folder before taking "
                            "any further action. Do not send it again yet."
                        )

                    else:
                        if send_status == "failed":
                            st.error(
                                "The previous send attempt failed or its "
                                "outcome could not be confirmed."
                            )

                            st.caption(
                                lead.get("send_error") or "No error details."
                            )

                            st.warning(
                                "Before retrying, check your Gmail Sent "
                                "folder to ensure the message was not "
                                "already delivered."
                            )

                        confirmed = st.checkbox(
                            "I confirm the recipient, subject and approved "
                            "message are correct.",
                            key=f"confirm_send_{lead['id']}",
                        )

                        if st.button(
                            "Send Email",
                            type="primary",
                            key=f"send_email_{lead['id']}",
                            disabled=not confirmed or not subject.strip(),
                        ):

                            try:
                                claim_email_send(
                                    lead["id"],
                                    recipient,
                                    subject.strip(),
                                )

                                with st.spinner("Sending through Gmail..."):
                                    result = send_email(
                                        recipient,
                                        subject.strip(),
                                        draft,
                                    )

                                complete_email_send(
                                    lead["id"],
                                    result["message_id"],
                                )

                                st.success(
                                    f"Email sent successfully to "
                                    f"{result['recipient']}!"
                                )

                                st.rerun()

                            except Exception as error:

                                try:
                                    fail_email_send(
                                        lead["id"],
                                        str(error),
                                    )
                                except Exception:
                                    pass

                                st.error(
                                    f"Gmail send failed or could not be "
                                    f"confirmed: {error}"
                                )

                    if st.button(
                        "Mark contacted manually",
                        key=f"contacted_email_{lead['id']}",
                    ):
                        update_lead(
                            lead["id"],
                            status="Contacted",
                        )
                        st.rerun()


                # ----------------------------------
                # REJECTED
                # ----------------------------------

                elif lead["approval_status"] == "Rejected":

                    st.caption("This draft was rejected.")

    st.warning(
        "Instagram messages are sent manually. "
        "The copyable message and profile link do not send anything "
        "automatically. Gmail sending will be integrated separately."
    )


# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

elif page == "Settings":

    st.subheader("Settings")

    st.markdown("#### AI configuration")

    st.write(
        "The app can run in a starter mode without an API key. "
        "To enable LLM-based analysis and personalized drafting, "
        "add your provider key to the `.env` file."
    )

    st.code(
        "OPENAI_API_KEY=your_key_here\n"
        "OPENAI_MODEL=gpt-4o-mini",
        language="bash",
    )

    st.caption(
        "Never paste API keys into the dashboard or commit your .env file to Git."
    )

    st.markdown("#### Privacy and safety")

    st.markdown(
        "- Data is stored locally in `data/acquisition.db`.\n"
        "- Prospect research should use public, relevant business information.\n"
        "- AI-generated workflow problems are hypotheses, not facts.\n"
        "- All outreach remains a draft until you review it.\n"
        "- Respect platform rules, applicable privacy laws, opt-outs and email requirements."
    )
