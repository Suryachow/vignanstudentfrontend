"""
Jio Telecom OTP/SMS – used by the current FastAPI backend only (no Django).
Sends OTP to mobile via Jio Jiocx API. OTP is stored in this app's DB (otp_store);
student app calls POST /api/otp/send and POST /api/otp/verify on this backend only.
Configure via env: JIO_SMS_URL, JIO_SMS_USERNAME, JIO_SMS_PASSWORD, etc. (see config.py).
"""
import logging
import httpx

from config import (
    JIO_SMS_URL,
    JIO_SMS_USERNAME,
    JIO_SMS_PASSWORD,
    JIO_SENDER_ID,
    JIO_DLT_ENTITY_ID,
    JIO_DLT_TEMPLATE_ID,
    JIO_DOMAIN_ID,
)

logger = logging.getLogger(__name__)


def send_sms_otp(phone: str, code: str) -> bool:
    """
    Send OTP to mobile via Jio Jiocx SMS API (live).
    phone: 10-digit Indian mobile. code: 6-digit OTP.
    Returns True if SMS was sent successfully, False otherwise.
    """
    if not JIO_SMS_URL or not JIO_SMS_USERNAME or not JIO_SMS_PASSWORD:
        logger.warning(
            "Jio SMS not configured. Set JIO_SMS_USERNAME and JIO_SMS_PASSWORD in .env (see .env.example). SMS not sent."
        )
        return False
    digits = "".join(c for c in str(phone).strip() if c.isdigit())
    if len(digits) > 10:
        digits = digits[-10:]
    if len(digits) != 10:
        logger.warning("Invalid phone for Jio SMS: %s", phone)
        return False
    # Payload matches OTP_Module_Project/otp_module/views.py (Jio Jiocx API)
    payload = {
        "username": JIO_SMS_USERNAME,
        "password": JIO_SMS_PASSWORD,
        "sender_id": JIO_SENDER_ID or "VIGNAN",
        "to": digits,
        "sms_type": "T",
        "sms_content_type": "Static",
        "body": f"Your Password is : {code} -VFSTR",
        "dlt_entity_id": JIO_DLT_ENTITY_ID or "1101385640000011255",
        "dlt_template_id": JIO_DLT_TEMPLATE_ID or "1707160404670335483",
        "domain_id": JIO_DOMAIN_ID or "devcx",
    }
    headers = {"Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(JIO_SMS_URL.strip(), json=payload, headers=headers)
        if r.is_success:
            logger.info("Jio OTP sent to %s", digits)
            return True
        logger.warning(
            "Jio SMS API error: status=%s response=%s",
            r.status_code,
            (r.text or "")[:500],
        )
        return False
    except Exception as e:
        logger.exception("Jio OTP send failed: %s", e)
        return False
