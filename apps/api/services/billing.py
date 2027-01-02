"""Stripe checkout for weekly plans.

A payment link opens Stripe. The plan changes only after Stripe confirms the
checkout, either on the webhook or when the success page presents the session.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import stripe
from fastapi import HTTPException, status

from apps.api.core.config import settings
from apps.api.models.database import User, utcnow
from apps.api.services import subscription_service

# Weekly AUD prices. A plan can be paid when its Stripe payment link is set.
OFFERS = {
    "silver": {"amount": 9, "currency": "AUD", "interval": "week"},
    "platinum": {"amount": 15, "currency": "AUD", "interval": "week"},
    "radiant": {"amount": 29, "currency": "AUD", "interval": "week"},
    "studio": {"amount": 59, "currency": "AUD", "interval": "week"},
    "house": {"amount": 99, "currency": "AUD", "interval": "week"},
}


def payment_links() -> dict[str, str]:
    links = {
        "silver": (settings.STRIPE_PAYMENT_LINK_SILVER or "").strip(),
        "platinum": (settings.STRIPE_PAYMENT_LINK_PLATINUM or "").strip(),
        "radiant": (settings.STRIPE_PAYMENT_LINK_RADIANT or "").strip(),
        "studio": (settings.STRIPE_PAYMENT_LINK_BUSINESS or "").strip(),
        "house": (settings.STRIPE_PAYMENT_LINK_BUSINESS_PLUS or "").strip(),
    }
    return {plan: url for plan, url in links.items() if url.startswith("https://buy.stripe.com/")}


def catalogue() -> dict[str, Any]:
    links = payment_links()
    return {
        "checkout": bool(links),
        "activation": bool(settings.STRIPE_SECRET_KEY.strip()),
        "plans": {
            plan: {**OFFERS[plan], "available": plan in links}
            for plan in OFFERS
        },
    }


def checkout_url(user: User, plan: str, country: str) -> str:
    chosen = (plan or "").strip().lower()
    link = payment_links().get(chosen)
    if not link:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Checkout for this plan isn't connected yet.")
    code = (country or "AU").strip().upper()
    if code not in subscription_service.COUNTRY_CODES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose one of the supported countries.")
    query = {"client_reference_id": user.id}
    if user.email:
        query["prefilled_email"] = user.email
    return f"{link}?{urlencode(query)}"


async def apply_paid_plan(user: User, *, plan: str, country: str | None, customer_id: str | None, subscription_id: str | None) -> None:
    chosen = plan if plan in subscription_service.PLANS else "platinum"
    user.subscription_plan = chosen
    if country and country.upper() in subscription_service.COUNTRY_CODES:
        user.subscription_country = country.upper()
    user.tier = subscription_service.TIER_LABEL[chosen]
    if customer_id:
        user.stripe_customer_id = customer_id
    if subscription_id:
        user.stripe_subscription_id = subscription_id
    user.updated_at = utcnow()
    await user.save()


async def clear_paid_plan(user: User) -> None:
    user.subscription_plan = "free"
    user.tier = "free"
    user.stripe_subscription_id = None
    user.updated_at = utcnow()
    await user.save()


def _secret() -> str:
    key = settings.STRIPE_SECRET_KEY.strip()
    if not key:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Stripe isn't connected on this server yet.")
    stripe.api_key = key
    return key


async def confirm_session(user: User, session_id: str) -> dict[str, Any]:
    if not session_id.startswith("cs_"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That checkout session isn't valid.")
    _secret()
    try:
        session = stripe.checkout.Session.retrieve(session_id)
    except stripe.StripeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Stripe couldn't confirm that payment.") from exc
    if session.get("client_reference_id") != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="That payment belongs to another account.")
    if session.get("status") != "complete" or session.get("payment_status") not in {"paid", "no_payment_required"}:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="That payment hasn't finished yet.")
    plan = (session.get("metadata") or {}).get("plan") or "platinum"
    await apply_paid_plan(
        user,
        plan=plan,
        country=user.subscription_country,
        customer_id=session.get("customer"),
        subscription_id=session.get("subscription") if isinstance(session.get("subscription"), str) else None,
    )
    return subscription_service.status_for(user)


async def handle_webhook(payload: bytes, signature: str) -> None:
    secret = settings.STRIPE_WEBHOOK_SECRET.strip()
    if not secret:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Stripe webhooks aren't configured.")
    try:
        event = stripe.Webhook.construct_event(payload, signature, secret)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That Stripe event couldn't be verified.") from exc

    kind = event["type"]
    data = event["data"]["object"]
    if kind == "checkout.session.completed":
        user_id = data.get("client_reference_id")
        user = await User.get(user_id) if user_id else None
        if user is None:
            return
        plan = (data.get("metadata") or {}).get("plan") or "platinum"
        await apply_paid_plan(
            user,
            plan=plan,
            country=user.subscription_country,
            customer_id=data.get("customer"),
            subscription_id=data.get("subscription") if isinstance(data.get("subscription"), str) else None,
        )
        return

    if kind in {"customer.subscription.deleted", "customer.subscription.updated"}:
        subscription_id = data.get("id")
        customer_id = data.get("customer")
        user = None
        if subscription_id:
            user = await User.find_one(User.stripe_subscription_id == subscription_id)
        if user is None and customer_id:
            user = await User.find_one(User.stripe_customer_id == customer_id)
        if user is None:
            return
        state = data.get("status")
        if kind == "customer.subscription.deleted" or state in {"canceled", "unpaid", "incomplete_expired"}:
            await clear_paid_plan(user)
