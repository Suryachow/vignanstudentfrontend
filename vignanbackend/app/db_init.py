"""
Automated database and schema setup.
- Ensures the application database exists (creates it if missing).
- Tables are created by main.py startup via Base.metadata.create_all.
"""
import re
from urllib.parse import urlparse


def ensure_database_exists(database_url: str) -> None:
    """
    Create the application database if it does not exist.
    Connects to the default 'postgres' database to run CREATE DATABASE.
    Safe to call on every startup; no-op if the database already exists.
    """
    if database_url.startswith("sqlite"):
        return
    # Parse async URL: postgresql+asyncpg://user:pass@host:port/dbname
    url = database_url.replace("postgresql+asyncpg://", "postgresql://")
    parsed = urlparse(url)
    dbname = (parsed.path or "").strip("/") or "nitin_crm"
    if not re.match(r"^[a-zA-Z0-9_]+$", dbname):
        return
    user = parsed.username or "postgres"
    password = parsed.password or ""
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432

    try:
        import psycopg2
        from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
    except ImportError:
        # Optional: if psycopg2 not installed, skip auto-create (tables still created if DB exists)
        return

    # Connect to default 'postgres' database to create our app database
    conn = None
    try:
        conn = psycopg2.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            dbname="postgres",
        )
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (dbname,),
            )
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{dbname}"')
    except Exception:
        raise
    finally:
        if conn is not None:
            conn.close()


def ensure_owner_database_exists(owner_database_url: str) -> None:
    """
    Create the owner database if it does not exist.
    Same as ensure_database_exists but for OWNER_DATABASE_URL.
    """
    if not owner_database_url or not owner_database_url.strip() or owner_database_url.startswith("sqlite"):
        return
    url = owner_database_url.replace("postgresql+asyncpg://", "postgresql://")
    parsed = urlparse(url)
    dbname = (parsed.path or "").strip("/") or "crm_owner"
    if not re.match(r"^[a-zA-Z0-9_]+$", dbname):
        return
    user = parsed.username or "postgres"
    password = parsed.password or ""
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432

    try:
        import psycopg2
        from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
    except ImportError:
        return

    conn = None
    try:
        conn = psycopg2.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            dbname="postgres",
        )
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{dbname}"')
    except Exception:
        raise
    finally:
        if conn is not None:
            conn.close()
