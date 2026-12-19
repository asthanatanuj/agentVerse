"""Builds offline demo snapshots from SEC XBRL values retrieved on 2026-12-18 (companyconcept API).

Every value below was copied from data.sec.gov companyconcept JSON for the named concept. Snapshots are
partial (only the concepts EarningsIQ uses) and exist so the UI can demo without network access.
"""
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parents[1] / "agents" / "earningsiq" / "snapshots"
B = 1_000_000_000

# Apple accession numbers by filing date (from the Revenue companyconcept response)
AAPL_ACC = {"2024-05-03": "0000320193-24-000069", "2024-08-02": "0000320193-24-000081",
            "2024-11-01": "0000320193-24-000123", "2025-01-31": "0000320193-25-000008",
            "2025-05-02": "0000320193-25-000057", "2025-08-01": "0000320193-25-000073",
            "2025-10-31": "0000320193-25-000079", "2026-01-30": "0000320193-26-000006",
            "2026-05-01": "0000320193-26-000013", "2026-07-31": "0000320193-26-000020",
            "2026-11-03": "0000320193-26-000026"}


def pts(rows, acc=None):
    out = []
    for r in rows:
        if len(r) == 5:
            start, end, val, form, filed = r
            p = {"start": start, "end": end, "val": val, "form": form, "filed": filed}
        else:
            end, val, form, filed = r
            p = {"end": end, "val": val, "form": form, "filed": filed}
        p["accn"] = (acc or {}).get(filed)
        out.append(p)
    return out


