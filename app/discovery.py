
import json
import logging
import re
import sqlite3
import time
import urllib.parse
import urllib.request

from datetime import datetime, timedelta, timezone

from app.db import DB_PATH, init_db, now

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "AcquisitionOS/1.0 (personal business research tool)"
BBOX = "12.75,77.45,13.15,77.75"
PROVIDER = "OpenStreetMap"

TARGETS = [
    ("Fitness studios", "Fitness studio", "fitness"),
    ("Dental clinics", "Dental clinic", "dental"),
    ("Marketing agencies", "Marketing agency", "agency"),
]


def connect():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_discovery():
    init_db()

    with connect() as con:
        columns = [
            row["name"]
            for row in con.execute("PRAGMA table_info(leads)").fetchall()
        ]

        if "source_url" not in columns:
            con.execute("ALTER TABLE leads ADD COLUMN source_url TEXT")

        con.executescript("""
            CREATE TABLE IF NOT EXISTS discovery_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                query_type TEXT NOT NULL,
                location TEXT NOT NULL,
                enabled INTEGER DEFAULT 1,
                interval_hours INTEGER DEFAULT 24,
                max_results INTEGER DEFAULT 50,
                last_run_at TEXT,
                next_run_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(query_type, location)
            );

            CREATE TABLE IF NOT EXISTS discovery_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_id INTEGER,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                found_count INTEGER DEFAULT 0,
                added_count INTEGER DEFAULT 0,
                duplicate_count INTEGER DEFAULT 0,
                error TEXT,
                FOREIGN KEY(target_id) REFERENCES discovery_targets(id)
            );

            CREATE TABLE IF NOT EXISTS discovery_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                external_id TEXT NOT NULL,
                source_url TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(provider, external_id)
            );

            CREATE INDEX IF NOT EXISTS idx_discovery_due
            ON discovery_targets(enabled, next_run_at);
        """)

        for name, category, query_type in TARGETS:
            con.execute("""
                INSERT OR IGNORE INTO discovery_targets
                (name, category, query_type, location, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                name,
                category,
                query_type,
                "Bengaluru, Karnataka, India",
                now(),
                now(),
            ))

        con.commit()


def build_overpass_query(query_type, max_results):
    limit = max(1, min(int(max_results), 100))

    filters = {
        "fitness": """
            node["leisure"="fitness_centre"]({bbox});
            way["leisure"="fitness_centre"]({bbox});
            relation["leisure"="fitness_centre"]({bbox});

            node["leisure"="sports_centre"]({bbox});
            way["leisure"="sports_centre"]({bbox});

            node["sport"="fitness"]({bbox});
            way["sport"="fitness"]({bbox});
        """,

        "dental": """
            node["amenity"="dentist"]({bbox});
            way["amenity"="dentist"]({bbox});
            relation["amenity"="dentist"]({bbox});

            node["healthcare"="dentist"]({bbox});
            way["healthcare"="dentist"]({bbox});
        """,

        "agency": """
            node["office"="advertising_agency"]({bbox});
            way["office"="advertising_agency"]({bbox});

            node["office"="marketing"]({bbox});
            way["office"="marketing"]({bbox});

            node["office"="company"]
                ["name"~"marketing|digital|advertising|branding|media|SEO",i]
                ({bbox});

            way["office"="company"]
                ["name"~"marketing|digital|advertising|branding|media|SEO",i]
                ({bbox});
        """,
    }

    if query_type not in filters:
        raise ValueError(f"Unsupported target: {query_type}")

    body = f"""
    [out:json][timeout:45];
    (
        {filters[query_type].format(bbox=BBOX)}
    );
    out center tags {limit};
    """

    return body


def fetch_overpass(query):
    data = urllib.parse.urlencode({"data": query}).encode()

    request = urllib.request.Request(
        OVERPASS_URL,
        data=data,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def extract_businesses(data):
    businesses = []

    for item in data.get("elements", []):
        tags = item.get("tags", {})
        name = tags.get("name")

        if not name:
            continue

        website = (
            tags.get("website")
            or tags.get("contact:website")
            or ""
        )

        email = (
            tags.get("email")
            or tags.get("contact:email")
            or ""
        )

        phone = (
            tags.get("phone")
            or tags.get("contact:phone")
            or ""
        )

        address_parts = [
            tags.get("addr:housenumber"),
            tags.get("addr:street"),
            tags.get("addr:suburb"),
            tags.get("addr:city"),
        ]

        address = ", ".join(
            part for part in address_parts if part
        )

        external_id = f"{item['type']}/{item['id']}"

        businesses.append({
            "name": name.strip(),
            "website": website.strip(),
            "email": email.strip(),
            "phone": phone.strip(),
            "address": address,
            "external_id": external_id,
            "source_url": (
                f"https://www.openstreetmap.org/{external_id}"
            ),
        })

    return businesses


def normalize_name(value):
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def normalize_domain(value):
    value = (value or "").strip().lower()

    if not value:
        return ""

    value = re.sub(r"^https?://", "", value)
    value = value.split("/")[0]
    value = value.removeprefix("www.")

    return value


def is_duplicate(con, business):
    existing_source = con.execute("""
        SELECT id FROM discovery_sources
        WHERE provider = ? AND external_id = ?
    """, (PROVIDER, business["external_id"])).fetchone()

    if existing_source:
        return True

    domain = normalize_domain(business["website"])

    if domain:
        existing_domain = con.execute("""
            SELECT website FROM leads
            WHERE website IS NOT NULL AND website != ''
        """).fetchall()

        if any(
            normalize_domain(row["website"]) == domain
            for row in existing_domain
        ):
            return True

    name = normalize_name(business["name"])

    existing_names = con.execute("""
            SELECT name, website FROM leads
        """).fetchall()

    return any(
        normalize_name(row["name"]) == name
        for row in existing_names
    )


def save_business(con, business, category):
    cursor = con.execute("""
        INSERT INTO leads (
            name,
            business_type,
            website,
            email,
            source,
            source_url,
            notes,
            status,
            approval_status,
            created_at,
            updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        business["name"],
        category,
        business["website"],
        business["email"],
        PROVIDER,
        business["source_url"],
        (
            f"Discovered through OpenStreetMap. "
            f"Address: {business['address'] or 'Not listed'}. "
            f"Phone: {business['phone'] or 'Not listed'}."
        ),
        "New",
        "Not drafted",
        now(),
        now(),
    ))

    lead_id = cursor.lastrowid

    con.execute("""
        INSERT INTO discovery_sources (
            lead_id, provider, external_id, source_url, created_at
        )
        VALUES (?, ?, ?, ?, ?)
    """, (
        lead_id,
        PROVIDER,
        business["external_id"],
        business["source_url"],
        now(),
    ))

    timestamp = now()

    con.execute("""
    INSERT INTO research_jobs (
        lead_id,
        status,
        created_at,
        updated_at
    )
    VALUES (?, 'queued', ?, ?)
""", (lead_id, timestamp, timestamp))

    return lead_id


