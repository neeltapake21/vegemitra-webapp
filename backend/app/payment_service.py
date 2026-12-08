from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from .config import get_settings
from .models import Order, Payment


@dataclass
class PaymentInitResult:
    gateway: str
    gateway_order_ref: str
    is_simulated: bool
    amount: float
    currency: str
    instructions: str


class PaymentGatewayAdapter:
    """
    Razorpay-compatible payment adapter.
    When RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are absent, operates explicitly
    in Simulated UPI Demo Mode and NEVER claims a genuine live payment.
    """

    def create_payment_order(self, order: Order) -> PaymentInitResult:
        settings = get_settings()
        if settings.is_razorpay_configured:
            # Production integration point: replace with razorpay.Client(...).order.create(...)
            ref = f"rzp_live_pending_{uuid.uuid4().hex[:12]}"
            return PaymentInitResult(
                gateway="razorpay",
                gateway_order_ref=ref,
                is_simulated=False,
                amount=order.total_amount,
                currency="INR",
                instructions="Complete UPI/card payment in Razorpay checkout.",
            )

        ref = f"sim_rzp_order_{uuid.uuid4().hex[:12]}"
        return PaymentInitResult(
            gateway="simulated_razorpay_adapter",
            gateway_order_ref=ref,
            is_simulated=True,
            amount=order.total_amount,
            currency="INR",
            instructions=(
                "SIMULATED PAYMENT ENVIRONMENT (Demo Mode): No real money is charged. "
                "Confirm simulated UPI payment to test order dispatch."
            ),
        )

    def verify_signature(self, gateway_order_ref: str, gateway_payment_ref: str, signature: str) -> bool:
        settings = get_settings()
        if not settings.is_razorpay_configured:
            return False
        expected = hmac.new(
            settings.RAZORPAY_KEY_SECRET.encode("utf-8"),
            f"{gateway_order_ref}|{gateway_payment_ref}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)


def initialize_payment_record(db: Session, order: Order, method: str) -> Payment:
    adapter = PaymentGatewayAdapter()
    if method == "COD":
        payment = Payment(
            order_id=order.id,
            method="COD",
            gateway="cash_on_delivery",
            gateway_order_ref=f"cod_{order.order_code}",
            amount=order.total_amount,
            currency="INR",
            status="cod_pending",
            is_simulated=False,
            metadata_json=json.dumps({"note": "Collect cash on delivery after OTP verification"}),
        )
        db.add(payment)
        db.flush()
        return payment

    init_res = adapter.create_payment_order(order)
    payment = Payment(
        order_id=order.id,
        method="UPI_DEMO",
        gateway=init_res.gateway,
        gateway_order_ref=init_res.gateway_order_ref,
        amount=order.total_amount,
        currency="INR",
        status="initiated",
        is_simulated=init_res.is_simulated,
        metadata_json=json.dumps({"instructions": init_res.instructions}),
    )
    db.add(payment)
    db.flush()
    return payment


def confirm_simulated_upi_payment(
    db: Session,
    payment: Payment,
    order: Order,
    upi_vpa_demo: str = "demo@upi",
    simulate_success: bool = True,
) -> Payment:
    """
    Explicitly records a SIMULATED demo transaction.
    Never marks a simulated transaction as a genuine live bank/Razorpay charge.
    """
    settings = get_settings()
    if settings.is_razorpay_configured and not payment.is_simulated:
        raise ValueError("Live Razorpay mode requires cryptographic webhook/signature verification.")

    if not simulate_success:
        payment.status = "failed"
        payment.is_simulated = True
        payment.metadata_json = json.dumps({"simulated_vpa": upi_vpa_demo, "outcome": "simulated_failure"})
        order.payment_status = "failed"
        db.flush()
        return payment

    payment.gateway_payment_ref = f"sim_pay_{uuid.uuid4().hex[:12]}"
    payment.status = "simulated_success"
    payment.is_simulated = True
    payment.metadata_json = json.dumps(
        {
            "simulated_vpa": upi_vpa_demo,
            "outcome": "simulated_success",
            "disclaimer": "Demo mode transaction only — no real money transferred.",
        }
    )
    order.payment_status = "demo_paid"
    db.flush()
    return payment
