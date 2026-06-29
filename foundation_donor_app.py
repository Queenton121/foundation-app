"""
Foundation Donor Management System (System #6)
Tracks donors, donations, sponsorships, and grants.
Integrates with the main revenue dashboard (System #1).
"""

import streamlit as st
import sqlite3
import csv
import io
import os
import json
import base64
from datetime import datetime, date, timedelta
from dateutil.relativedelta import relativedelta
from cryptography.fernet import Fernet
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────
DB_PATH = "revenue_tracker.db"
KEY_FILE = "foundation_fernet.key"
FOUNDATION_NAME = "The Foundation"
FOUNDATION_ADDRESS = "123 Mission Drive, Kampala, Uganda"
FOUNDATION_EMAIL = "foundation@example.org"
FOUNDATION_PHONE = "+256 700 000000"
FOUNDATION_TAX_ID = "TAX-2024-FOUND-001"

REVENUE_TARGET = 2583.0   # monthly target by Month 24
MONTH_24_DATE = date.today().replace(day=1) + relativedelta(months=24)


# ─────────────────────────────────────────────
# ENCRYPTION HELPERS
# ─────────────────────────────────────────────

def get_or_create_key() -> bytes:
    """Load existing Fernet key or create and persist a new one."""
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, "rb") as f:
            return f.read()
    key = Fernet.generate_key()
    with open(KEY_FILE, "wb") as f:
        f.write(key)
    return key


def encrypt_field(value: str) -> str:
    """Encrypt a string field; returns base64-encoded ciphertext."""
    if not value:
        return ""
    f = Fernet(get_or_create_key())
    return f.encrypt(value.encode()).decode()


def decrypt_field(token: str) -> str:
    """Decrypt a Fernet-encrypted field; returns plaintext."""
    if not token:
        return ""
    try:
        f = Fernet(get_or_create_key())
        return f.decrypt(token.encode()).decode()
    except Exception:
        return "[decryption error]"


