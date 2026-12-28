from datetime import timedelta
from types import SimpleNamespace

from apps.api.models.database import utcnow
from apps.api.services import subscription_service


def _user(**kwargs):
    data = {
        "subscription_plan": "free",
        "subscription_country": "US",
        "agent_trial_uses": 0,
        "agent_trial_started_at": utcnow(),
        "created_at": utcnow(),
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_signup_starts_with_two_free_prompts():
    user = _user()
    assert subscription_service.trials_remaining(user) == 2
    assert subscription_service.groq_access(user) == "trial"


def test_two_free_prompts_then_locked():
    user = _user()
    subscription_service.consume_trial_prompt(user)
    subscription_service.consume_trial_prompt(user)
    assert user.agent_trial_uses == 2
    assert subscription_service.trials_remaining(user) == 0
    assert subscription_service.groq_access(user) == "locked"


def test_prompts_refresh_after_28_days():
    started = utcnow() - timedelta(days=28)
    user = _user(agent_trial_uses=2, agent_trial_started_at=started)
    assert subscription_service.trials_remaining(user) == 2
    assert subscription_service.groq_access(user) == "trial"
    subscription_service.consume_trial_prompt(user)
    assert user.agent_trial_uses == 1
    assert user.agent_trial_started_at > started


def test_an_existing_account_keeps_uses_inside_its_first_28_days():
    created = utcnow() - timedelta(days=3)
    user = _user(agent_trial_uses=1, agent_trial_started_at=None, created_at=created)
    assert subscription_service.trials_remaining(user) == 1
    subscription_service.consume_trial_prompt(user)
    assert user.agent_trial_uses == 2
    assert user.agent_trial_started_at == created


def test_locked_message_offers_the_highest_plans_or_a_refresh():
    user = _user(agent_trial_uses=2)
    try:
        subscription_service.require_groq_access(user, project_id=None)
    except Exception as exc:
        detail = str(getattr(exc, "detail", exc))
    else:
        raise AssertionError("locked account was allowed")
    assert "Radiant" in detail
    assert "Business Plus" in detail
    assert "refresh" in detail
