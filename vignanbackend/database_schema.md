# Database Structure Documentation

## Overview
This document describes the database structure for the Vignan CRM Backend application. The application uses two separate databases:

1. **Main Database**: Contains organization-specific data, leads, payments, and admin functionality.
2. **Owner Database**: Contains master user authentication and access tokens for service providers.

---

## Change Log

| Date | Change | Files Affected |
|------|--------|---------------|
| 2026-02-21 | Added `lead_id` FK to `education_documents` to link uploaded files to a student lead | `models.py`, `main.py` |
| 2026-02-21 | Added `s3_url` column to `education_documents` for AWS S3 file storage | `models.py`, `main.py` |
| 2026-02-21 | Changed `percentage` in `inter_diploma` from `Integer` → `String` to support decimal/text values | `models.py` |
| 2026-02-21 | Added `ug_education` table for B.Tech/graduation details | `models.py`, `main.py` |
| 2026-02-21 | Added `pg_education` table for M.Tech/postgraduate details | `models.py`, `main.py` |
| 2026-02-21 | Added `boto3` S3 integration for document uploads | `main.py`, `config.py`, `.env`, `requirements.txt` |
| 2026-02-21 | Added `GET /api/document/{id}` endpoint (S3 presigned URL or binary stream) | `main.py` |
| 2026-02-21 | Added `GET /api/admin/documents` endpoint for admin document listing | `main.py` |
| 2026-02-21 | Fixed `/api/step/cache/` to filter by `session_id`/`user_id` correctly | `main.py` |
| 2026-02-21 | Enhanced `/api/register/details/` to return linked documents in response | `main.py` |
| 2026-02-21 | Created `requirements.txt` with exact pinned versions | `requirements.txt` |
| 2026-02-21 | Frontend: Fixed `ReviewForm.tsx` field name mismatch (`collegeName` → `college`) | `ReviewForm.tsx` |
| 2026-02-21 | Frontend: Restored prior-session documents on student login via localStorage | `StudentLogin.tsx`, `ApplicationForm.tsx` |

---

## Main Database Tables

### 1. `leads` (Student prospects/leads)
- `id` (Integer, Primary Key, Auto-increment)
- `organization_id` (Integer, Foreign Key to `organizations.id`, Nullable, Indexed)
- `student_name` (String(255), Nullable)
- `p_number` (BigInteger, Not Null, Indexed) - 10-digit phone number
- `email` (String(255), Not Null, Indexed)
- `program` (String(255), Nullable)
- `specialization` (String(255), Nullable)
- `campus` (String(255), Nullable)
- `application_status` (String(50), Default: "new")
- `call_status` (String(50), Default: "Pending")
- `lead_type` (String(50), Default: "Online")
- `created_at` (DateTime, Default: UTC now)
- `password_hash` (String(255), Nullable)
- `telecall_at` (DateTime, Nullable)
- `whatsapp_at` (DateTime, Nullable)
- `sms_at` (DateTime, Nullable)
- `email_at` (DateTime, Nullable)
- `assigned_to` (Integer, Foreign Key to `admin_users.id`, Nullable)
- `assigned_at` (DateTime, Nullable)
- `assignment_type` (String(50), Nullable) - Values: "auto" or "manual"

### 2. `payments_all` (Payment records)
- `id` (Integer, Primary Key, Auto-increment)
- `key` (String(255), Nullable)
- `txid` (String(255), Unique, Not Null)
- `amount` (Float, Nullable)
- `product_info` (String(255), Nullable)
- `first_name` (String(255), Nullable)
- `email` (String(255), Nullable)
- `phone` (BigInteger, Nullable)
- `last_name` (String(255), Nullable)
- `surl` (String(500), Nullable)
- `furl` (String(500), Nullable)
- `hashed` (String(500), Nullable)
- `addr1` (String(500), Nullable)
- `city` (String(255), Nullable)
- `state` (String(255), Nullable)
- `country` (String(255), Nullable)
- `custom_note` (Text, Nullable)
- `created_at` (DateTime, Default: UTC now)

