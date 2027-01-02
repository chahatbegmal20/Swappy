"""Plan selection and Stripe checkout for Studio subscriptions."""
from fastapi import APIRouter, Depends, HTTPException, Request

from apps.api.core.security import get_current_user
from apps.api.models.database import User
from apps.api.models.schemas import CheckoutConfirm, CheckoutRequest, SubscriptionStatus, SubscriptionUpdate
from apps.api.services import billing, subscription_service

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("/billing")
async def billing_catalogue() -> dict:
    return billing.catalogue()


@router.get("/me", response_model=SubscriptionStatus)
async def get_subscription(current_user: User = Depends(get_current_user)):
    payload = subscription_service.status_for(current_user)
    payload.update(await billing.renewal_state(current_user))
    return SubscriptionStatus(**payload)


@router.put("/me", response_model=SubscriptionStatus)
async def update_subscription(
    body: SubscriptionUpdate,
    current_user: User = Depends(get_current_user),
):
    # Paid plans are granted only after Stripe confirms payment.
    if billing.payment_links():
        raise HTTPException(status_code=402, detail="Choose a paid plan through checkout.")
    payload = await subscription_service.set_plan(
        current_user,
        plan=body.plan,
        country=body.country,
    )
    return SubscriptionStatus(**payload)


@router.post("/checkout")
async def start_checkout(body: CheckoutRequest, current_user: User = Depends(get_current_user)) -> dict:
    return {"url": billing.checkout_url(current_user, body.plan, body.country)}


@router.post("/confirm", response_model=SubscriptionStatus)
async def confirm_checkout(body: CheckoutConfirm, current_user: User = Depends(get_current_user)):
    return SubscriptionStatus(**await billing.confirm_session(current_user, body.session_id.strip()))


@router.post("/cancel", response_model=SubscriptionStatus)
async def cancel_subscription(current_user: User = Depends(get_current_user)):
    return SubscriptionStatus(**await billing.cancel_renewal(current_user))


@router.post("/resume", response_model=SubscriptionStatus)
async def resume_subscription(current_user: User = Depends(get_current_user)):
    return SubscriptionStatus(**await billing.keep_renewal(current_user))


@router.post("/portal")
async def open_billing_portal(current_user: User = Depends(get_current_user)) -> dict:
    return {"url": await billing.portal_url(current_user)}


@router.post("/webhook")
async def stripe_webhook(request: Request) -> dict:
    await billing.handle_webhook(await request.body(), request.headers.get("stripe-signature", ""))
    return {"received": True}
