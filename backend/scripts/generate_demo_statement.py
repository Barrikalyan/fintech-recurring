"""Deterministic demo bank statement CSV generator for Smart Fintech Agent."""

import csv
from datetime import date, timedelta
from pathlib import Path
import random

BACKEND_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = BACKEND_DIR / "data" / "demo_statement.csv"

HEADERS = [
    "transaction_date",
    "transaction_description",
    "transaction_amount",
    "transaction_type",
    "transaction_reference",
    "currency",
]


def _subtract_months(anchor: date, months_back: int, day: int) -> date:
    total_months = anchor.year * 12 + (anchor.month - 1) - months_back
    year = total_months // 12
    month = (total_months % 12) + 1
    safe_day = min(day, 28)
    return date(year, month, safe_day)


def generate_demo_statement(output_path: Path = OUTPUT_PATH) -> dict[str, int]:
    """Generate a deterministic ~6-month CSV statement relative to today."""
    rng = random.Random(42)
    today = date.today()
    rows: list[list[str]] = []
    ref_seq = 1000

    def next_ref(prefix: str = "UTR") -> str:
        nonlocal ref_seq
        ref_seq += 1
        return f"{prefix}{today.year}{ref_seq}"

    netflix_variants = [
        "NETFLIX.COM*MUM",
        "NFLX SUBSCRIPTION",
        "UPI/DR/412345678901/NETFLIX COM/HDFC/netflix@ybl",
        "NETFLIX INDIA",
        "NFLX SUBSCRIPTION",
        "NETFLIX.COM*MUM",
    ]
    spotify_variants = [
        "ACH D- SPOTIFY INDIA-1234567",
        "SPOTIFY INDIA",
        "UPI/DR/998877665544/SPOTIFY/ICICI/spotify@okicici",
        "SPOTIFY PREMIUM",
        "ACH D- SPOTIFY INDIA-1234567",
        "SPOTIFY INDIA",
    ]
    google_one_variants = [
        "GOOGLE*GOOGLE ONE 100GB",
        "GOOGLE ONE STORAGE",
        "UPI/DR/554433221100/GOOGLE ONE/HDFC/google@okhdfcbank",
        "GOOGLE ONE STORAGE",
        "GOOGLE*GOOGLE ONE",
        "GOOGLE ONE 100GB",
    ]
    dropbox_variants = [
        "DROPBOX*SUBSCRIPTION",
        "DROPBOX PLUS PLAN",
        "DROPBOX*BILLING",
        "DROPBOX PLUS PLAN",
        "DROPBOX*SUBSCRIPTION",
        "DROPBOX PLUS PLAN",
    ]

    # 6 monthly cycles (5 months ago .. current month)
    for m_idx, months_ago in enumerate(range(5, -1, -1)):
        # Salary credit
        sal_date = _subtract_months(today, months_ago, 1)
        if sal_date <= today:
            rows.append([sal_date.isoformat(), "NEFT/ACME TECH PVT LTD SALARY", "85000.00", "credit", next_ref("NEFT"), "INR"])

        # Netflix monthly with price hike (199 -> 299 for last 2 months)
        nflx_date = _subtract_months(today, months_ago, 5)
        if nflx_date <= today:
            nflx_amt = "199.00" if m_idx < 4 else "299.00"
            rows.append([nflx_date.isoformat(), netflix_variants[m_idx], nflx_amt, "debit", "", "INR"])

        # Spotify monthly 119
        sp_date = _subtract_months(today, months_ago, 7)
        if sp_date <= today:
            rows.append([sp_date.isoformat(), spotify_variants[m_idx], "119.00", "debit", next_ref("ACH"), "INR"])

        # Overlapping cloud storage: Google One 130 + Dropbox 150
        g1_date = _subtract_months(today, months_ago, 10)
        if g1_date <= today:
            rows.append([g1_date.isoformat(), google_one_variants[m_idx], "130.00", "debit", "", "INR"])

        dbx_date = _subtract_months(today, months_ago, 12)
        if dbx_date <= today:
            rows.append([dbx_date.isoformat(), dropbox_variants[m_idx], "150.00", "debit", "", "INR"])

        # Utilities (Airtel & Tata Power)
        airtel_date = _subtract_months(today, months_ago, 15)
        if airtel_date <= today:
            rows.append([airtel_date.isoformat(), "UPI/DR/771122334455/AIRTEL BLACK/AXIS/airtel@okaxis", "999.00", "debit", next_ref("UPI"), "INR"])

        power_date = _subtract_months(today, months_ago, 19)
        if power_date <= today:
            power_amt = f"{1450 + rng.randint(50, 350):.2f}"
            rows.append([power_date.isoformat(), "NACH/TATA POWER BILL/5512", power_amt, "debit", next_ref("NACH"), "INR"])

        # Realistic non-recurring noise (~22 rows per month -> ~175-190 total rows)
        noise_merchants = [
            ("UPI/DR/112233445566/SWIGGY ORDER/HDFC/swiggy@ybl", 220, 680, True),
            ("UPI/DR/223344556677/ZOMATO FOOD/ICICI/zomato@okicici", 190, 740, True),
            ("POS/BLINKIT GROCERY EXPRESS/4532XXXXXXXX1234", 350, 1450, False),
            ("UPI/DR/334455667788/BIGBASKET RETAIL/SBI/bb@oksbi", 600, 2400, True),
            ("POS/SHELL PETROL STATION/4532XXXXXXXX1234", 900, 2200, False),
            ("UPI/DR/445566778899/APOLLO PHARMACY/AXIS/apollo@okaxis", 150, 950, True),
            ("POS/STARBUCKS COFFEE*MUM", 290, 650, False),
            ("UPI/DR/667788990011/UBER INDIA TRIP/HDFC/uber@ybl", 140, 520, True),
        ]
        for n_idx in range(22):
            desc, low, high, has_upi_ref = rng.choice(noise_merchants)
            day = min(28, 2 + ((n_idx * 3 + rng.randint(0, 2)) % 26))
            tx_d = _subtract_months(today, months_ago, day)
            if tx_d > today:
                tx_d = today - timedelta(days=1)
            amt = f"{rng.randint(low, high)}.{rng.choice(['00', '50'])}"
            ref = next_ref("UPI") if has_upi_ref else ""
            rows.append([tx_d.isoformat(), desc, amt, "debit", ref, "INR"])

    # Amazon Prime 1499 yearly over 3 years, next one due within ~10 days of today
    prime_due_anchor = today + timedelta(days=10)
    prime_descs = ["AMAZON PRIME", "Prime Video Membership", "AMZN PRIME INDIA"]
    for idx, years_back in enumerate((3, 2, 1)):
        p_date = date(prime_due_anchor.year - years_back, prime_due_anchor.month, min(prime_due_anchor.day, 28))
        rows.append([p_date.isoformat(), prime_descs[idx], "1499.00", "debit", next_ref("AMZN"), "INR"])

    # LIC insurance premium 12000 yearly, last paid ~11 months ago
    lic_date = _subtract_months(today, 11, min(today.day, 28))
    rows.append([lic_date.isoformat(), "NACH/LIC OF INDIA PREMIUM/8841", "12000.00", "debit", next_ref("NACH"), "INR"])

    # Pair of identical same-day rows with NO reference (both must be preserved)
    same_day = (today - timedelta(days=14)).isoformat()
    rows.append([same_day, "BLUE TOKAI COFFEE ROASTERS", "280.00", "debit", "", "INR"])
    rows.append([same_day, "BLUE TOKAI COFFEE ROASTERS", "280.00", "debit", "", "INR"])

    # Sort valid rows chronologically before appending 2 deliberately bad rows
    rows.sort(key=lambda r: r[0])

    # Exactly 2 deliberately bad rows
    rows.append(["31-02-2026", "BROKEN DATE TEST ROW", "150.00", "debit", "", "INR"])
    rows.append([today.isoformat(), "ZERO AMOUNT TEST ROW", "0.00", "debit", "", "INR"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADERS)
        writer.writerows(rows)

    return {
        "total_data_rows": len(rows),
        "valid_rows": len(rows) - 2,
        "bad_rows": 2,
    }


if __name__ == "__main__":
    stats = generate_demo_statement()
    print(
        f"Generated {OUTPUT_PATH}: "
        f"total_rows={stats['total_data_rows']}, "
        f"valid_rows={stats['valid_rows']}, "
        f"deliberate_bad_rows={stats['bad_rows']} "
        "(planted: Netflix 199->299 hike, Spotify 119, Google One 130 + Dropbox 150 overlap, "
        "Amazon Prime 1499 3yr annual due in ~10d, LIC 12000 11mo ago, salary, identical same-day pair)."
    )
