import importlib
import sys
from pathlib import Path


def test_settings_loads_env_when_started_from_api_dir(monkeypatch):
    """Settings should pick up GOOGLE_* from the environment even if cwd is apps/api."""
    repo_root = Path(__file__).resolve().parents[1]
    api_dir = repo_root / "apps" / "api"

    monkeypatch.chdir(api_dir)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    sys.modules.pop("apps.api.core.config", None)

    import apps.api.core.config as config

    reloaded = importlib.reload(config)

    assert reloaded.settings.GOOGLE_CLIENT_ID == "test-client-id"
    assert reloaded.settings.GOOGLE_CLIENT_SECRET == "test-client-secret"


def test_oauth_providers_are_built_from_current_settings(monkeypatch):
    from apps.api.routers import auth

    monkeypatch.setattr(auth.settings, "GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setattr(auth.settings, "GOOGLE_CLIENT_SECRET", "client-secret")

    providers = auth._get_oauth_providers()

    assert providers["google"]["client_id"] == "client-id"
    assert providers["google"]["client_secret"] == "client-secret"
    assert "tiktok" in providers
    assert "instagram" not in providers
    assert "twitter" not in providers


def test_tiktok_provider_uses_client_key(monkeypatch):
    from apps.api.routers import auth

    monkeypatch.setattr(auth.settings, "TIKTOK_CLIENT_KEY", "tiktok-key")
    monkeypatch.setattr(auth.settings, "TIKTOK_CLIENT_SECRET", "tiktok-secret")

    providers = auth._get_oauth_providers()

    assert providers["tiktok"]["client_id"] == "tiktok-key"
    assert providers["tiktok"]["client_secret"] == "tiktok-secret"
    assert providers["tiktok"]["scopes"] == "user.info.basic"
    assert providers["tiktok"]["authorize_url"] == "https://www.tiktok.com/v2/auth/authorize/"
