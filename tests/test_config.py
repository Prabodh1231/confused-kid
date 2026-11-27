import confused_kid.config as config
from confused_kid.config import load_settings, read_dotenv, resolve_provider


def test_read_dotenv_parses_common_forms(tmp_path):
    p = tmp_path / ".env"
    p.write_text('# comment\n\nOPENROUTER_API_KEY="sk-or-123"\nexport LLM_PROVIDER=openrouter\n'
                 "OPENROUTER_MODEL='a/b:free'\nCK_MAX_TURNS=12 # inline comment\nEMPTY=\nnot a pair\n")
    assert read_dotenv(p) == {"OPENROUTER_API_KEY": "sk-or-123", "LLM_PROVIDER": "openrouter",
                              "OPENROUTER_MODEL": "a/b:free", "CK_MAX_TURNS": "12"}
    assert read_dotenv(tmp_path / "missing.env") == {}


def test_dotenv_feeds_settings_but_real_env_wins(tmp_path, monkeypatch):
    p = tmp_path / ".env"
    p.write_text("OPENROUTER_API_KEY=from-file\nCK_MAX_TURNS=12\n")
    monkeypatch.setattr(config, "DOTENV_PATH", p)
    for var in ("LLM_PROVIDER", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "CK_MAX_TURNS"):
        monkeypatch.delenv(var, raising=False)
    s = load_settings()
    assert s.provider == "openrouter" and s.api_key == "from-file" and s.max_turns == 12
    monkeypatch.setenv("CK_MAX_TURNS", "7")
    assert load_settings().max_turns == 7


def test_auto_provider_order():
    assert resolve_provider("auto", {}) == "mock"
    assert resolve_provider(None, {"ANTHROPIC_API_KEY": "k"}) == "anthropic"
    assert resolve_provider("auto", {"ANTHROPIC_API_KEY": "k", "OPENROUTER_API_KEY": "k"}) == "openrouter"
    assert resolve_provider("mock", {"OPENROUTER_API_KEY": "k"}) == "mock"
