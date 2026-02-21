# 🚀 Vignan Admissions – AWS EC2 Deployment Guide (No Docker)

**Target**: Ubuntu 22.04 LTS EC2 instance  
**Architecture**: FastAPI backend (port 8000) + Vite React frontend (static files served via Nginx)

---

## 📋 Prerequisites (on your EC2 instance)

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3.11 python3.11-venv python3-pip postgresql nginx git curl
```

---

## 1️⃣  Clone the Repository

```bash
cd /home/ubuntu
git clone https://github.com/YOUR_ORG/vignan-admissions.git
cd vignan-admissions/vignan
```

---

## 2️⃣  Backend Setup (`vignanbackend`)

### Install Python deps

```bash
cd vignanbackend
python3.11 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### Configure environment

```bash
cp .env.production .env
nano .env       # Fill in all YOUR_* placeholders
```

**Key values to update in `.env`:**
| Variable | Value |
|----------|-------|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:PASSWORD@localhost:5432/nitin_crm` |
| `API_BASE_URL` | `http://YOUR_EC2_PUBLIC_IP:8000` |
| `STUDENT_APP_URL` | `http://YOUR_EC2_PUBLIC_IP` (port 80 via Nginx) |
| `FRONTEND_PAYMENT_RETURN_URL` | `http://YOUR_EC2_PUBLIC_IP/payment-process` |
| `CORS_ORIGINS` | `http://YOUR_EC2_PUBLIC_IP` |
| `JWT_SECRET` | Run: `python3 -c "import secrets; print(secrets.token_hex(64))"` |
| `PAYU_MERCHANT_KEY` | Your live PayU key |
| `PAYU_MERCHANT_SALT` | Your live PayU salt |
| `USE_S3` | `true` (fill AWS keys too) |

### Set up PostgreSQL

```bash
sudo -u postgres psql
```
```sql
CREATE USER postgres WITH PASSWORD 'YOUR_DB_PASSWORD';
CREATE DATABASE nitin_crm OWNER postgres;
\q
```

### Run DB tables (first time only)

```bash
cd app
source ../venv/bin/activate
python -c "
import asyncio
from database import engine, Base
from models import *
async def create():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
asyncio.run(create())
"
```

### Run the document migrations

```bash
python migrate_documents.py
```

### Create a systemd service (runs on reboot)

```bash
sudo nano /etc/systemd/system/vignan-backend.service
```

Paste this content:
```ini
[Unit]
Description=Vignan Admissions Backend (FastAPI)
After=network.target postgresql.service

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/vignan-admissions/vignan/vignanbackend/app
ExecStart=/home/ubuntu/vignan-admissions/vignan/vignanbackend/venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable vignan-backend
sudo systemctl start vignan-backend

# Check status
sudo systemctl status vignan-backend
# View logs
sudo journalctl -u vignan-backend -f
```

---

## 3️⃣  Frontend Build & Deploy

### On your local machine (Windows):

```powershell
cd "v:\vignan admissions\vignan\vignan-student-frontend"

# Edit .env.production with your AWS EC2 IP/domain
# VITE_API_URL=http://YOUR_EC2_PUBLIC_IP:8000

npm run build
```

This creates a `dist/` folder. Upload it to EC2:

```powershell
# Using scp (Git Bash or WSL)
scp -r dist/ ubuntu@YOUR_EC2_IP:/home/ubuntu/vignan-admissions/vignan/vignan-student-frontend/dist
```

### On EC2: Serve with Nginx

```bash
sudo nano /etc/nginx/sites-available/vignan-student
```

Paste:
```nginx
server {
    listen 80;
    server_name YOUR_EC2_PUBLIC_IP;

    root /home/ubuntu/vignan-admissions/vignan/vignan-student-frontend/dist;
    index index.html;

    # Handle React Router (SPA) — serve index.html for all routes
    location / {
        try_files $uri $uri/ /index.html;
    }

    # Proxy API requests to FastAPI backend
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Proxy PayU callbacks and upload routes to backend
    location ~ ^/(upload_documents|api|payu) {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        client_max_body_size 15M;
    }

    # Static assets caching
    location ~* \.(js|css|png|jpg|jpeg|gif|ico|svg|woff|woff2)$ {
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    gzip on;
    gzip_types text/plain text/css application/json application/javascript text/xml;
}
```

