# API Curl Tests

Use the following curl commands to test the backend API at `http://localhost:8000`.

## 1. Check API Status / Docs
Check if the API is reachable.

```bash
curl -I http://localhost:8000/docs
```

## 2. OTP Send (Phone)
Send an OTP to a phone number.

```bash
curl -X POST "http://localhost:8000/api/otp/send" \
     -H "Content-Type: application/json" \
     -d "{\"type\": \"phone\", \"phone\": \"9999999999\"}"
```

## 3. OTP Verify (Phone)
Verify the OTP. **Note:** You need a valid OTP. If in testing mode, it might be `123456`.

```bash
curl -X POST "http://localhost:8000/api/otp/verify" \
     -H "Content-Type: application/json" \
     -d "{\"type\": \"phone\", \"phone\": \"9999999999\", \"code\": \"123456\"}"
```

## 4. Register Lead (Landing Page)
Simulate a registration from the landing page.

```bash
curl -X POST "http://localhost:8000/api/landing/lead" \
     -H "Content-Type: application/json" \
     -d "{\"studentName\": \"Curl Test User\", \"email\": \"curltest@example.com\", \"pNumber\": 9999999999, \"campus\": \"vadlamudi\", \"program\": \"B.Tech\", \"specialization\": \"CSE\", \"applicationStatus\": \"new\", \"callStatus\": \"pending\"}"
```

## 5. Get Registration Details
Check if a user is registered.

```bash
curl "http://localhost:8000/api/register/details/?phone=9999999999"
```

## 6. Admin Forgot Password Request
Request password reset for admin.

```bash
curl -X POST "http://localhost:8000/api/auth/forgot-password/request" \
     -H "Content-Type: application/json" \
     -d "{\"user_type\": \"admin\", \"type\": \"email\", \"email\": \"admin@leadsense.io\"}"
```
