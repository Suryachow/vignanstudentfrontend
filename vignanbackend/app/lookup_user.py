"""
Quick lookup script — prints admin users matching a name/email pattern.
Usage: python -m app.lookup_user telecaller
"""
import asyncio
import sys
from sqlalchemy import select
from database import AsyncSessionLocal
from models import AdminUser


async def lookup(pattern: str):
    async with AsyncSessionLocal() as db:
        stmt = select(AdminUser).where(
            (AdminUser.name.ilike(f"%{pattern}%")) |
            (AdminUser.email.ilike(f"%{pattern}%"))
        )
        result = await db.execute(stmt)
        users = result.scalars().all()
        if not users:
            print(f"No users found matching '{pattern}'")
            return
        for u in users:
            print(f"ID: {u.id} | Name: {u.name} | Email: {u.email} | Role: {u.role} | Active: {u.is_active} | Org: {u.organization_id}")


if __name__ == "__main__":
    pattern = sys.argv[1] if len(sys.argv) > 1 else "telecaller"
    asyncio.run(lookup(pattern))
