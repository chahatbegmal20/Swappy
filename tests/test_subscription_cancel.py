from fastapi import HTTPException

from apps.api.core.config import settings
from apps.api.services import billing


def test_catalogue_says_when_stripe_can_manage(monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "")
    closed = billing.catalogue()
    assert closed["manage"] is False
    assert closed["activation"] is False

    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_test_example")
    opened = billing.catalogue()
    assert opened["manage"] is True
    assert opened["activation"] is True


def test_cancel_needs_the_stripe_secret(monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "")
    try:
        billing._secret()
    except HTTPException as exc:
        assert exc.status_code == 503
        assert "Stripe isn't connected" in str(exc.detail)
    else:
        raise AssertionError("cancel should wait for the Stripe secret")