### 3. `payment_applications` (Student payment attempts/completions)
- `id` (Integer, Primary Key, Auto-increment)
- `organization_id` (Integer, Foreign Key to `organizations.id`, Nullable, Indexed)
- `phone` (String(20), Nullable)
- `email` (String(255), Nullable)
- `name` (String(255), Nullable)
- `amount` (Float, Nullable)
- `transaction_id` (String(255), Unique, Not Null, Indexed)
- `payment_status` (String(50), Default: "attempted") - Values: "attempted" or "completed"
- `payment_method` (String(100), Nullable)
- `payment_data` (Text, Nullable) - JSON data
- `created_at` (DateTime, Default: UTC now)
- `telecall_at` (DateTime, Nullable)
- `whatsapp_at` (DateTime, Nullable)
- `sms_at` (DateTime, Nullable)
- `email_at` (DateTime, Nullable)
- `assigned_to` (Integer, Foreign Key to `admin_users.id`, Nullable)

### 4. `personal_info` (Student personal information)
- `id` (Integer, Primary Key, Auto-increment)
- `first_name` (String(255), Not Null)
- `last_name` (String(255), Not Null)
- `dob` (Date, Nullable)
- `gender` (String(50), Nullable)
- `email` (String(255), Nullable)
- `student_ph` (BigInteger, Not Null)
- `parent_ph` (BigInteger, Not Null)
- `category` (String(100), Nullable)
- `lead_id` (Integer, Foreign Key to `leads.id`, Nullable, Indexed)
- `created_at` (DateTime, Default: UTC now)
- `telecall_at` (DateTime, Nullable)
- `whatsapp_at` (DateTime, Nullable)
- `sms_at` (DateTime, Nullable)
- `email_at` (DateTime, Nullable)

### 5. `personal_address` (Student permanent address)
- `id` (Integer, Primary Key, Auto-increment)
- `straddr` (String(500), Nullable)
- `state` (String(255), Nullable)
- `city` (String(255), Nullable)
- `pincode` (Integer, Not Null)
- `country` (String(255), Nullable)
- `lead_id` (Integer, Foreign Key to `leads.id`, Nullable, Indexed)
- `created_at` (DateTime, Default: UTC now)

### 6. `secondary_education` (Student secondary/SSC education details)
- `id` (Integer, Primary Key, Auto-increment)
- `school_name` (String(255), Nullable)
- `board` (String(255), Nullable)
- `cgpa` (Integer, Nullable)
- `yop` (Integer, Nullable) - Year of passing
- `lead_id` (Integer, Foreign Key to `leads.id`, Nullable, Indexed)
- `created_at` (DateTime, Default: UTC now)

### 7. `inter_diploma` (Student intermediate/diploma education details)
- `id` (Integer, Primary Key, Auto-increment)
- `col_name` (String(255), Nullable) - College name
- `board` (String(255), Nullable)
- `stream` (String(255), Nullable)
- `hallno` (String(100), Nullable) - Hall ticket number
- `t_marks` (Integer, Nullable) - Total marks
- `percentage` (**String(50)**, Nullable) - ⚠️ Changed from Integer to String on 2026-02-21 to support decimals/text values
- `lead_id` (Integer, Foreign Key to `leads.id`, Nullable, Indexed)
- `created_at` (DateTime, Default: UTC now)

### 8. `ug_education` (Undergraduate / B.Tech education details) 🆕 Added 2026-02-21
- `id` (Integer, Primary Key, Auto-increment)
- `university` (String(255), Nullable) - University/Autonomous body name
- `college_name` (String(255), Nullable) - College/institution name
- `branch` (String(255), Nullable) - Branch / specialization
- `yop` (Integer, Nullable) - Year of passing
- `cgpa` (String(50), Nullable) - CGPA or percentage (stored as string)
- `lead_id` (Integer, Foreign Key to `leads.id`, Nullable, Indexed)
- `created_at` (DateTime, Default: UTC now)

### 9. `pg_education` (Postgraduate / M.Tech education details) 🆕 Added 2026-02-21
- `id` (Integer, Primary Key, Auto-increment)
- `university` (String(255), Nullable) - University/Autonomous body name
- `college_name` (String(255), Nullable) - College/institution name
- `specialization` (String(255), Nullable)
- `yop` (Integer, Nullable) - Year of passing
- `cgpa` (String(50), Nullable) - CGPA or percentage (stored as string)
- `lead_id` (Integer, Foreign Key to `leads.id`, Nullable, Indexed)
- `created_at` (DateTime, Default: UTC now)

### 10. `exam_schedule` (Exam scheduling)
- `id` (Integer, Primary Key, Auto-increment)
- `stu_id` (String(255), Not Null) - Student ID
- `e_date` (Date, Nullable) - Exam date
- `slot` (String(100), Nullable)
- `created_at` (DateTime, Default: UTC now)

