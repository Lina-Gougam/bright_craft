# Project rules (SATIM Payment Anomaly Intelligence, TechnoCraft 2026)

## Absolute rules
1. Never write the forbidden word from section 1 of the Build Specification (f-r-a-u-d, any
   language or spelling) in code, strings, comments, tests, API responses or docs. The CI check
   `grep -ri <that word> backend frontend/src` must return nothing. Where the chat needs a blocklist,
   store it ENCODED (ROT13 constant with a comment saying why) and decode at runtime.
2. Never output, store or log `masked_pan` or any card data.
3. Every number shown to a user comes from the backend database or service functions. No hardcoded
   dates, merchants, figures or pasted notebook output.
4. Read-only for the chat: SQLite opened with `file:...?mode=ro`, SELECT only.
5. No external API calls. No data leaves the machine.
6. Never invent statistics, results or file contents. If something is missing, say so and ask.
7. Wording: say "is linked with", never "causes" / "caused by". Forbidden in user text: fraud,
   fraudulent, attack, hack, suspicious, criminal, scam, steal, and jargon (z-score, MAD, sigma,
   quantile, isolation forest, LightGBM).

## Real data facts
- Merchant IDs look like `MER-1741`. 36 merchants. Data covers 2026-09-01 to 2026-11-13.
- "Today" means the `data_as_of` value from GET /api/health (last data day), never the system clock.
  "Yesterday" and "last week" are relative to that date.
- Statuses in raw data: Accepted, Declined, Cancelled, Refunded. Say "declined transactions".
- Channels: TPE / POS Terminal, E-commerce (CIB / Edahabia), Mobile App, Contactless / NFC,
  Bank Transfer / Virement. Currency is assumed DZD (to be confirmed with the client).
- There is no location field. Never mention geography.

## Style
Python 3.11, FastAPI, pandas, SQLite (SQLAlchemy). Type hints, docstrings, small functions, pytest.
Work in small steps and show the diff for each step. Ask me before making an assumption.