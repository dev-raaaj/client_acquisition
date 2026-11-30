
import app.agents as agents


def sample_lead():
    return {
        "name": "Test Fitness Studio",
        "business_type": "Fitness coach",
        "website": "https://example.com",
        "instagram": "",
        "email": "hello@example.com",
        "notes": "Offers personal training and online coaching.",
        "research": "",
        "opportunities": "",
    }


def test_offline_analysis_structure(monkeypatch):
    monkeypatch.setattr(agents, "_client", lambda: None)

    result = agents.analyze_prospect(sample_lead())

    assert set(result.keys()) == {
        "research",
        "opportunities",
        "score",
        "score_breakdown",
    }

    assert isinstance(result["research"], str)
    assert isinstance(result["opportunities"], str)
    assert 0 <= result["score"] <= 100

    assert isinstance(result["score_breakdown"], dict)
    assert "total" in result["score_breakdown"]
    assert "breakdown" in result["score_breakdown"]

def test_offline_analysis_identifies_hypotheses(monkeypatch):
    monkeypatch.setattr(agents, "_client", lambda: None)

    result = agents.analyze_prospect(sample_lead())

    assert "hypothesis" in result["opportunities"].lower()
    assert "validation question" in result["opportunities"].lower()
    assert "evidence" in result["opportunities"].lower()


def test_category_specific_opportunities(monkeypatch):
    monkeypatch.setattr(agents, "_client", lambda: None)

    fitness = agents.analyze_prospect(sample_lead())

    ecommerce_lead = sample_lead()
    ecommerce_lead["business_type"] = "Ecommerce store"

    ecommerce = agents.analyze_prospect(ecommerce_lead)

    assert "Client onboarding" in fitness["opportunities"]
    assert "Order update notifications" in ecommerce["opportunities"]


def test_missing_observations_are_not_invented(monkeypatch):
    monkeypatch.setattr(agents, "_client", lambda: None)

    lead = sample_lead()
    lead["notes"] = ""

    result = agents.analyze_prospect(lead)

    assert "No specific observable facts were supplied." in result["research"]
    assert "No direct workflow evidence supplied." in result["opportunities"]


def test_offline_outreach_generation(monkeypatch):
    monkeypatch.setattr(agents, "_client", lambda: None)

    lead = sample_lead()
    lead["opportunities"] = "### 1. Client onboarding workflow"

    email = agents.generate_outreach(lead, "email")
    dm = agents.generate_outreach(lead, "instagram")

    assert "Subject:" in email
    assert "Test Fitness Studio" in email
    assert "Test Fitness Studio" in dm