### 11. `step_cache` (Application form step caching)
- `id` (Integer, Primary Key, Auto-increment)
- `session_id` (String(255), Not Null)
- `user_id` (String(255), Not Null)
- `step` (String(100), Not Null)
- `data` (Text, Nullable) - JSON data
- `created_at` (DateTime, Default: UTC now)
- `updated_at` (DateTime, Default: UTC now, On update: UTC now)

### 12. `coupons` (Discount coupons)
- `id` (Integer, Primary Key, Auto-increment)
- `organization_id` (Integer, Foreign Key to `organizations.id`, Nullable, Indexed)
- `code` (String(50), Not Null)
- `discount` (Float, Not Null)
- `is_active` (Boolean, Default: True)
- `expires_at` (DateTime, Nullable)
- `created_at` (DateTime, Default: UTC now)
- **Unique Constraint**: `organization_id` + `code`

### 13. `education_documents` (Document uploads) ⚠️ Updated 2026-02-21
- `id` (Integer, Primary Key, Auto-increment)
- `file_key` (String(50), Not Null) - e.g., "ssc", "inter", "ug", "pg" or "image1", "pdf1"
- `filename` (String(255), Nullable)
- `content_type` (String(255), Nullable)
- `data` (LargeBinary, Nullable) - File binary data — used when `USE_S3=false`
- `s3_url` (String(500), Nullable) 🆕 — Full HTTPS URL of the uploaded file in S3; populated when `USE_S3=true`
- `upload_batch_id` (String(100), Nullable)
- `lead_id` (Integer, Foreign Key to `leads.id`, Nullable, Indexed) 🆕 — Links document to a student lead
- `created_at` (DateTime, Default: UTC now)

> **Storage Strategy**: When `USE_S3=true` in `.env`, files are uploaded to AWS S3 and `s3_url` is populated (`data` is NULL). When `USE_S3=false` (default), files are stored as binary in the `data` column and `s3_url` is NULL. Both modes are supported via `GET /api/document/{id}`.

### 14. `otp_store` (OTP codes for verification)
- `id` (Integer, Primary Key, Auto-increment)
- `email` (String(255), Nullable, Indexed)
- `phone` (String(20), Nullable, Indexed)
- `code` (String(10), Not Null)
- `expires_at` (DateTime, Not Null)
- `created_at` (DateTime, Default: UTC now)

### 15. `master_users` (CRM owner users)
- `id` (Integer, Primary Key, Auto-increment)
- `email` (String(255), Unique, Not Null, Indexed)
- `password_hash` (String(255), Not Null)
- `name` (String(255), Nullable)
- `created_at` (DateTime, Default: UTC now)

### 16. `organizations` (Tenant organizations)
- `id` (Integer, Primary Key, Auto-increment)
- `name` (String(255), Not Null)
- `official_email` (String(255), Not Null, Indexed)
- `domain` (String(255), Nullable)
- `status` (String(50), Default: "active") - Values: "active" or "suspended"
- `subscription_status` (String(50), Default: "active") - Values: "active", "expired", "trial"
- `subscription_plan` (String(100), Nullable)
- `subscription_expires_at` (DateTime, Nullable)
- `created_at` (DateTime, Default: UTC now)
- `updated_at` (DateTime, Default: UTC now, On update: UTC now)

### 17. `admin_requests` (Requests for admin access)
- `id` (Integer, Primary Key, Auto-increment)
- `organization_name` (String(255), Not Null)
- `official_email` (String(255), Not Null, Indexed)
- `status` (String(50), Default: "pending") - Values: "pending", "approved", "rejected"
- `requested_at` (DateTime, Default: UTC now)
- `reviewed_by_master_id` (Integer, Nullable)
- `reviewed_at` (DateTime, Nullable)
- `notes` (Text, Nullable)

### 18. `admin_users` (Per-organization admin users)
- `id` (Integer, Primary Key, Auto-increment)
- `organization_id` (Integer, Foreign Key to `organizations.id`, Not Null)
- `email` (String(255), Not Null, Indexed)
- `password_hash` (String(255), Not Null)
- `name` (String(255), Nullable)
- `role` (String(50), Default: "SUPER_ADMIN") - Values: "SUPER_ADMIN" or "COUNSELLOR"
- `is_active` (Boolean, Default: True)
- `created_at` (DateTime, Default: UTC now)
- `updated_at` (DateTime, Default: UTC now, On update: UTC now)
- **Unique Constraint**: `organization_id` + `email`