def run_discovery_target(target_id):
    init_discovery()

    with connect() as con:
        target = con.execute("""
            SELECT * FROM discovery_targets WHERE id = ?
        """, (target_id,)).fetchone()

        if not target:
            raise ValueError("Discovery target not found.")

        run_cursor = con.execute("""
            INSERT INTO discovery_runs
            (target_id, started_at, status)
            VALUES (?, ?, 'running')
        """, (target_id, now()))

        run_id = run_cursor.lastrowid
        con.commit()

    try:
        query = build_overpass_query(
            target["query_type"],
            target["max_results"],
        )

        response = fetch_overpass(query)
        businesses = extract_businesses(response)

        added = 0
        duplicates = 0

        with connect() as con:
            for business in businesses:
                if is_duplicate(con, business):
                    duplicates += 1
                    continue

                save_business(con, business, target["category"])
                added += 1

            finished = now()
            next_run = (
                datetime.now(timezone.utc)
                + timedelta(hours=target["interval_hours"])
            ).isoformat(timespec="seconds")

            con.execute("""
                UPDATE discovery_runs
                SET finished_at = ?,
                    status = 'completed',
                    found_count = ?,
                    added_count = ?,
                    duplicate_count = ?
                WHERE id = ?
            """, (
                finished,
                len(businesses),
                added,
                duplicates,
                run_id,
            ))

            con.execute("""
                UPDATE discovery_targets
                SET last_run_at = ?,
                    next_run_at = ?,
                    updated_at = ?
                WHERE id = ?
            """, (finished, next_run, finished, target_id))

            con.commit()

        logging.info(
            "Discovery complete: %s | found=%s added=%s duplicates=%s",
            target["name"], len(businesses), added, duplicates,
        )

        return {
            "found": len(businesses),
            "added": added,
            "duplicates": duplicates,
        }

    except Exception as error:
        with connect() as con:
            retry_at = (
                datetime.now(timezone.utc)
                + timedelta(hours=24)
            ).isoformat(timespec="seconds")

            con.execute("""
                UPDATE discovery_runs
                SET finished_at = ?,
                    status = 'failed',
                    error = ?
                WHERE id = ?
            """, (
                now(),
                f"{type(error).__name__}: {error}",
                run_id,
            ))

            con.execute("""
                UPDATE discovery_targets
                SET last_run_at = ?,
                    next_run_at = ?
                WHERE id = ?
            """, (now(), retry_at, target_id))

            con.commit()

        raise


def list_targets():
    init_discovery()

    with connect() as con:
        return [
            dict(row)
            for row in con.execute("""
                SELECT * FROM discovery_targets ORDER BY id
            """).fetchall()
        ]


def update_target(target_id, **fields):
    allowed = {
        "enabled",
        "interval_hours",
        "max_results",
    }

    updates = {
        key: value
        for key, value in fields.items()
        if key in allowed
    }

    if not updates:
        return

    if "interval_hours" in updates:
        updates["interval_hours"] = max(
            24, min(int(updates["interval_hours"]), 720)
        )

    if "max_results" in updates:
        updates["max_results"] = max(
            1, min(int(updates["max_results"]), 100)
        )

    if "enabled" in updates:
        updates["enabled"] = int(bool(updates["enabled"]))

    updates["updated_at"] = now()

    assignments = ", ".join(
        f"{key} = ?" for key in updates
    )

    with connect() as con:
        con.execute(
            f"UPDATE discovery_targets SET {assignments} WHERE id = ?",
            (*updates.values(), target_id),
        )
        con.commit()


def list_runs(limit=30):
    init_discovery()

    with connect() as con:
        return [
            dict(row)
            for row in con.execute("""
                SELECT r.*, t.name AS target_name
                FROM discovery_runs r
                LEFT JOIN discovery_targets t ON t.id = r.target_id
                ORDER BY r.id DESC
                LIMIT ?
            """, (limit,)).fetchall()
        ]


def run_due_discoveries():
    targets = list_targets()

    current = datetime.now(timezone.utc)

    for target in targets:
        if not target["enabled"]:
            continue

        due = target["next_run_at"]

        if due:
            try:
                due_time = datetime.fromisoformat(due)
                if due_time > current:
                    continue
            except ValueError:
                pass

        try:
            run_discovery_target(target["id"])
        except Exception:
            logging.exception(
                "Discovery failed for %s", target["name"]
            )

        # Be considerate of the shared public Overpass service.
        time.sleep(10)
