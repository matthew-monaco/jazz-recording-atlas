#!/usr/bin/env python3
"""Vinyl Standard bulk ingestion is intentionally disabled pending reuse permission.

The public JSON endpoint has no explicit data-reuse license in the material
reviewed. Do not fetch or copy the bulk dataset into the Atlas until the publisher
confirms an appropriate license or grants written permission.
"""
from __future__ import annotations

BULK_IMPORT_ENABLED = False


def main() -> int:
    print(
        "Vinyl Standard bulk import is disabled: reuse terms are unspecified. "
        "No network request was made and no catalog data were changed."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