### 19. `usage_logs` (Feature usage tracking)
- `id` (Integer, Primary Key, Auto-increment)
- `user_type` (String(20), Not Null) - Values: "master" or "admin"
- `user_id` (Integer, Not Null)
- `organization_id` (Integer, Foreign Key to `organizations.id`, Nullable)
- `feature` (String(100), Not Null) - e.g., "dashboard", "leads", "applications"
- `action` (String(100), Nullable) - e.g., "view", "create", "export"
- `metadata_json` (Text, Nullable)
- `created_at` (DateTime, Default: UTC now)

### 20. `follow_ups` (Scheduled follow-ups for leads)
- `id` (Integer, Primary Key, Auto-increment)
- `organization_id` (Integer, Foreign Key to `organizations.id`, Not Null, Indexed)
- `lead_id` (Integer, Foreign Key to `leads.id`, Not Null, Indexed)
- `assigned_to` (Integer, Foreign Key to `admin_users.id`, Not Null, Indexed)
- `scheduled_at` (DateTime, Not Null)
- `completed_at` (DateTime, Nullable)
- `notes` (Text, Nullable)
- `status` (String(20), Default: "pending") - Values: "pending", "completed", "cancelled"
- `created_at` (DateTime, Default: UTC now)
- `updated_at` (DateTime, Default: UTC now, On update: UTC now)

---

## Owner Database Tables

### 1. `master_users` (Owner master users)
- `id` (Integer, Primary Key, Auto-increment)
- `email` (String(255), Unique, Not Null, Indexed)
- `password_hash` (String(255), Not Null)
- `name` (String(255), Nullable)
- `created_at` (DateTime, Default: UTC now)

### 2. `access_tokens` (Access keys for organizations)
- `id` (Integer, Primary Key, Auto-increment)
- `token_key` (String(255), Unique, Not Null, Indexed)
- `organization_name` (String(255), Not Null)
- `official_email` (String(255), Not Null, Indexed)
- `notes` (Text, Nullable)
- `is_used` (Boolean, Default: False)
- `created_at` (DateTime, Default: UTC now)
- `used_at` (DateTime, Nullable)

---

## API Endpoints — Document Management

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/upload_documents` | Bulk upload (up to 5 files). Uploads to S3 if enabled, else stores in DB. |
| `POST` | `/api/upload_single_document?file_key=ssc` | Upload a single document. Returns `id`, `filename`, `s3_url`. |
| `GET` | `/api/document/{id}` | Retrieve a document. If S3: redirects (302) to presigned URL (1hr). If DB: streams binary. |
| `GET` | `/api/admin/documents?lead_id=X` | Admin: list all uploaded documents. Filter by `lead_id` for a specific student. |

---

## Key Relationships and Notes
- **Multi-tenancy**: Most tables include `organization_id` for tenant isolation.
- **Lead-centric design**: Many tables (`personal_info`, `personal_address`, `secondary_education`, `inter_diploma`, `ug_education`, `pg_education`, `education_documents`) reference `leads.id`.
- **Admin roles**: SUPER_ADMIN has full access; COUNSELLOR has limited access (telecalling/counselling only).
- **Payment integration**: Separate tables for payment attempts (`payment_applications`) and completed payments (`payments_all`).
- **Document storage**: Dual-mode — binary blob in `education_documents.data` (default, `USE_S3=false`) or AWS S3 URL in `education_documents.s3_url` (`USE_S3=true`). Both are transparent to the frontend via `/api/document/{id}`.
- **Caching**: `step_cache` stores application form progress per `session_id` and `user_id`.
- **OTP system**: `otp_store` handles verification codes sent via SMTP (email) or Jio SMS (phone).
- **Subscription management**: `organizations` tracks subscription status and expiry.
- **Education hierarchy**: `secondary_education` (10th) → `inter_diploma` (12th/Diploma) → `ug_education` (B.Tech) → `pg_education` (M.Tech)

---

## AWS S3 Configuration (for Document Storage)

To enable S3 storage, set the following in `.env`:

```env
USE_S3=true
AWS_ACCESS_KEY_ID=your-key
AWS_SECRET_ACCESS_KEY=your-secret
AWS_S3_BUCKET_NAME=vignan-admissions-docs
AWS_REGION=ap-south-1
```

**Required IAM permissions** on the bucket:
- `s3:PutObject` — for uploads
- `s3:GetObject` — for presigned download URLs

When `USE_S3=false` (default), all files are stored as binary blobs in PostgreSQL (`education_documents.data`).