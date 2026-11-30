from app.db import init_db, create_lead, list_leads, get_lead, update_lead

def test_create_and_update_lead():
    init_db()
    create_lead("Test Business", "Consultant", notes="Has a booking page")
    lead = list_leads(limit=1)[0]
    assert lead["name"] == "Test Business"
    update_lead(lead["id"], status="Researched", lead_score=55)
    updated = get_lead(lead["id"])
    assert updated["status"] == "Researched"
    assert updated["lead_score"] == 55