aapl_rev = [
    ("2023-12-31", "2024-03-30", 90753000000, "10-Q", "2024-05-03"),
    ("2023-10-01", "2024-06-29", 296105000000, "10-Q", "2024-08-02"),
    ("2024-03-31", "2024-06-29", 85777000000, "10-Q", "2024-08-02"),
    ("2023-10-01", "2024-09-28", 391035000000, "10-K", "2024-11-01"),
    ("2024-09-29", "2024-12-28", 124300000000, "10-Q", "2025-01-31"),
    ("2024-12-29", "2025-03-29", 95359000000, "10-Q", "2025-05-02"),
    ("2024-09-29", "2025-06-28", 313695000000, "10-Q", "2025-08-01"),
    ("2025-03-30", "2025-06-28", 94036000000, "10-Q", "2025-08-01"),
    ("2024-09-29", "2025-09-27", 416161000000, "10-K", "2025-10-31"),
    ("2025-09-28", "2025-12-27", 143756000000, "10-Q", "2026-01-30"),
    ("2025-12-28", "2026-03-28", 111184000000, "10-Q", "2026-05-01"),
    ("2025-09-28", "2026-06-27", 364357000000, "10-Q", "2026-07-31"),
    ("2026-03-29", "2026-06-27", 109417000000, "10-Q", "2026-07-31"),
    ("2025-09-28", "2026-09-26", 478834000000, "10-K", "2026-11-03"),
]
aapl_ni = [
    ("2024-12-29", "2025-03-29", 24780000000, "10-Q", "2025-05-02"),
    ("2024-09-29", "2025-06-28", 84544000000, "10-Q", "2025-08-01"),
    ("2025-03-30", "2025-06-28", 23434000000, "10-Q", "2025-08-01"),
    ("2024-09-29", "2025-09-27", 112010000000, "10-K", "2025-10-31"),
    ("2025-09-28", "2025-12-27", 42097000000, "10-Q", "2026-01-30"),
    ("2025-12-28", "2026-03-28", 29578000000, "10-Q", "2026-05-01"),
    ("2025-09-28", "2026-06-27", 101464000000, "10-Q", "2026-07-31"),
    ("2026-03-29", "2026-06-27", 29789000000, "10-Q", "2026-07-31"),
    ("2025-09-28", "2026-09-26", 132175000000, "10-K", "2026-11-03"),
]
aapl_eps = [
    ("2024-12-29", "2025-03-29", 1.65, "10-Q", "2025-05-02"),
    ("2024-09-29", "2025-06-28", 5.62, "10-Q", "2025-08-01"),
    ("2025-03-30", "2025-06-28", 1.57, "10-Q", "2025-08-01"),
    ("2024-09-29", "2025-09-27", 7.46, "10-K", "2025-10-31"),
    ("2025-09-28", "2025-12-27", 2.84, "10-Q", "2026-01-30"),
    ("2025-12-28", "2026-03-28", 2.01, "10-Q", "2026-05-01"),
    ("2025-09-28", "2026-06-27", 6.88, "10-Q", "2026-07-31"),
    ("2026-03-29", "2026-06-27", 2.02, "10-Q", "2026-07-31"),
    ("2025-09-28", "2026-09-26", 8.98, "10-K", "2026-11-03"),
]
aapl_gp = [
    ("2024-12-29", "2025-03-29", 44867000000, "10-Q", "2025-05-02"),
    ("2024-09-29", "2025-06-28", 146860000000, "10-Q", "2025-08-01"),
    ("2025-03-30", "2025-06-28", 43718000000, "10-Q", "2025-08-01"),
    ("2024-09-29", "2025-09-27", 195201000000, "10-K", "2026-11-03"),
    ("2025-09-28", "2025-12-27", 69231000000, "10-Q", "2026-01-30"),
    ("2025-12-28", "2026-03-28", 54781000000, "10-Q", "2026-05-01"),
    ("2025-09-28", "2026-06-27", 178782000000, "10-Q", "2026-07-31"),
    ("2026-03-29", "2026-06-27", 54770000000, "10-Q", "2026-07-31"),
    ("2025-09-28", "2026-09-26", 233602000000, "10-K", "2026-11-03"),
]
aapl = {"cik": 320193, "entityName": "Apple Inc.", "facts": {
    "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": "2026-07-17", "val": 14594180000, "form": "10-Q", "filed": "2026-07-31"}]}}},
    "us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": pts(aapl_rev, AAPL_ACC)}},
        "NetIncomeLoss": {"units": {"USD": pts(aapl_ni, AAPL_ACC)}},
        "EarningsPerShareDiluted": {"units": {"USD/shares": pts(aapl_eps, AAPL_ACC)}},
        "GrossProfit": {"units": {"USD": pts(aapl_gp, AAPL_ACC)}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": pts([
            ("2023-10-01", "2024-09-28", 118254000000, "10-K", "2024-11-01"),
            ("2024-09-29", "2025-09-27", 111482000000, "10-K", "2025-10-31"),
            ("2025-09-28", "2026-09-26", 145097000000, "10-K", "2026-11-03")], AAPL_ACC)}},
        "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": pts([
            ("2023-10-01", "2024-09-28", 9447000000, "10-K", "2024-11-01"),
            ("2024-09-29", "2025-09-27", 12715000000, "10-K", "2025-10-31"),
            ("2025-09-28", "2026-09-26", 9041000000, "10-K", "2026-11-03")], AAPL_ACC)}},
        "LongTermDebt": {"units": {"USD": pts([
            ("2025-09-27", 90700000000, "10-Q", "2026-07-31"),
            ("2025-09-27", 90678000000, "10-K", "2026-11-03"),
            ("2026-06-27", 82300000000, "10-Q", "2026-07-31"),
            ("2026-09-26", 78114000000, "10-K", "2026-11-03")], AAPL_ACC)}},
        "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": pts([
            ("2026-06-27", 39544000000, "10-Q", "2026-07-31"),
            ("2026-09-26", 36305000000, "10-K", "2026-11-03")], AAPL_ACC)}},
    }}}
aapl_filings = [
    {"form": "10-K", "filed": "2026-11-03", "accession": "0000320193-26-000026", "items": "",
     "primary_document": "", "url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000320193&type=10-K"},
    {"form": "8-K", "filed": "2026-11-02", "accession": "0000320193-26-000024", "items": "2.02,9.01",
     "primary_document": "a8-kex991q4202609262026.htm",
     "url": "https://www.sec.gov/Archives/edgar/data/0000320193/000032019326000024/a8-kex991q4202609262026.htm"},
]

