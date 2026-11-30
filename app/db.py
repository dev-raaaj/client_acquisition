
import csv
import io
import sqlite3
from pathlib import Path
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "acquisition.db"


def connect():
    DATA_DIR.mkdir(exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    return con


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db():
    with connect() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            business_type TEXT,
            website TEXT,
            instagram TEXT,
            email TEXT,
            source TEXT,
            notes TEXT,
            research TEXT,
            opportunities TEXT,
            lead_score INTEGER,
            status TEXT NOT NULL DEFAULT 'New',
            draft_email TEXT,
            draft_dm TEXT,
            approval_status TEXT NOT NULL DEFAULT 'Not drafted',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS research_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            FOREIGN KEY (lead_id) REFERENCES leads(id)
        )
        """)

        con.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
        one_active_research_job_per_lead
        ON research_jobs(lead_id)
        WHERE status IN ('queued', 'running')
        """)

        columns = {
            row["name"]
            for row in con.execute(
                "PRAGMA table_info(leads)"
            ).fetchall()
        }

        migrations = {
            "draft_channel": "TEXT",
            "score_breakdown": "TEXT",
            "send_status": "TEXT NOT NULL DEFAULT 'not_sent'",
            "sent_at": "TEXT",
            "gmail_message_id": "TEXT",
            "send_error": "TEXT",
            "send_recipient": "TEXT",
            "send_subject": "TEXT",
            "phone": "TEXT",
            "email_source": "TEXT",
            "instagram_source": "TEXT",
            "phone_source": "TEXT",
        }

        for column, definition in migrations.items():
            if column not in columns:
                con.execute(
                    f"ALTER TABLE leads ADD COLUMN {column} {definition}"
                )

        con.commit()


