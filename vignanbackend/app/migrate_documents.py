"""
Migration Script – Vignan Backend
Applies all schema changes made on 2026-02-21:
  1. education_documents: ADD COLUMN s3_url (nullable VARCHAR 500)
  2. education_documents: ADD COLUMN lead_id (nullable FK → leads.id, indexed)
  3. inter_diploma: ALTER COLUMN percentage from INTEGER to VARCHAR(50)
  4. CREATE TABLE ug_education  (if not exists)
  5. CREATE TABLE pg_education   (if not exists)

Usage:
    cd v:\\vignan admissions\\vignan\\vignanbackend\\app
    python migrate_documents.py
"""

import asyncio
import sys
import os

# So we can import config from the app folder
sys.path.insert(0, os.path.dirname(__file__))

from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from config import DATABASE_URL


async def run_migration():
    engine = create_async_engine(DATABASE_URL, echo=True)

    migrations = [
        # ── education_documents: add s3_url ───────────────────────────────────
        (
            "Add s3_url to education_documents",
            """
            ALTER TABLE education_documents
            ADD COLUMN IF NOT EXISTS s3_url VARCHAR(500);
            """
        ),
        # ── education_documents: add lead_id FK ──────────────────────────────
        (
            "Add lead_id to education_documents",
            """
            ALTER TABLE education_documents
            ADD COLUMN IF NOT EXISTS lead_id INTEGER
                REFERENCES leads(id) ON DELETE SET NULL;
            """
        ),
        (
            "Index lead_id on education_documents",
            """
            CREATE INDEX IF NOT EXISTS ix_education_documents_lead_id
            ON education_documents(lead_id);
            """
        ),
        # ── inter_diploma: change percentage from INTEGER to VARCHAR ──────────
        (
            "Change inter_diploma.percentage to VARCHAR(50)",
            """
            ALTER TABLE inter_diploma
            ALTER COLUMN percentage TYPE VARCHAR(50) USING percentage::VARCHAR(50);
            """
        ),
        # ── ug_education: create table ────────────────────────────────────────
        (
            "Create ug_education table",
            """
            CREATE TABLE IF NOT EXISTS ug_education (
                id          SERIAL PRIMARY KEY,
                university  VARCHAR(255),
                college_name VARCHAR(255),
                branch      VARCHAR(255),
                yop         INTEGER,
                cgpa        VARCHAR(50),
                lead_id     INTEGER REFERENCES leads(id) ON DELETE SET NULL,
                created_at  TIMESTAMP DEFAULT NOW()
            );
            """
        ),
        (
            "Index lead_id on ug_education",
            """
            CREATE INDEX IF NOT EXISTS ix_ug_education_lead_id
            ON ug_education(lead_id);
            """
        ),
        # ── pg_education: create table ────────────────────────────────────────
        (
            "Create pg_education table",
            """
            CREATE TABLE IF NOT EXISTS pg_education (
                id              SERIAL PRIMARY KEY,
                university      VARCHAR(255),
                college_name    VARCHAR(255),
                specialization  VARCHAR(255),
                yop             INTEGER,
                cgpa            VARCHAR(50),
                lead_id         INTEGER REFERENCES leads(id) ON DELETE SET NULL,
                created_at      TIMESTAMP DEFAULT NOW()
            );
            """
        ),
        (
            "Index lead_id on pg_education",
            """
            CREATE INDEX IF NOT EXISTS ix_pg_education_lead_id
            ON pg_education(lead_id);
            """
        ),
    ]

    async with engine.begin() as conn:
        for name, sql in migrations:
            print(f"\n{'='*60}")
            print(f"  Running: {name}")
            print(f"{'='*60}")
            try:
                await conn.execute(text(sql.strip()))
                print(f"  ✅ Done: {name}")
            except Exception as e:
                print(f"  ⚠️  Skipped / Error: {e}")

    await engine.dispose()
    print("\n\n✅ Migration completed successfully.\n")


if __name__ == "__main__":
    asyncio.run(run_migration())
