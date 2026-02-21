
import asyncio
from database import AsyncSessionLocal
from models import Organization, AdminUser, Lead
from auth import hash_password
from datetime import datetime

async def seed_demo():
    async with AsyncSessionLocal() as db:
        # 1. Ensure Organization exists
        org = (await db.execute(Organization.select().where(Organization.official_email == "demo@leadsense.io"))).scalars().first()
        if not org:
            org = Organization(
                name="Demo University",
                official_email="demo@leadsense.io",
                status="active",
                subscription_status="active"
            )
            db.add(org)
            await db.flush()
            print(f"Created organization: {org.name}")
        else:
            print(f"Organization already exists: {org.name}")

        # 2. Ensure Demo Counsellor exists
        counsellor = (await db.execute(AdminUser.select().where(AdminUser.email == "counsellor@demo.local"))).scalars().first()
        if not counsellor:
            counsellor = AdminUser(
                organization_id=org.id,
                email="counsellor@demo.local",
                password_hash=hash_password("demo1234"),
                name="Demo Counsellor",
                role="COUNSELLOR",
                is_active=True
            )
            db.add(counsellor)
            await db.flush()
            print(f"Created counsellor: {counsellor.name}")
        else:
            print(f"Counsellor already exists: {counsellor.name}")

        # 3. Create some demo leads if none exist for this counsellor
        leads_exist = (await db.execute(Lead.select().where(Lead.assigned_to == counsellor.id))).scalars().first()
        if not leads_exist:
            demo_leads = [
                Lead(
                    organization_id=org.id,
                    student_name="Rahul Sharma",
                    p_number=9876543210,
                    email="rahul@example.com",
                    program="B.Tech",
                    specialization="Computer Science",
                    campus="Main Campus",
                    application_status="new",
                    call_status="Pending",
                    assigned_to=counsellor.id,
                    assigned_at=datetime.utcnow()
                ),
                Lead(
                    organization_id=org.id,
                    student_name="Priya Patel",
                    p_number=9123456780,
                    email="priya@example.com",
                    program="MBA",
                    specialization="Marketing",
                    campus="City Campus",
                    application_status="submitted",
                    call_status="Interested",
                    assigned_to=counsellor.id,
                    assigned_at=datetime.utcnow()
                )
            ]
            db.add_all(demo_leads)
            await db.flush()
            print(f"Created {len(demo_leads)} demo leads for counsellor.")

        await db.commit()
        print("Demo seeding complete.")

if __name__ == "__main__":
    from sqlalchemy import select
    # Patch select to work with models for convenience in this script
    Lead.select = lambda: select(Lead)
    AdminUser.select = lambda: select(AdminUser)
    Organization.select = lambda: select(Organization)
    
    asyncio.run(seed_demo())