```bash
sudo ln -s /etc/nginx/sites-available/vignan-student /etc/nginx/sites-enabled/
sudo nginx -t        # Test config
sudo systemctl restart nginx
sudo systemctl enable nginx
```

---

## 4️⃣  EC2 Security Group (Firewall) Rules

In AWS Console → EC2 → Security Groups → Inbound Rules, add:

| Port | Protocol | Source | Purpose |
|------|----------|--------|---------|
| 22 | TCP | Your IP only | SSH |
| 80 | TCP | 0.0.0.0/0 | Frontend (Nginx) |
| 443 | TCP | 0.0.0.0/0 | HTTPS (optional) |
| 8000 | TCP | 0.0.0.0/0 | Backend API direct (optional, remove if using Nginx proxy) |
| 5432 | TCP | EC2 private IP only | PostgreSQL (if RDS is separate) |

---

## 5️⃣  S3 Bucket Setup (for document uploads)

1. Go to **AWS S3** → Create bucket: `vignan-admissions-docs`
2. Region: `ap-south-1`
3. **Block all public access**: ✅ Enabled (documents are accessed via presigned URLs)
4. Go to **IAM** → Create user `vignan-app-user`:
   - Attach policy: `AmazonS3FullAccess` OR create a custom policy:
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::vignan-admissions-docs/*"
    }
  ]
}
```
5. Create **Access Keys** → paste into `.env`:
   ```
   AWS_ACCESS_KEY_ID=...
   AWS_SECRET_ACCESS_KEY=...
   USE_S3=true
   ```

---

## 6️⃣  Verify Everything is Running

```bash
# Backend running?
curl http://localhost:8000/health

# Nginx & frontend?
curl http://YOUR_EC2_PUBLIC_IP/

# Backend logs (live)
sudo journalctl -u vignan-backend -f

# Nginx error logs
sudo tail -f /var/log/nginx/error.log
```

---

## 🔄  Deployment Updates (After Code Changes)

### Update backend:
```bash
cd /home/ubuntu/vignan-admissions
git pull
cd vignan/vignanbackend
source venv/bin/activate
pip install -r requirements.txt  # if deps changed
sudo systemctl restart vignan-backend
```

### Update frontend:
```powershell
# On local Windows machine:
cd "v:\vignan admissions\vignan\vignan-student-frontend"
npm run build
scp -r dist/ ubuntu@YOUR_EC2_IP:/home/ubuntu/vignan-admissions/vignan/vignan-student-frontend/dist
```
No Nginx restart needed — it reads static files directly.

---

## 📁 Final Directory Structure on EC2

```
/home/ubuntu/vignan-admissions/vignan/
├── vignanbackend/
│   ├── .env                   ← production secrets
│   ├── requirements.txt
│   ├── venv/
│   └── app/
│       ├── main.py
│       ├── models.py
│       ├── config.py
│       └── migrate_documents.py
└── vignan-student-frontend/
    └── dist/                  ← built files served by Nginx
        ├── index.html
        └── assets/
```

---

## ✅ Pre-Launch Checklist

- [ ] `DEBUG=false` in `.env`
- [ ] `CORS_PERMISSIVE=false` in `.env`
- [ ] `CORS_ORIGINS` is set to exact frontend URLs (no wildcards)
- [ ] `JWT_SECRET` is a long random string (not the default)
- [ ] PayU LIVE keys set (`PAYU_MERCHANT_KEY`, `PAYU_MERCHANT_SALT`)
- [ ] `USE_S3=true` and AWS credentials filled in `.env`
- [ ] Database migrations run (`migrate_documents.py`)
- [ ] EC2 Security Groups allow only required ports
- [ ] `.env` and `.env.production` are **not committed to git**
- [ ] `vignan-backend` systemd service is enabled (starts on reboot)
- [ ] Nginx is enabled (starts on reboot)