# ─────────────────────────────────────────────
# DATABASE HELPERS
# ─────────────────────────────────────────────

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_foundation_tables():
    """Create foundation tables if they do not exist."""
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS foundation_donors (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT    NOT NULL,
            email_enc       TEXT,
            phone_enc       TEXT,
            donor_type      TEXT    DEFAULT 'individual',  -- individual | corporate
            recurring       INTEGER DEFAULT 0,             -- 1 = yes
            recurring_amount REAL   DEFAULT 0,
            recurring_day   INTEGER DEFAULT 1,             -- day of month
            notes           TEXT,
            created_at      TEXT    DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS foundation_donations (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_id    INTEGER NOT NULL REFERENCES foundation_donors(id),
            amount      REAL    NOT NULL,
            currency    TEXT    DEFAULT 'USD',
            donation_date TEXT  NOT NULL,
            method      TEXT    DEFAULT 'bank_transfer',
            campaign    TEXT,
            notes       TEXT,
            receipt_no  TEXT,
            created_at  TEXT    DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS foundation_sponsorships (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            sponsor_name    TEXT    NOT NULL,
            contact_name    TEXT,
            amount          REAL    NOT NULL,
            start_date      TEXT    NOT NULL,
            end_date        TEXT,
            tier            TEXT    DEFAULT 'Silver',  -- Bronze|Silver|Gold|Platinum
            deliverables    TEXT,
            notes           TEXT,
            created_at      TEXT    DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS foundation_grants (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            grantor         TEXT    NOT NULL,
            total_amount    REAL    NOT NULL,
            start_date      TEXT    NOT NULL,
            end_date        TEXT    NOT NULL,
            disbursement    TEXT    DEFAULT 'monthly',  -- monthly|quarterly|lump_sum
            purpose         TEXT,
            notes           TEXT,
            created_at      TEXT    DEFAULT (datetime('now'))
        );
        """)


# ─────────────────────────────────────────────
# CORE FUNCTIONS
# ─────────────────────────────────────────────

def add_donor(name, email, phone, donor_type, recurring, recurring_amount,
              recurring_day, notes):
    """Insert a new donor with encrypted PII."""
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO foundation_donors
               (name, email_enc, phone_enc, donor_type, recurring,
                recurring_amount, recurring_day, notes)
               VALUES (?,?,?,?,?,?,?,?)""",
            (name, encrypt_field(email), encrypt_field(phone),
             donor_type, int(recurring), recurring_amount, recurring_day, notes)
        )
    return True


def add_donation(donor_id, amount, currency, donation_date, method,
                 campaign, notes):
    """Record a donation and refresh Foundation revenue for the month."""
    receipt_no = f"REC-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO foundation_donations
               (donor_id, amount, currency, donation_date, method,
                campaign, notes, receipt_no)
               VALUES (?,?,?,?,?,?,?,?)""",
            (donor_id, amount, currency, str(donation_date),
             method, campaign, notes, receipt_no)
        )
    update_foundation_revenue()
    return receipt_no


def add_sponsorship(sponsor_name, contact_name, amount, start_date,
                    end_date, tier, deliverables, notes):
    """Record a sponsorship and refresh Foundation revenue."""
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO foundation_sponsorships
               (sponsor_name, contact_name, amount, start_date, end_date,
                tier, deliverables, notes)
               VALUES (?,?,?,?,?,?,?,?)""",
            (sponsor_name, contact_name, amount, str(start_date),
             str(end_date) if end_date else None, tier, deliverables, notes)
        )
    update_foundation_revenue()
    return True


def add_grant(grantor, total_amount, start_date, end_date,
              disbursement, purpose, notes):
    """Record a grant and refresh Foundation revenue."""
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO foundation_grants
               (grantor, total_amount, start_date, end_date,
                disbursement, purpose, notes)
               VALUES (?,?,?,?,?,?,?)""",
            (grantor, total_amount, str(start_date), str(end_date),
             disbursement, purpose, notes)
        )
    update_foundation_revenue()
    return True


def amortize_grant(grant_id: int) -> list[dict]:
    """
    Return a list of monthly amortized amounts for a grant.
    Each entry: {month: 'YYYY-MM', amount: float}
    """
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM foundation_grants WHERE id=?", (grant_id,)
        ).fetchone()
    if not row:
        return []

    start = date.fromisoformat(row["start_date"])
    end   = date.fromisoformat(row["end_date"])
    total = row["total_amount"]
    disb  = row["disbursement"]

    schedule = []
    cursor = start.replace(day=1)

    if disb == "lump_sum":
        schedule.append({"month": cursor.strftime("%Y-%m"), "amount": total})
        return schedule

    months = 0
    tmp = cursor
    while tmp <= end.replace(day=1):
        months += 1
        tmp += relativedelta(months=1)

    if disb == "monthly":
        monthly = round(total / months, 2) if months else 0
        tmp = cursor
        while tmp <= end.replace(day=1):
            schedule.append({"month": tmp.strftime("%Y-%m"), "amount": monthly})
            tmp += relativedelta(months=1)
    elif disb == "quarterly":
        quarterly = round(total / max(1, months // 3), 2)
        tmp = cursor
        while tmp <= end.replace(day=1):
            if (tmp.month - start.month) % 3 == 0:
                schedule.append({"month": tmp.strftime("%Y-%m"), "amount": quarterly})
            tmp += relativedelta(months=1)

    return schedule


def _get_monthly_foundation_total(year: int, month: int) -> float:
    """Sum all Foundation income for a given YYYY-MM."""
    ym = f"{year:04d}-{month:02d}"
    total = 0.0
    with get_conn() as conn:
        # Donations
        row = conn.execute(
            "SELECT COALESCE(SUM(amount),0) as s FROM foundation_donations "
            "WHERE strftime('%Y-%m', donation_date)=?", (ym,)
        ).fetchone()
        total += row["s"]

        # Sponsorships active this month
        row = conn.execute(
            "SELECT COALESCE(SUM(amount),0) as s FROM foundation_sponsorships "
            "WHERE strftime('%Y-%m', start_date)<=? "
            "  AND (end_date IS NULL OR strftime('%Y-%m', end_date)>=?)",
            (ym, ym)
        ).fetchone()
        total += row["s"]

        # Grants – amortize each grant
        grants = conn.execute("SELECT id FROM foundation_grants").fetchall()
    for g in grants:
        for entry in amortize_grant(g["id"]):
            if entry["month"] == ym:
                total += entry["amount"]

    return round(total, 2)


def update_foundation_revenue():
    """
    Upsert Foundation revenue into revenue_by_company for the current month.
    Checks first; updates if exists, inserts if not.
    """
    today = date.today()
    ym = today.strftime("%Y-%m")
    total = _get_monthly_foundation_total(today.year, today.month)

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM revenue_by_company "
            "WHERE company=? AND strftime('%Y-%m', date)=?",
            ("Foundation", ym)
        ).fetchone()

        if existing:
            conn.execute(
                "UPDATE revenue_by_company SET amount=? WHERE id=?",
                (total, existing["id"])
            )
        else:
            conn.execute(
                "INSERT INTO revenue_by_company (company, amount, date) VALUES (?,?,?)",
                ("Foundation", total, today.strftime("%Y-%m-01"))
            )


def get_recurring_due_next_7_days() -> list[dict]:
    """
    Return donors whose recurring monthly donation is due in the next 7 days.
    Compares donor.recurring_day against upcoming dates.
    """
    today = date.today()
    upcoming_days = {(today + timedelta(days=i)).day for i in range(7)}
    results = []
    with get_conn() as conn:
        donors = conn.execute(
            "SELECT * FROM foundation_donors WHERE recurring=1"
        ).fetchall()
    for d in donors:
        if d["recurring_day"] in upcoming_days:
            results.append({
                "id":             d["id"],
                "name":           d["name"],
                "email":          decrypt_field(d["email_enc"]),
                "phone":          decrypt_field(d["phone_enc"]),
                "amount":         d["recurring_amount"],
                "due_day":        d["recurring_day"],
            })
    return results


# ─────────────────────────────────────────────
# PDF RECEIPT GENERATOR
# ─────────────────────────────────────────────

def generate_receipt_pdf(donation_id: int) -> bytes:
    """
    Build a branded PDF receipt for a donation.
    Returns raw bytes of the PDF.
    """
    with get_conn() as conn:
        don = conn.execute(
            "SELECT d.*, dn.name as donor_name, dn.email_enc "
            "FROM foundation_donations d "
            "JOIN foundation_donors dn ON d.donor_id=dn.id "
            "WHERE d.id=?", (donation_id,)
        ).fetchone()
    if not don:
        return b""

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )
    styles = getSampleStyleSheet()
    brand_blue = colors.HexColor("#1a3a5c")
    brand_gold = colors.HexColor("#c9a84c")

    title_style = ParagraphStyle(
        "FoundTitle",
        parent=styles["Title"],
        textColor=brand_blue,
        fontSize=22,
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "FoundSub",
        parent=styles["Normal"],
        textColor=colors.grey,
        fontSize=9,
        spaceAfter=2,
    )
    label_style = ParagraphStyle(
        "Label",
        parent=styles["Normal"],
        textColor=colors.grey,
        fontSize=8,
        spaceAfter=1,
    )
    value_style = ParagraphStyle(
        "Value",
        parent=styles["Normal"],
        fontSize=10,
        spaceAfter=6,
    )
    amount_style = ParagraphStyle(
        "Amount",
        parent=styles["Normal"],
        fontSize=28,
        textColor=brand_blue,
        spaceAfter=4,
    )

    story = []

    # Header
    story.append(Paragraph(FOUNDATION_NAME, title_style))
    story.append(Paragraph(FOUNDATION_ADDRESS, sub_style))
    story.append(Paragraph(
        f"{FOUNDATION_EMAIL}  |  {FOUNDATION_PHONE}  |  Tax ID: {FOUNDATION_TAX_ID}",
        sub_style
    ))
    story.append(HRFlowable(width="100%", thickness=2, color=brand_gold, spaceAfter=12))

    story.append(Paragraph("DONATION RECEIPT", ParagraphStyle(
        "RTitle",
        parent=styles["Heading1"],
        textColor=brand_blue,
        fontSize=14,
        spaceAfter=8,
    )))

    # Details table
    donor_email = decrypt_field(don["email_enc"])
    details = [
        ["Receipt No.", don["receipt_no"]],
        ["Date Issued", date.today().strftime("%B %d, %Y")],
        ["Donation Date", don["donation_date"]],
        ["Donor Name", don["donor_name"]],
        ["Donor Email", donor_email],
        ["Payment Method", don["method"].replace("_", " ").title()],
        ["Campaign", don["campaign"] or "General Fund"],
    ]
    tbl = Table(details, colWidths=[1.8 * inch, 4.5 * inch])
    tbl.setStyle(TableStyle([
        ("FONTNAME",    (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE",    (0, 0), (-1, -1), 9),
        ("TEXTCOLOR",  (0, 0), (0, -1), colors.grey),
        ("TEXTCOLOR",  (1, 0), (1, -1), colors.black),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("LINEBELOW",     (0, -1), (-1, -1), 0.5, colors.lightgrey),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 16))

    # Amount box
    story.append(HRFlowable(width="100%", thickness=1, color=colors.lightgrey))
    story.append(Spacer(1, 8))
    story.append(Paragraph("DONATION AMOUNT", label_style))
    story.append(Paragraph(
        f"{don['currency']} {don['amount']:,.2f}", amount_style
    ))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.lightgrey))

    story.append(Spacer(1, 20))
    story.append(Paragraph(
        "Thank you for your generous contribution. This receipt serves as official "
        "acknowledgement of your tax-deductible donation to " + FOUNDATION_NAME + ". "
        "No goods or services were provided in exchange for this donation.",
        ParagraphStyle("Footer", parent=styles["Normal"], fontSize=9, textColor=colors.grey)
    ))

    doc.build(story)
    return buffer.getvalue()


# ─────────────────────────────────────────────
# CSV EXPORT
# ─────────────────────────────────────────────

def export_donors_csv() -> str:
    """Return CSV string of all donors + donation totals (PII decrypted)."""
    with get_conn() as conn:
        donors = conn.execute("SELECT * FROM foundation_donors").fetchall()
        donations = conn.execute(
            "SELECT donor_id, COUNT(*) as cnt, SUM(amount) as total "
            "FROM foundation_donations GROUP BY donor_id"
        ).fetchall()

    totals = {r["donor_id"]: (r["cnt"], r["total"]) for r in donations}

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID", "Name", "Email", "Phone", "Type", "Recurring",
        "Recurring Amount", "Recurring Day", "Total Donations", "Total Amount", "Notes", "Created"
    ])
    for d in donors:
        cnt, tot = totals.get(d["id"], (0, 0.0))
        writer.writerow([
            d["id"], d["name"],
            decrypt_field(d["email_enc"]),
            decrypt_field(d["phone_enc"]),
            d["donor_type"],
            "Yes" if d["recurring"] else "No",
            d["recurring_amount"],
            d["recurring_day"],
            cnt, round(tot or 0, 2),
            d["notes"], d["created_at"],
        ])
    return buf.getvalue()


def export_donations_csv() -> str:
    """Return CSV string of all donations."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT don.*, dn.name as donor_name "
            "FROM foundation_donations don "
            "JOIN foundation_donors dn ON don.donor_id=dn.id "
            "ORDER BY donation_date DESC"
        ).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID", "Receipt No", "Donor", "Amount", "Currency",
        "Date", "Method", "Campaign", "Notes"
    ])
    for r in rows:
        writer.writerow([
            r["id"], r["receipt_no"], r["donor_name"], r["amount"],
            r["currency"], r["donation_date"], r["method"],
            r["campaign"], r["notes"]
        ])
    return buf.getvalue()


