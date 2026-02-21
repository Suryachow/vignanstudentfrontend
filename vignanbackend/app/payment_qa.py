"""
PayU Payment QA monitoring – structured logging for end-to-end flow validation.
See docs/PAYU_QA_MONITORING.md for step definitions and log format.
"""
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger("payment_qa")

# Step names and indices (align with PAYU_QA_MONITORING.md)
STEP_CHECKOUT_INIT = "CHECKOUT_INIT"
STEP_HASH_GENERATION = "HASH_GENERATION"
STEP_REQUEST_TO_PAYU = "REQUEST_TO_PAYU"
STEP_USER_AUTH = "USER_AUTH"
STEP_PAYU_RESPONSE_CAPTURE = "PAYU_RESPONSE_CAPTURE"
STEP_CALLBACK_RESPONSE_HASH = "CALLBACK_RESPONSE_HASH"
STEP_CALLBACK_REDIRECT = "CALLBACK_REDIRECT"
STEP_DB_UPDATE = "DB_UPDATE"
STEP_NOTIFICATION = "NOTIFICATION"

STEP_INDEX: dict[str, int] = {
    STEP_CHECKOUT_INIT: 1,
    STEP_HASH_GENERATION: 2,
    STEP_REQUEST_TO_PAYU: 3,
    STEP_USER_AUTH: 4,
    STEP_PAYU_RESPONSE_CAPTURE: 5,
    STEP_CALLBACK_RESPONSE_HASH: 6,
    STEP_CALLBACK_REDIRECT: 7,
    STEP_DB_UPDATE: 8,
    STEP_NOTIFICATION: 9,
}

# Recommended fixes for known error codes
RECOMMENDED_FIXES: dict[str, str] = {
    "hash_mismatch": "Verify MERCHANT_SALT and response hash formula; ensure no proxy modifies query params.",
    "missing_txnid": "PayU did not send txnid; check gateway config (surl/furl) and PayU account.",
    "invalid_phone": "Valid 10-digit phone required; reject placeholder (e.g. 9999999999).",
    "invalid_email": "Valid email required for payment.",
    "duplicate_payment": "One completed payment per phone; return clear message to user.",
    "invalid_params": "Validate amount > 0, productinfo, firstname; check encoding and trim.",
    "callback_failure": "Ensure callback URL is reachable by PayU; check API_BASE_URL; retry or manual reconcile.",
    "bank_decline": "User action; show PayU message; allow retry from frontend.",
    "timeout": "User may have closed PayU page; optional async status check or user messaging.",
}


def _ts_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def log_step(
    transaction_id: str,
    step: str,
    status: str,
    *,
    error_code: Optional[str] = None,
    error_reason: Optional[str] = None,
    recommended_fix: Optional[str] = None,
    payload_summary: Optional[dict[str, Any]] = None,
    gateway_response_summary: Optional[dict[str, Any]] = None,
) -> None:
    """
    Emit a structured QA log entry for a payment step.
    status: "Pass" or "Fail"
    """
    step_index = STEP_INDEX.get(step, 0)
    fix = recommended_fix or (RECOMMENDED_FIXES.get(error_code or "") or None)
    entry = {
        "transaction_id": transaction_id,
        "step": step,
        "step_index": step_index,
        "status": status,
        "error_code": error_code,
        "error_reason": error_reason,
        "recommended_fix": fix,
        "timestamp_utc": _ts_utc(),
    }
    if payload_summary is not None:
        entry["payload_summary"] = payload_summary
    if gateway_response_summary is not None:
        entry["gateway_response_summary"] = gateway_response_summary
    try:
        logger.info("PAYU_QA %s\n", json.dumps(entry))
    except Exception:
        logger.exception("payment_qa log_step serialisation failed")


def log_init_success(txnid: str, amount: float, productinfo: str) -> None:
    """Log successful checkout init and hash generation (steps 1 & 2)."""
    payload = {"amount": amount, "productinfo": (productinfo or "")[:80]}
    log_step(txnid, STEP_CHECKOUT_INIT, "Pass", payload_summary=payload)
    log_step(txnid, STEP_HASH_GENERATION, "Pass")


def log_init_fail(
    transaction_id: str,
    error_code: str,
    error_reason: str,
    recommended_fix: Optional[str] = None,
) -> None:
    """Log init failure (step 1 or 2). transaction_id may be 'unknown' if txnid not yet generated."""
    log_step(
        transaction_id,
        STEP_CHECKOUT_INIT,
        "Fail",
        error_code=error_code,
        error_reason=error_reason,
        recommended_fix=recommended_fix,
    )


def log_callback_response_capture(txnid: str, status: str, payu_message: Optional[str] = None) -> None:
    """Log that we received PayU callback (step 5)."""
    summary = {"status": status}
    if payu_message:
        summary["message"] = payu_message[:200]
    log_step(txnid, STEP_PAYU_RESPONSE_CAPTURE, "Pass", gateway_response_summary=summary)


def log_callback_hash_fail(
    txnid: str,
    error_code: str = "hash_mismatch",
    error_reason: Optional[str] = None,
) -> None:
    """Log response hash verification failure (step 6)."""
    log_step(
        txnid,
        STEP_CALLBACK_RESPONSE_HASH,
        "Fail",
        error_code=error_code,
        error_reason=error_reason or "PayU response hash did not match expected; possible tampering or wrong SALT.",
    )


def log_callback_success(txnid: str, status: str, db_updated: bool) -> None:
    """Log successful hash verification, redirect, and DB update (steps 6, 7, 8)."""
    log_step(txnid, STEP_CALLBACK_RESPONSE_HASH, "Pass")
    log_step(txnid, STEP_CALLBACK_REDIRECT, "Pass")
    log_step(
        txnid,
        STEP_DB_UPDATE,
        "Pass",
        payload_summary={"payment_status": "completed" if status == "success" else "failed", "db_updated": db_updated},
    )


def log_callback_missing_txnid() -> None:
    """Log callback invoked without txnid (step 5 fail)."""
    log_step(
        "unknown",
        STEP_PAYU_RESPONSE_CAPTURE,
        "Fail",
        error_code="missing_txnid",
        error_reason="PayU callback received without txnid.",
    )
