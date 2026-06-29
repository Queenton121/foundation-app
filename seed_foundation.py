"""
seed_foundation.py
──────────────────
Populates the Foundation Donor Management system with realistic demo data:
  • 10 donors (mix of individual / corporate / recurring)
  • 20 donations  (spread over past 6 months)
  • 5 sponsorships (Bronze → Platinum)
  • 2 grants (amortized monthly over 12–18 months)

Run AFTER migrate_database.py:
    python migrate_database.py
    python seed_foundation.py
"""

import sqlite3
import os
import sys
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

# Allow importing encrypt_field from the main app module
sys.path.insert(0, os.path.dirname(__file__))

DB_PATH = "revenue_tracker.db"


# ── tiny inline encryptor so seed works standalone ───────────────────────────
def _encrypt(value: str) -> str:
    try:
        from foundation_donor_app import encrypt_field
        return encrypt_field(value)
    except Exception:
        # fallback: store plain-text if key not yet set up
        return value


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def seed():
    print("🌱  Seeding Foundation demo data…")

    conn = get_conn()
    conn.execute("PRAGMA foreign_keys=ON")

    # ── 1. DONORS ────────────────────────────────────────────────────────────
    donors = [
        # name,  email, phone, type, recurring, rec_amount, rec_day, notes
        ("Amara Nakamura",   "amara@email.com",       "+256701111001", "individual", 1,  50.0,  1,  "Monthly supporter since 2023"),
        ("BuildRight Corp",  "info@buildright.co.ug", "+256702222002", "corporate",  1, 300.0,  5,  "Corporate partner – CSR program"),
        ("James Okonkwo",    "james.o@gmail.com",     "+256703333003", "individual", 0,   0.0,  1,  "One-time major donor"),
        ("Fatima Al-Hassan", "fatima@ngo.org",         "+256704444004", "individual", 1, 100.0, 15, "Board-referred donor"),
        ("GreenPath Ltd",    "admin@greenpath.ug",    "+256705555005", "corporate",  0,   0.0,  1,  "Sponsorship also active"),
        ("David Mwangi",     "david.m@outlook.com",   "+256706666006", "individual", 1,  25.0, 20, "Student giving monthly"),
        ("Hope Foundation",  "grants@hopefound.org",  "+256707777007", "corporate",  0,   0.0,  1,  "Grant partner org"),
        ("Lena Petrova",     "lena.p@icloud.com",     "+256708888008", "individual", 1,  75.0, 10, "International diaspora donor"),
        ("TechVentures UG",  "csr@techventures.co",   "+256709999009", "corporate",  1, 200.0,  1,  "Tech sector sponsor"),
        ("Samuel Achiro",    "s.achiro@yahoo.com",    "+256700000010", "individual", 0,   0.0,  1,  "Occasional donor"),
    ]

    donor_ids = []
    for d in donors:
        cur = conn.execute(
            """INSERT OR IGNORE INTO foundation_donors
               (name, email_enc, phone_enc, donor_type, recurring,
                recurring_amount, recurring_day, notes)
               VALUES (?,?,?,?,?,?,?,?)""",
            (d[0], _encrypt(d[1]), _encrypt(d[2]), d[3], int(d[4]), d[5], d[6], d[7])
        )
        if cur.lastrowid:
            donor_ids.append(cur.lastrowid)
        else:
            # Already exists – fetch id
            row = conn.execute(
                "SELECT id FROM foundation_donors WHERE name=?", (d[0],)
            ).fetchone()
            donor_ids.append(row["id"])
    print(f"  ✅ {len(donor_ids)} donors ready.")

    # ── 2. DONATIONS ─────────────────────────────────────────────────────────
    today = date.today()
    donations = [
        # donor_idx, amount, currency, days_ago, method, campaign
        (0, 50.0,  "USD",   0,  "mobile_money", "General Fund"),
        (0, 50.0,  "USD",  30,  "mobile_money", "General Fund"),
        (0, 50.0,  "USD",  60,  "mobile_money", "General Fund"),
        (1, 300.0, "USD",   5,  "bank_transfer", "Corporate CSR"),
        (1, 300.0, "USD",  35,  "bank_transfer", "Corporate CSR"),
        (2, 500.0, "USD",  10,  "bank_transfer", "Education Fund"),
        (2, 750.0, "USD",  95,  "cheque",        "Health Campaign"),
        (3, 100.0, "USD",   2,  "stripe",         "General Fund"),
        (3, 100.0, "USD",  32,  "stripe",         "General Fund"),
        (4, 200.0, "UGX", 15,  "mobile_money",  "Community Outreach"),
        (5, 25.0,  "USD",   3,  "stripe",         "Youth Program"),
        (5, 25.0,  "USD",  33,  "stripe",         "Youth Program"),
        (5, 25.0,  "USD",  63,  "stripe",         "Youth Program"),
        (7, 75.0,  "USD",   7,  "wise",           "General Fund"),
        (7, 75.0,  "USD",  37,  "wise",           "General Fund"),
        (7, 75.0,  "USD",  67,  "wise",           "General Fund"),
        (8, 200.0, "USD",   1,  "bank_transfer",  "Tech Education"),
        (8, 200.0, "USD",  31,  "bank_transfer",  "Tech Education"),
        (9, 150.0, "USD",  45,  "cheque",         "Scholarship Fund"),
        (9,  80.0, "USD",  90,  "cash",           "General Fund"),
    ]

    from datetime import datetime as dt
    for don in donations:
        idx, amount, currency, days_ago, method, campaign = don
        don_date = today - timedelta(days=days_ago)
        receipt_no = f"REC-SEED-{dt.now().strftime('%Y%m%d%H%M%S%f')[:18]}"
        conn.execute(
            """INSERT INTO foundation_donations
               (donor_id, amount, currency, donation_date, method, campaign, receipt_no)
               VALUES (?,?,?,?,?,?,?)""",
            (donor_ids[idx], amount, currency, str(don_date), method, campaign, receipt_no)
        )
    print(f"  ✅ {len(donations)} donations inserted.")

    # ── 3. SPONSORSHIPS ───────────────────────────────────────────────────────
    sponsorships = [
        # sponsor, contact, amount, start_days_ago, end_days_future, tier, deliverables
        ("GreenPath Ltd",    "Sophia Green",  1200.0, 90, 275, "Gold",
         "Logo on website, 2 event mentions, quarterly report mention"),
        ("SafariNet UG",     "Kelvin Otieno", 500.0,  30, 335, "Silver",
         "Social media shoutout, newsletter feature"),
        ("MamaFund NGO",     "Grace Auma",    250.0,  15, 350, "Bronze",
         "Logo on printed materials"),
        ("TechVentures UG",  "CEO Office",   2000.0, 60, 305, "Platinum",
         "Naming rights to annual gala, 4 VIP seats, full page ad"),
        ("UgandaBank Corp",  "PR Department", 750.0, 10, 355, "Gold",
         "Blog post, event banner placement, social media campaign"),
    ]

    for s in sponsorships:
        sponsor, contact, amount, days_ago, days_future, tier, deliverables = s
        start = today - timedelta(days=days_ago)
        end   = today + timedelta(days=days_future)
        conn.execute(
            """INSERT INTO foundation_sponsorships
               (sponsor_name, contact_name, amount, start_date, end_date, tier, deliverables)
               VALUES (?,?,?,?,?,?,?)""",
            (sponsor, contact, amount, str(start), str(end), tier, deliverables)
        )
    print(f"  ✅ {len(sponsorships)} sponsorships inserted.")

    # ── 4. GRANTS ─────────────────────────────────────────────────────────────
    grants = [
        # grantor, total, start_months_ago, end_months_future, disbursement, purpose
        ("EU Development Fund",   12000.0, 6, 6,  "monthly",
         "Youth skills training and digital literacy programme across 3 districts"),
        ("Gates Foundation UG",   18000.0, 3, 15, "quarterly",
         "Community health worker support and maternal health data collection"),
    ]

    for g in grants:
        grantor, total, months_ago, months_future, disb, purpose = g
        start = today - relativedelta(months=months_ago)
        end   = today + relativedelta(months=months_future)
        conn.execute(
            """INSERT INTO foundation_grants
               (grantor, total_amount, start_date, end_date, disbursement, purpose)
               VALUES (?,?,?,?,?,?)""",
            (grantor, total, str(start), str(end), disb, purpose)
        )
    print(f"  ✅ {len(grants)} grants inserted.")

    conn.commit()
    conn.close()

    # ── 5. Refresh Foundation revenue for current month ───────────────────────
    try:
        from foundation_donor_app import update_foundation_revenue, init_foundation_tables
        init_foundation_tables()
        update_foundation_revenue()
        print("  ✅ revenue_by_company updated for current month.")
    except Exception as e:
        print(f"  ⚠️  Could not update revenue_by_company: {e}")

    print("\n🎉 Seed complete! Launch with:  streamlit run foundation_donor_app.py")


if __name__ == "__main__":
    seed()