# ─────────────────────────────────────────────
# DASHBOARD METRICS
# ─────────────────────────────────────────────

def get_dashboard_metrics() -> dict:
    today = date.today()
    ym = today.strftime("%Y-%m")

    with get_conn() as conn:
        total_donors = conn.execute(
            "SELECT COUNT(*) as c FROM foundation_donors"
        ).fetchone()["c"]

        recurring_donors = conn.execute(
            "SELECT COUNT(*) as c FROM foundation_donors WHERE recurring=1"
        ).fetchone()["c"]

        donations_this_month = conn.execute(
            "SELECT COALESCE(SUM(amount),0) as s FROM foundation_donations "
            "WHERE strftime('%Y-%m', donation_date)=?", (ym,)
        ).fetchone()["s"]

        sponsorships_active = conn.execute(
            "SELECT COALESCE(SUM(amount),0) as s FROM foundation_sponsorships "
            "WHERE strftime('%Y-%m', start_date)<=? "
            "  AND (end_date IS NULL OR strftime('%Y-%m', end_date)>=?)",
            (ym, ym)
        ).fetchone()["s"]

        total_grants = conn.execute(
            "SELECT COALESCE(SUM(total_amount),0) as s FROM foundation_grants"
        ).fetchone()["s"]

        grant_ids = conn.execute("SELECT id FROM foundation_grants").fetchall()

    grants_this_month = sum(
        entry["amount"]
        for gid in grant_ids
        for entry in amortize_grant(gid["id"])
        if entry["month"] == ym
    )

    total_this_month = round(
        donations_this_month + sponsorships_active + grants_this_month, 2
    )

    return {
        "total_donors":        total_donors,
        "recurring_donors":    recurring_donors,
        "donations_month":     round(donations_this_month, 2),
        "sponsorships_month":  round(sponsorships_active, 2),
        "grants_month":        round(grants_this_month, 2),
        "total_this_month":    total_this_month,
        "target":              REVENUE_TARGET,
        "pct_to_target":       min(100, round(total_this_month / REVENUE_TARGET * 100, 1)),
        "total_grants_awarded": round(total_grants, 2),
    }


