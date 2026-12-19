# EarningsIQ accuracy cross-check (2026-12-18)

Inputs: SEC XBRL values from data.sec.gov (companyconcept API), saved in `agents/earningsiq/snapshots/`.
Expected: the companies' own earnings releases (plus one independent tally). Checked by
`tests/test_crosscheck_real_data.py`; all pass.

## Apple, fiscal Q4 2026 (quarter ended 2026-09-26)
| Metric | EarningsIQ (from SEC XBRL) | Published | Match |
|---|---|---|---|
| Revenue | $114.477B (FY 478,834M - 9M 364,357M) | $114.5B, up 12% (Apple release) | yes (YoY 11.7%) |
| Net income | $30.711B | $30.71B (9to5mac tally) | yes |
| Diluted EPS | $2.10 (derived, approximate) | $2.10, up 14% (Apple release) | yes (YoY 14.1%) |
| Gross margin | 47.9% | 47.9% (Apple release) | yes |
| Prior-year Q4 revenue | $102.466B | $102.47B (9to5mac) | yes |
| FY2026 revenue | $478.8B | $479B (Apple release) | yes |

## NVIDIA, Q3 fiscal 2027 (quarter ended 2026-10-25)
| Metric | EarningsIQ | Published | Match |
|---|---|---|---|
| Revenue | $115.844B | $115.8B (NVIDIA release) | yes |
| Revenue QoQ / YoY | +20.4% / +103.2% | 20% / 103% | yes |
| Q4 FY27 guidance | $126.1B to $133.9B | "$130.0 billion, plus or minus 3%" | yes |
| Year-ago Q4 FY26 revenue | $68.127B (derived) | $68.1B reported Q4 FY26 | yes |

## Bugs this found and fixed
1. **Stale "latest quarter".** Companies don't tag a standalone fiscal Q4 in XBRL, so the agent reported the
   prior quarter as the latest. Q4 is now derived as full year minus nine months and labeled "Q4 derived".
2. **Duplicate periods.** The same period appears in several filings (e.g. Apple debt: $90.700B rounded in a 10-Q,
   $90.678B exact in the 10-K). The most recently filed value now wins.
3. **Capex tag.** NVIDIA tags capex as `PaymentsToAcquireProductiveAssets`; free cash flow was overstated without it.
4. **"Plus or minus" guidance.** NVIDIA-style guidance was rejected by the number check; it is now expanded to a range.
5. **Year-ago quarter by date.** The bridge now finds the comparison quarter by date, not list position.
6. **Hidden growth cap.** Guidance-implied growth above 40% is capped for the 5-year model; the cap is now shown.

## Known limits
- Derived Q4 EPS is approximate (share counts change); it is labeled.
- Apple and Microsoft give guidance on calls, not in the 8-K release; paste the call transcript to model it.
- The DCF is a simple 5-year FCF fade. For very fast growers (NVIDIA) it values the stock far below its market price;
  the reverse DCF shows how much growth the price assumes.
- Snapshots are partial (only the concepts EarningsIQ uses) and some cached SEC copies predate the latest filing
  (e.g. Apple's share count is from the 2026-07-31 10-Q). Live mode always uses current SEC data.
