# PowerShell script to test API endpoints
$BaseUrl = "http://localhost:8000"

Write-Host "Testing API at $BaseUrl" -ForegroundColor Green

# 1. Check Docs
Write-Host "`n1. Checking API Docs..." -ForegroundColor Cyan
try {
    # Use Invoke-WebRequest with UseBasicParsing
    Invoke-WebRequest -Uri "$BaseUrl/docs" -Method Head -UseBasicParsing -ErrorAction Stop
    Write-Host "Success: API is reachable." -ForegroundColor Green
} catch {
    Write-Host "Error: API is not reachable. $_" -ForegroundColor Red
    exit
}

# 2. OTP Send (Phone)
Write-Host "`n2. Sending OTP to 9999999999 (Demo Phone)..." -ForegroundColor Cyan
$otpBody = @{
    type = "phone"
    phone = "9999999999"
} | ConvertTo-Json -Depth 2
# ConvertTo-Json depth is important for nested JSON

try {
    $response = Invoke-RestMethod -Uri "$BaseUrl/api/otp/send" -Method Post -Body $otpBody -ContentType "application/json"
    $json = $response | ConvertTo-Json -Depth 4
    Write-Host "Response: $json" -ForegroundColor Green
} catch {
    Write-Host "Error sending OTP: $_" -ForegroundColor Red
}

# 3. OTP Verify (Phone) - Assuming 123456 (Need to verify manually or check console logs)
Write-Host "`n3. Verifying OTP (using 123456)..." -ForegroundColor Cyan
$verifyBody = @{
    type = "phone"
    phone = "9999999999"
    code = "123456"
} | ConvertTo-Json -Depth 2

try {
    $response = Invoke-RestMethod -Uri "$BaseUrl/api/otp/verify" -Method Post -Body $verifyBody -ContentType "application/json"
    $json = $response | ConvertTo-Json -Depth 4
    Write-Host "Response: $json" -ForegroundColor Green
} catch {
    # This might fail if 123456 is not valid for real OTP flow
    Write-Host "Error verifying OTP (expected if not 123456): $_" -ForegroundColor Yellow
}

# 4. Register Lead
Write-Host "`n4. Registering Lead (Curl Test User)..." -ForegroundColor Cyan
$leadBody = @{
    studentName = "Curl Test User"
    email = "curltest@example.com"
    pNumber = 9999999999
    campus = "vadlamudi"
    program = "B.Tech"
    specialization = "CSE"
    applicationStatus = "new"
    callStatus = "pending"
} | ConvertTo-Json -Depth 2

try {
    $response = Invoke-RestMethod -Uri "$BaseUrl/api/landing/lead" -Method Post -Body $leadBody -ContentType "application/json"
    $json = $response | ConvertTo-Json -Depth 4
    Write-Host "Response: $json" -ForegroundColor Green
} catch {
    Write-Host "Error registering lead: $_" -ForegroundColor Red
}

# 5. Get Registration Details
Write-Host "`n5. Getting Registration Details..." -ForegroundColor Cyan
try {
    $response = Invoke-RestMethod -Uri "$BaseUrl/api/register/details/?phone=9999999999" -Method Get
    $json = $response | ConvertTo-Json -Depth 5
    Write-Host "Response: $json" -ForegroundColor Green
} catch {
    Write-Host "Error getting details: $_" -ForegroundColor Red
}

Write-Host "`nDone." -ForegroundColor Green
