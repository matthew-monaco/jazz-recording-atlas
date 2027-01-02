"""Resolve the local MusicBrainz PostgreSQL connection from postgres.env.

Supports libpq PG* variables, common Docker/PostgreSQL variable names, and
connection URLs. Never prints credentials.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse


ALIASES = {
    "host": ("PGHOST", "POSTGRES_HOST", "POSTGRESQL_HOST", "DB_HOST", "MB_DB_HOST", "MUSICBRAINZ_DB_HOST", "MB_SERVER_DB_HOST"),
    "port": ("PGPORT", "POSTGRES_PORT", "POSTGRESQL_PORT", "DB_PORT", "MB_DB_PORT", "MUSICBRAINZ_DB_PORT", "MB_SERVER_DB_PORT"),
    "user": ("PGUSER", "POSTGRES_USER", "POSTGRESQL_USER", "DB_USER", "MB_DB_USER", "MUSICBRAINZ_DB_USER", "MB_SERVER_DB_USER"),
    "password": ("PGPASSWORD", "POSTGRES_PASSWORD", "POSTGRESQL_PASSWORD", "DB_PASSWORD", "DB_PASS", "MB_DB_PASSWORD", "MB_DB_PASS", "MUSICBRAINZ_DB_PASSWORD", "MB_SERVER_DB_PASS"),
    "dbname": ("PGDATABASE", "POSTGRES_DB", "POSTGRES_DATABASE", "POSTGRESQL_DATABASE", "DB_NAME", "DB_DATABASE", "MB_DB_NAME", "MUSICBRAINZ_DB_NAME", "MB_SERVER_DB_NAME"),
    "sslmode": ("PGSSLMODE", "DB_SSLMODE", "POSTGRES_SSLMODE"),
    "connect_timeout": ("PGCONNECT_TIMEOUT", "DB_CONNECT_TIMEOUT"),
}
URL_KEYS = ("DATABASE_URL", "POSTGRES_URL", "POSTGRESQL_URL", "MB_DATABASE_URL", "MUSICBRAINZ_DATABASE_URL")


def connection_config(environ=None):
    env = os.environ if environ is None else environ
    for key in URL_KEYS:
        value = env.get(key, "").strip()
        if value:
            return value, (key,)

    kwargs = {}
    used = []
    for target, candidates in ALIASES.items():
        for key in candidates:
            value = env.get(key, "").strip()
            if value:
                kwargs[target] = int(value) if target in ("port", "connect_timeout") else value
                used.append(key)
                break

    # Preserve libpq service-file configuration when explicitly provided.
    if env.get("PGSERVICE"):
        kwargs["service"] = env["PGSERVICE"].strip()
        used.append("PGSERVICE")
    if env.get("PGSERVICEFILE"):
        kwargs["servicefile"] = env["PGSERVICEFILE"].strip()
        used.append("PGSERVICEFILE")

    if not used:
        names = sorted(k for k in env if k.startswith("PG") or k.startswith("DB_") or k.startswith("POSTGRES") or "MUSICBRAINZ" in k or k.startswith("MB_"))
        raise RuntimeError(
            "postgres.env was sourced, but no recognized PostgreSQL connection settings were found. "
            f"Visible variable names (values redacted): {', '.join(names) or '(none)'}"
        )

    # When a DB/user/password tuple is configured but host is omitted, use TCP
    # localhost rather than silently falling back to a missing Unix socket.
    if "host" not in kwargs and any(k in kwargs for k in ("user", "password", "dbname", "port")):
        kwargs["host"] = "127.0.0.1"
    return kwargs, tuple(used)


def connect_musicbrainz():
    import psycopg

    config, used = connection_config()
    try:
        if isinstance(config, str):
            conn = psycopg.connect(config)
        else:
            conn = psycopg.connect(**config)
    except Exception as exc:
        names = ", ".join(used)
        raise RuntimeError(
            "Could not connect to the MusicBrainz PostgreSQL database using "
            f"the sourced settings ({names}). Original error: {exc}"
        ) from exc
    return conn
