from __future__ import annotations

import logging
from typing import Dict

import httpx

from .config import get_settings

logger = logging.getLogger("vegmitra.sms")


def send_otp_sms(mobile: str, otp_code: str, order_code: str, purpose: str = "delivery") -> Dict[str, str]:
    """
    Dispatches OTP via configured SMS provider (Twilio or MSG91).
    When no SMS provider credentials are configured, records an honest dev fallback
    and never pretends an external SMS was delivered.
    """
    settings = get_settings()
    provider = settings.SMS_PROVIDER.strip().lower()
    message_text = (
        f"VegMitra {purpose.upper()} OTP: {otp_code} for order {order_code}. "
        f"Do not share until verification at doorstep/pickup."
    )

    if provider == "twilio" and settings.is_sms_configured:
        to_num = mobile if mobile.startswith("+") else f"+91{mobile}"
        url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json"
        try:
            with httpx.Client(timeout=6.0) as client:
                r = client.post(
                    url,
                    auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
                    data={"From": settings.TWILIO_FROM_NUMBER, "To": to_num, "Body": message_text},
                )
                if 200 <= r.status_code < 300:
                    return {"sms_provider": "twilio", "sms_status": "sent"}
        except Exception as exc:
            logger.warning("Twilio SMS dispatch failed: %s", exc)
            return {"sms_provider": "twilio", "sms_status": "failed"}

    if provider == "msg91" and settings.is_sms_configured:
        url = "https://control.msg91.com/api/v5/flow/"
        try:
            with httpx.Client(timeout=6.0) as client:
                r = client.post(
                    url,
                    headers={"authkey": settings.MSG91_AUTH_KEY, "Content-Type": "application/json"},
                    json={
                        "template_id": settings.MSG91_TEMPLATE_ID,
                        "recipients": [{"mobiles": f"91{mobile}", "otp": otp_code, "order": order_code}],
                    },
                )
                if 200 <= r.status_code < 300:
                    return {"sms_provider": "msg91", "sms_status": "sent"}
        except Exception as exc:
            logger.warning("MSG91 SMS dispatch failed: %s", exc)
            return {"sms_provider": "msg91", "sms_status": "failed"}

    logger.info("[DEV SMS FALLBACK] To=%s Purpose=%s Order=%s", mobile, purpose, order_code)
    return {"sms_provider": "dev_fallback", "sms_status": "dev_in_app_only"}
