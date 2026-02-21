import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
import sys

async def test_conn():
    url = "postgresql+asyncpg://postgres:admin123@localhost:5432/nitin_crm"
    print(f"Testing connection to: {url}")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT version();"))
            row = result.fetchone()
            print(f"Connection Successful! Postgres version: {row[0]}")
    except Exception as e:
        print(f"Connection Failed: {e}", file=sys.stderr)
    finally:
        await engine.dispose()

if __name__ == "__main__":
    asyncio.run(test_conn())
