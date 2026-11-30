
import time
import logging
import json

from app.db import (
    init_db,
    claim_next_research_job,
    get_lead,
    update_lead,
    finish_research_job,
    reset_interrupted_research_jobs,
)

from app.agents import analyze_prospect
from app.site_research import research_website


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

POLL_INTERVAL = 3


def process_job(job):
    job_id = job["id"]
    lead_id = job["lead_id"]

    try:
        lead = get_lead(lead_id)

        if not lead:
            raise ValueError(f"Lead {lead_id} not found")

        website_url = lead.get("website", "")

        # Research the website and discover public contact information.
        website_data = research_website(website_url)

        # Prepare contact updates without overwriting existing information.
        contact_updates = {}

        if not lead.get("email") and website_data.get("emails"):
            email = website_data["emails"][0]
            contact_updates["email"] = email
            contact_updates["email_source"] = (
                website_data.get("email_sources", {}).get(email, "")
            )

        if not lead.get("instagram") and website_data.get(
            "instagram_profiles"
        ):
            instagram = website_data["instagram_profiles"][0]
            contact_updates["instagram"] = instagram
            contact_updates["instagram_source"] = (
                website_data.get("instagram_sources", {}).get(
                    instagram, ""
                )
            )

        if not lead.get("phone") and website_data.get("phones"):
            phone = website_data["phones"][0]
            contact_updates["phone"] = phone
            contact_updates["phone_source"] = (
                website_data.get("phone_sources", {}).get(phone, "")
            )

        if contact_updates:
            update_lead(lead_id, **contact_updates)

            logging.info(
                "Discovered contacts for lead %s: %s",
                lead_id,
                ", ".join(contact_updates.keys()),
            )

        # Give the analysis agent the website evidence.
        enriched_lead = dict(lead)
        enriched_lead.update(contact_updates)
        enriched_lead["website_research"] = website_data

        result = analyze_prospect(enriched_lead)

        update_lead(
            lead_id,
            research=result.get("research", ""),
            opportunities=result.get("opportunities", ""),
            lead_score=result.get("score", 0),
            status="Researched",
            score_breakdown=json.dumps(
                result.get("score_breakdown", {}),
                ensure_ascii=False,
            ),
        )

        finish_research_job(job_id, "completed")

        logging.info("Research completed for lead %s", lead_id)

    except Exception as error:
        logging.exception(
            "Research job %s failed",
            job_id,
        )
        finish_research_job(job_id, "failed", str(error))


def run_worker():
    """Continuously process queued research jobs."""

    init_db()
    reset_interrupted_research_jobs()

    logging.info("Acquisition OS research worker started.")

    while True:
        job = claim_next_research_job()

        if job:
            process_job(job)
        else:
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    try:
        run_worker()
    except KeyboardInterrupt:
        logging.info("Research worker stopped.")