nvda_rev = [
    ("2025-04-28", "2025-07-27", 46743000000, "10-Q", "2026-08-26"),
    ("2025-01-27", "2025-10-26", 147811000000, "10-Q", "2026-12-09"),
    ("2025-07-28", "2025-10-26", 57006000000, "10-Q", "2026-12-09"),
    ("2025-01-27", "2026-01-25", 215938000000, "10-K", "2026-02-25"),
    ("2026-01-26", "2026-04-26", 81615000000, "10-Q", "2026-05-20"),
    ("2026-04-27", "2026-07-26", 96221000000, "10-Q", "2026-08-26"),
    ("2026-01-26", "2026-10-25", 293681000000, "10-Q", "2026-12-09"),
    ("2026-07-27", "2026-10-25", 115844000000, "10-Q", "2026-12-09"),
]
nvda = {"cik": 1045810, "entityName": "NVIDIA CORP", "facts": {
    "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": "2026-08-21", "val": 24100000000, "form": "10-Q", "filed": "2026-08-26"}]}}},
    "us-gaap": {
        "Revenues": {"units": {"USD": pts(nvda_rev)}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": pts([
            ("2024-01-29", "2025-01-26", 64089000000, "10-K", "2026-02-25"),
            ("2025-01-27", "2026-01-25", 102718000000, "10-K", "2026-02-25")])}},
        "PaymentsToAcquireProductiveAssets": {"units": {"USD": pts([
            ("2024-01-29", "2025-01-26", 3236000000, "10-K", "2026-02-25"),
            ("2025-01-27", "2026-01-25", 6042000000, "10-K", "2026-02-25")])}},
    }}}
nvda_filings = [
    {"form": "8-K", "filed": "2026-11-17", "accession": "snapshot", "items": "2.02,9.01", "primary_document": "",
     "url": "https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Announces-Financial-Results-for-Third-Quarter-Fiscal-2027/"},
]
# Exact sentences from NVIDIA's Q3 FY2027 release, Outlook section
nvda_release = ("NVIDIA's outlook for the fourth quarter of fiscal 2027, which includes an additional week, is as follows: "
                "Revenue is expected to be $130.0 billion, plus or minus 3%. "
                "GAAP and non-GAAP gross margins are expected to be between 71.0% and 72.0%.")
# What the Runware extraction step returns for that text (used only in offline demo mode, still verified by code)
nvda_extraction = {"guidance": [
    {"metric": "revenue", "period_type": "quarter", "low": 130.0 * B, "high": 130.0 * B,
     "statement": "Q4 FY27 revenue of $130.0B, plus or minus 3%",
     "quote": "Revenue is expected to be $130.0 billion, plus or minus 3%."},
    {"metric": "gross_margin", "period_type": "quarter", "low": 71.0, "high": 72.0,
     "statement": "Q4 FY27 GAAP and non-GAAP gross margin 71.0%-72.0%",
     "quote": "GAAP and non-GAAP gross margins are expected to be between 71.0% and 72.0%."}]}

OUT.mkdir(parents=True, exist_ok=True)
for t, facts, filings, title, cik, release, extraction in (
        ("AAPL", aapl, aapl_filings, "Apple Inc.", "0000320193",
         # Apple's release (exact sentence) contains no forward guidance; Apple guides on its call instead
         "Apple today announced financial results for its fiscal 2026 fourth quarter ended September 26, 2026. "
         "The Company posted quarterly revenue of $114.5 billion, up 12 percent year over year.", {"guidance": []}),
        ("NVDA", nvda, nvda_filings, "NVIDIA CORP", "0001045810", nvda_release, nvda_extraction)):
    (OUT / f"{t}.json").write_text(json.dumps({
        "ticker": t, "title": title, "cik": cik, "retrieved": "2026-12-18",
        "source": "data.sec.gov companyconcept API (partial: only concepts EarningsIQ uses)",
        "facts": facts, "filings": filings, "release_text": release, "extraction": extraction}, indent=1))
print("wrote", sorted(p.name for p in OUT.iterdir()))
