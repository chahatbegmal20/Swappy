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
    ready = bool(settings.STRIPE_SECRET_KEY.strip())
    return {
        "checkout": bool(links),
        "activation": ready,
        "manage": ready,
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


def _value(obj: Any, key: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _period_end(subscription: Any) -> int | None:
    end = _value(subscription, "current_period_end")
    if end:
        return int(end)
    items = _value(_value(subscription, "items"), "data") or []
    if items:
        item_end = _value(items[0], "current_period_end")
        if item_end:
            return int(item_end)
    return None


def _active(subscription: Any) -> bool:
    return _value(subscription, "status") in {"active", "trialing", "past_due"}


async def _remember(user: User, customer_id: str | None, subscription_id: str | None) -> None:
    changed = False
    if customer_id and user.stripe_customer_id != customer_id:
        user.stripe_customer_id = customer_id
        changed = True
    if subscription_id and user.stripe_subscription_id != subscription_id:
        user.stripe_subscription_id = subscription_id
        changed = True
    if changed:
        user.updated_at = utcnow()
        await user.save()


def _subscriptions_for(customer_id: str) -> list[Any]:
    found = stripe.Subscription.list(customer=customer_id, status="all", limit=10)
    return list(_value(found, "data") or [])


async def linked_subscription(user: User) -> Any:
    """Find the Stripe subscription for this account and store its ids."""
    _secret()
    try:
        if user.stripe_subscription_id:
            subscription = stripe.Subscription.retrieve(user.stripe_subscription_id)
            if _active(subscription) or _value(subscription, "cancel_at_period_end"):
                customer_id = _value(subscription, "customer")
                await _remember(user, customer_id if isinstance(customer_id, str) else None, _value(subscription, "id"))
                return subscription
        customer_ids: list[str] = []
        if user.stripe_customer_id:
            customer_ids.append(user.stripe_customer_id)
        elif user.email:
            customers = stripe.Customer.list(email=user.email, limit=5)
            customer_ids.extend(
                customer_id
                for customer in (_value(customers, "data") or [])
                if (customer_id := _value(customer, "id"))
            )
        for customer_id in customer_ids:
            for subscription in _subscriptions_for(customer_id):
                if _active(subscription):
                    await _remember(user, customer_id, _value(subscription, "id"))
                    return subscription
    except stripe.StripeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Stripe couldn't look up that subscription.") from exc
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No Stripe subscription is linked to this account.",
    )


async def renewal_state(user: User) -> dict[str, Any]:
    state = {"cancel_at_period_end": False, "current_period_end": None, "stripe_linked": False}
    if not settings.STRIPE_SECRET_KEY.strip():
        return state
    if not user.stripe_subscription_id and not user.stripe_customer_id and not user.email:
        return state
    try:
        subscription = await linked_subscription(user)
    except HTTPException:
        return state
    state["stripe_linked"] = True
    state["cancel_at_period_end"] = bool(_value(subscription, "cancel_at_period_end"))
    state["current_period_end"] = _period_end(subscription)
    return state


async def cancel_renewal(user: User) -> dict[str, Any]:
    subscription = await linked_subscription(user)
    if _value(subscription, "cancel_at_period_end"):
        return subscription_service.status_for(user) | await renewal_state(user)
    try:
        stripe.Subscription.modify(_value(subscription, "id"), cancel_at_period_end=True)
    except stripe.StripeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Stripe couldn't cancel that renewal.") from exc
    return subscription_service.status_for(user) | await renewal_state(user)


async def keep_renewal(user: User) -> dict[str, Any]:
    subscription = await linked_subscription(user)
    if not _value(subscription, "cancel_at_period_end"):
        return subscription_service.status_for(user) | await renewal_state(user)
    try:
        stripe.Subscription.modify(_value(subscription, "id"), cancel_at_period_end=False)
    except stripe.StripeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Stripe couldn't keep that renewal.") from exc
    return subscription_service.status_for(user) | await renewal_state(user)


async def portal_url(user: User) -> str:
    subscription = await linked_subscription(user)
    customer_id = user.stripe_customer_id or _value(subscription, "customer")
    if not isinstance(customer_id, str) or not customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No Stripe customer is linked to this account.")
    try:
        session = stripe.billing_portal.Session.create(
            customer=customer_id,
            return_url=f"{settings.FRONTEND_URL.rstrip('/')}/subscriptions",
        )
    except stripe.StripeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Stripe couldn't open the billing page.") from exc
    url = _value(session, "url")
    if not isinstance(url, str) or not url.startswith("https://"):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Stripe couldn't open the billing page.")
    return url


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