# ─────────────────────────────────────────────
# STREAMLIT UI
# ─────────────────────────────────────────────

def run():
    init_foundation_tables()

    st.title("🏛️ Foundation Donor Management")
    st.markdown("Track donations, sponsorships, grants, and receipts.")

    tabs = st.tabs([
        "📊 Dashboard",
        "👥 Donors",
        "💰 Donations",
        "🤝 Sponsorships",
        "📜 Grants",
        "🔔 Reminders",
        "📁 Export",
    ])

    # ── TAB 0: DASHBOARD ─────────────────────
    with tabs[0]:
        m = get_dashboard_metrics()

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Donors", m["total_donors"])
        col2.metric("Recurring Donors", m["recurring_donors"])
        col3.metric("Monthly Revenue", f"${m['total_this_month']:,.2f}")
        col4.metric("Target Progress", f"{m['pct_to_target']}%")

        st.markdown("---")
        st.subheader("Revenue Breakdown — This Month")
        st.markdown(
            f"**Donations (X)** = ${m['donations_month']:,.2f} &nbsp;+&nbsp; "
            f"**Sponsorships (Y)** = ${m['sponsorships_month']:,.2f} &nbsp;+&nbsp; "
            f"**Grants ($Z)** = ${m['grants_month']:,.2f} &nbsp;= &nbsp;"
            f"**Total ${m['total_this_month']:,.2f}**"
        )

        progress = m["pct_to_target"] / 100
        st.progress(progress, text=f"${m['total_this_month']:,.2f} of ${REVENUE_TARGET:,.2f} target")

        st.info(
            f"**Month-24 Target:** ${REVENUE_TARGET:,.2f}/mo by "
            f"{MONTH_24_DATE.strftime('%B %Y')}  |  "
            f"**Total Grants Awarded:** ${m['total_grants_awarded']:,.2f}"
        )

    # ── TAB 1: DONORS ────────────────────────
    with tabs[1]:
        st.subheader("Add New Donor")
        with st.expander("➕ Add Donor", expanded=False):
            with st.form("donor_form"):
                name         = st.text_input("Full Name *")
                email        = st.text_input("Email (encrypted at rest)")
                phone        = st.text_input("Phone (encrypted at rest)")
                donor_type   = st.selectbox("Donor Type", ["individual", "corporate"])
                recurring    = st.checkbox("Recurring Donor?")
                rec_amount   = st.number_input("Recurring Amount (USD)", min_value=0.0, step=10.0)
                rec_day      = st.slider("Day of Month for Recurring", 1, 28, 1)
                notes        = st.text_area("Notes")
                submitted    = st.form_submit_button("Save Donor")
                if submitted:
                    if not name:
                        st.error("Name is required.")
                    else:
                        add_donor(name, email, phone, donor_type,
                                  recurring, rec_amount, rec_day, notes)
                        st.success(f"Donor '{name}' added.")

        st.subheader("All Donors")
        with get_conn() as conn:
            donors = conn.execute(
                "SELECT id, name, donor_type, recurring, recurring_amount, created_at "
                "FROM foundation_donors ORDER BY created_at DESC"
            ).fetchall()
        if donors:
            import pandas as pd
            df = pd.DataFrame([dict(r) for r in donors])
            df["recurring"] = df["recurring"].map({1: "✅", 0: "—"})
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No donors yet.")

    # ── TAB 2: DONATIONS ─────────────────────
    with tabs[2]:
        st.subheader("Record Donation")
        with get_conn() as conn:
            donors = conn.execute(
                "SELECT id, name FROM foundation_donors ORDER BY name"
            ).fetchall()
        donor_map = {d["name"]: d["id"] for d in donors}

        with st.expander("➕ Add Donation", expanded=False):
            if not donors:
                st.warning("Add at least one donor first.")
            else:
                with st.form("donation_form"):
                    donor_sel     = st.selectbox("Donor", list(donor_map.keys()))
                    amount        = st.number_input("Amount (USD) *", min_value=0.01, step=10.0)
                    currency      = st.selectbox("Currency", ["USD", "UGX", "EUR", "GBP", "KES"])
                    don_date      = st.date_input("Donation Date", value=date.today())
                    method        = st.selectbox("Payment Method",
                        ["bank_transfer", "mobile_money", "cash", "cheque", "stripe", "wise"])
                    campaign      = st.text_input("Campaign / Fund")
                    notes         = st.text_area("Notes")
                    submitted     = st.form_submit_button("Record Donation")
                    if submitted:
                        receipt_no = add_donation(
                            donor_map[donor_sel], amount, currency,
                            don_date, method, campaign, notes
                        )
                        st.success(f"Donation recorded. Receipt: **{receipt_no}**")

        st.subheader("Recent Donations")
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT don.id, don.receipt_no, dn.name as donor, don.amount, "
                "don.currency, don.donation_date, don.method, don.campaign "
                "FROM foundation_donations don "
                "JOIN foundation_donors dn ON don.donor_id=dn.id "
                "ORDER BY don.donation_date DESC LIMIT 50"
            ).fetchall()
        if rows:
            import pandas as pd
            df = pd.DataFrame([dict(r) for r in rows])
            st.dataframe(df, use_container_width=True, hide_index=True)

            st.subheader("📄 Generate Receipt PDF")
            with get_conn() as conn:
                receipts = conn.execute(
                    "SELECT don.id, don.receipt_no, dn.name as donor "
                    "FROM foundation_donations don "
                    "JOIN foundation_donors dn ON don.donor_id=dn.id "
                    "ORDER BY don.donation_date DESC LIMIT 50"
                ).fetchall()
            receipt_opts = {f"{r['receipt_no']} — {r['donor']}": r["id"] for r in receipts}
            sel = st.selectbox("Select Donation", list(receipt_opts.keys()))
            if st.button("Generate PDF Receipt"):
                pdf_bytes = generate_receipt_pdf(receipt_opts[sel])
                st.download_button(
                    label="⬇️ Download Receipt PDF",
                    data=pdf_bytes,
                    file_name=f"receipt_{sel.split(' ')[0]}.pdf",
                    mime="application/pdf",
                )
        else:
            st.info("No donations yet.")

    # ── TAB 3: SPONSORSHIPS ──────────────────
    with tabs[3]:
        st.subheader("Add Sponsorship")
        with st.expander("➕ Add Sponsorship", expanded=False):
            with st.form("sponsor_form"):
                sponsor_name  = st.text_input("Sponsor / Company Name *")
                contact_name  = st.text_input("Contact Person")
                amount        = st.number_input("Sponsorship Amount (USD) *", min_value=0.0, step=100.0)
                tier          = st.selectbox("Tier", ["Bronze", "Silver", "Gold", "Platinum"])
                start_date    = st.date_input("Start Date", value=date.today())
                end_date      = st.date_input("End Date", value=date.today().replace(year=date.today().year + 1))
                deliverables  = st.text_area("Deliverables / Benefits")
                notes         = st.text_area("Notes")
                submitted     = st.form_submit_button("Save Sponsorship")
                if submitted:
                    if not sponsor_name:
                        st.error("Sponsor name is required.")
                    else:
                        add_sponsorship(sponsor_name, contact_name, amount,
                                        start_date, end_date, tier, deliverables, notes)
                        st.success(f"Sponsorship from '{sponsor_name}' added.")

        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM foundation_sponsorships ORDER BY start_date DESC"
            ).fetchall()
        if rows:
            import pandas as pd
            st.dataframe(pd.DataFrame([dict(r) for r in rows]),
                         use_container_width=True, hide_index=True)
        else:
            st.info("No sponsorships yet.")

    # ── TAB 4: GRANTS ────────────────────────
    with tabs[4]:
        st.subheader("Add Grant")
        with st.expander("➕ Add Grant", expanded=False):
            with st.form("grant_form"):
                grantor       = st.text_input("Grantor / Foundation Name *")
                total_amount  = st.number_input("Total Grant Amount (USD) *", min_value=0.0, step=500.0)
                start_date    = st.date_input("Grant Start Date", value=date.today())
                end_date      = st.date_input("Grant End Date",
                    value=date.today() + relativedelta(years=1))
                disbursement  = st.selectbox("Disbursement Schedule",
                    ["monthly", "quarterly", "lump_sum"])
                purpose       = st.text_area("Purpose / Objectives")
                notes         = st.text_area("Notes")
                submitted     = st.form_submit_button("Save Grant")
                if submitted:
                    if not grantor:
                        st.error("Grantor name is required.")
                    else:
                        add_grant(grantor, total_amount, start_date,
                                  end_date, disbursement, purpose, notes)
                        st.success(f"Grant from '{grantor}' added.")

        with get_conn() as conn:
            grants = conn.execute(
                "SELECT * FROM foundation_grants ORDER BY start_date DESC"
            ).fetchall()
        if grants:
            import pandas as pd
            st.dataframe(pd.DataFrame([dict(r) for r in grants]),
                         use_container_width=True, hide_index=True)

            st.subheader("Grant Amortization Schedule")
            grant_opts = {f"#{g['id']} — {g['grantor']}": g["id"] for g in grants}
            sel = st.selectbox("Select Grant", list(grant_opts.keys()))
            schedule = amortize_grant(grant_opts[sel])
            if schedule:
                st.dataframe(pd.DataFrame(schedule), use_container_width=True, hide_index=True)
        else:
            st.info("No grants yet.")

    # ── TAB 5: REMINDERS ─────────────────────
    with tabs[5]:
        st.subheader("🔔 Recurring Donations Due in Next 7 Days")
        st.caption(
            "Data structure is Stripe/Wise-ready — export as JSON or pass directly to webhook."
        )
        due = get_recurring_due_next_7_days()
        if due:
            import pandas as pd
            st.dataframe(pd.DataFrame(due), use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Export as JSON (Stripe/Wise ready)",
                data=json.dumps(due, indent=2),
                file_name="recurring_due.json",
                mime="application/json",
            )
        else:
            st.success("No recurring donations due in the next 7 days.")

    # ── TAB 6: EXPORT ────────────────────────
    with tabs[6]:
        st.subheader("📁 CSV Export for Board Reporting & Grant Applications")
        col1, col2 = st.columns(2)
        with col1:
            donors_csv = export_donors_csv()
            st.download_button(
                "⬇️ Download Donors CSV",
                data=donors_csv,
                file_name=f"donors_{date.today()}.csv",
                mime="text/csv",
            )
        with col2:
            donations_csv = export_donations_csv()
            st.download_button(
                "⬇️ Download Donations CSV",
                data=donations_csv,
                file_name=f"donations_{date.today()}.csv",
                mime="text/csv",
            )


if __name__ == "__main__":
    run()
