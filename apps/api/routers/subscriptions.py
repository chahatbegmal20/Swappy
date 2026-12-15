"""Plan selection for Studio subscriptions."""
from fastapi import APIRouter, Depends

from apps.api.core.security import get_current_user
from apps.api.models.database import User
from apps.api.models.schemas import SubscriptionStatus, SubscriptionUpdate
from apps.api.services import subscription_service

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("/me", response_model=SubscriptionStatus)
async def get_subscription(current_user: User = Depends(get_current_user)):
    return SubscriptionStatus(**subscription_service.status_for(current_user))


@router.put("/me", response_model=SubscriptionStatus)
async def update_subscription(
    body: SubscriptionUpdate,
    current_user: User = Depends(get_current_user),
):
    payload = await subscription_service.set_plan(
        current_user,
        plan=body.plan,
        country=body.country,
    )
    return SubscriptionStatus(**payload)