def create_lead(
    name,
    business_type="",
    website="",
    instagram="",
    email="",
    source="Manual research",
    notes="",
):
    stamp = now()

    with connect() as con:
        con.execute("""
            INSERT INTO leads (
                name, business_type, website, instagram,
                email, source, notes, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            name, business_type, website, instagram,
            email, source, notes, stamp, stamp
        ))


def list_leads(limit=None):
    with connect() as con:
        sql = "SELECT * FROM leads ORDER BY created_at DESC"

        if limit:
            rows = con.execute(sql + " LIMIT ?", (limit,)).fetchall()
        else:
            rows = con.execute(sql).fetchall()

    return [dict(row) for row in rows]


def get_lead(lead_id):
    with connect() as con:
        row = con.execute(
            "SELECT * FROM leads WHERE id = ?",
            (lead_id,),
        ).fetchone()

    return dict(row) if row else None


def update_lead(lead_id, **fields):
    allowed = {
        "research",
        "opportunities",
        "lead_score",
        "score_breakdown",
        "status",
        "draft_email",
        "draft_dm",
        "draft_channel",
        "approval_status",
        "notes",
        "send_subject",
        "email",
        "instagram",
        "phone",
        "email_source",
        "instagram_source",
        "phone_source",
    }

    updates = {
        key: value
        for key, value in fields.items()
        if key in allowed
    }

    if not updates:
        return

    updates["updated_at"] = now()

    assignments = ", ".join(
        f"{key} = ?" for key in updates
    )

    with connect() as con:
        con.execute(
            f"UPDATE leads SET {assignments} WHERE id = ?",
            (*updates.values(), lead_id),
        )


def dashboard_stats():
    leads = list_leads()

    return {
        "total": len(leads),
        "needs_research": sum(not x["research"] for x in leads),
        "pending": sum(
            x["approval_status"] == "Pending approval"
            for x in leads
        ),
        "interested": sum(
            x["status"] == "Interested"
            for x in leads
        ),
    }


def export_leads_csv():
    rows = list_leads()
    output = io.StringIO()

    fields = [
        "id", "name", "business_type", "website",
        "score_breakdown", "instagram", "email",
        "source", "notes", "lead_score", "status",
        "approval_status", "send_status", "sent_at",
        "gmail_message_id", "created_at","phone",
"email_source",
"instagram_source",
"phone_source",
    ]

    writer = csv.DictWriter(
        output,
        fieldnames=fields,
        extrasaction="ignore",
    )

    writer.writeheader()
    writer.writerows(rows)

    return output.getvalue()


# --------------------------------------------------
# GMAIL SEND TRACKING
# --------------------------------------------------

def claim_email_send(lead_id, recipient, subject):
    """
    Atomically reserve an approved email for sending.
    Prevents two app sessions from sending it simultaneously.
    """

    stamp = now()

    with connect() as con:
        con.execute("BEGIN IMMEDIATE")

        lead = con.execute(
            "SELECT * FROM leads WHERE id = ?",
            (lead_id,),
        ).fetchone()

        if not lead:
            raise ValueError("Prospect does not exist.")

        if lead["approval_status"] != "Approved":
            raise ValueError("Only approved drafts can be sent.")

        channel = lead["draft_channel"]

        if channel and channel != "email":
            raise ValueError("This prospect does not have an email draft selected.")

        if not lead["draft_email"]:
            raise ValueError("Email draft is empty.")

        if lead["send_status"] in ("sent", "sending"):
            raise ValueError(
                f"Email cannot be sent. Current state: {lead['send_status']}."
            )

        con.execute("""
            UPDATE leads
            SET send_status = 'sending',
                send_recipient = ?,
                send_subject = ?,
                send_error = NULL,
                updated_at = ?
            WHERE id = ?
        """, (recipient, subject, stamp, lead_id))

    return True


def complete_email_send(lead_id, message_id):
    stamp = now()

    with connect() as con:
        con.execute("""
            UPDATE leads
            SET send_status = 'sent',
                sent_at = ?,
                gmail_message_id = ?,
                send_error = NULL,
                status = 'Contacted',
                approval_status = 'Sent',
                updated_at = ?
            WHERE id = ? AND send_status = 'sending'
        """, (stamp, message_id, stamp, lead_id))


def fail_email_send(lead_id, error):
    stamp = now()

    with connect() as con:
        con.execute("""
            UPDATE leads
            SET send_status = 'failed',
                send_error = ?,
                updated_at = ?
            WHERE id = ? AND send_status = 'sending'
        """, (str(error)[:2000], stamp, lead_id))


# --------------------------------------------------
# RESEARCH QUEUE
# --------------------------------------------------

def enqueue_research(lead_id):
    stamp = now()

    with connect() as con:
        lead = con.execute(
            "SELECT id FROM leads WHERE id = ?",
            (lead_id,),
        ).fetchone()

        if not lead:
            raise ValueError("Prospect does not exist.")

        try:
            con.execute("""
                INSERT INTO research_jobs (
                    lead_id, status, created_at, updated_at
                )
                VALUES (?, 'queued', ?, ?)
            """, (lead_id, stamp, stamp))

        except sqlite3.IntegrityError:
            return False

    return True


def claim_next_research_job():
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")

        job = con.execute("""
            SELECT * FROM research_jobs
            WHERE status = 'queued'
            ORDER BY created_at ASC, id ASC
            LIMIT 1
        """).fetchone()

        if not job:
            return None

        stamp = now()

        con.execute("""
            UPDATE research_jobs
            SET status = 'running',
                started_at = ?,
                updated_at = ?
            WHERE id = ? AND status = 'queued'
        """, (stamp, stamp, job["id"]))

        updated_job = con.execute(
            "SELECT * FROM research_jobs WHERE id = ?",
            (job["id"],),
        ).fetchone()

        return dict(updated_job)


def finish_research_job(job_id, status, error=None):
    if status not in ("completed", "failed"):
        raise ValueError("Invalid research job status.")

    stamp = now()

    with connect() as con:
        con.execute("""
            UPDATE research_jobs
            SET status = ?,
                error = ?,
                finished_at = ?,
                updated_at = ?
            WHERE id = ?
        """, (status, error, stamp, stamp, job_id))


def list_research_jobs(limit=50):
    with connect() as con:
        rows = con.execute("""
            SELECT
                research_jobs.*,
                leads.name AS lead_name
            FROM research_jobs
            JOIN leads ON leads.id = research_jobs.lead_id
            ORDER BY research_jobs.created_at DESC
            LIMIT ?
        """, (limit,)).fetchall()

    return [dict(row) for row in rows]


def reset_interrupted_research_jobs():
    stamp = now()

    with connect() as con:
        con.execute("""
            UPDATE research_jobs
            SET status = 'queued',
                started_at = NULL,
                updated_at = ?
            WHERE status = 'running'
        """, (stamp,))
