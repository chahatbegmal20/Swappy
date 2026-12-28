from types import SimpleNamespace

from apps.api.services import subscription_service


def _user(**kwargs):
    data = {
        "subscription_plan": "free",
        "subscription_country": "US",
        "agent_trial_uses": 0,
        "agent_trial_month": "",
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_two_free_prompts_then_locked():
    user = _user()
    assert subscription_service.groq_access(user) == "trial"
    subscription_service.consume_trial_prompt(user)
    subscription_service.consume_trial_prompt(user)
    assert user.agent_trial_uses == 2
    assert subscription_service.trials_remaining(user) == 0
    assert subscription_service.groq_access(user) == "locked"


def test_prompts_reset_in_a_new_month():
    user = _user(agent_trial_uses=2, agent_trial_month="2020-01")
    assert subscription_service.trials_remaining(user) == 2
    assert subscription_service.groq_access(user) == "trial"
    subscription_service.consume_trial_prompt(user)
    assert user.agent_trial_month == subscription_service.trial_month()
    assert user.agent_trial_uses == 1


def test_locked_message_offers_the_highest_plans_or_next_month():
    user = _user(agent_trial_uses=2, agent_trial_month=subscription_service.trial_month())
    try:
        subscription_service.require_groq_access(user, project_id=None)
    except Exception as exc:
        detail = str(getattr(exc, "detail", exc))
    else:
        raise AssertionError("locked account was allowed")
    assert "Radiant" in detail
    assert "Business Plus" in detail
    assert "next month" in detail
