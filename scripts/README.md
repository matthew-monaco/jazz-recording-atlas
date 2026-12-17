# Data tooling

Raw downloads are not committed by default. Keep credentials in environment variables and never commit tokens.

## Setup

    python -m venv .venv
    # Windows: .venv\\Scripts\\activate
    # macOS/Linux: source .venv/bin/activate
    pip install -r requirements.txt

## Utilities

- init_db.py creates the SQLite database from data/schema.sql.
- export_site.py exports curated recording rows to the static site's JSON contract.
- normalize.py provides conservative text and duration normalization for candidate matching.

Future ingestion adapters should load source dumps into staging and create source assertions. Do not directly promote unreviewed bulk rows to verified public records.
