from pathlib import Path

import pytest

from refinekey.config import Config, Entry, copy_default_config, default_config_path, load_config


def test_default_path_uses_appdata(monkeypatch):
    monkeypatch.setattr("refinekey.config.sys.platform", "win32")
    monkeypatch.setenv("APPDATA", r"C:\Users\Example\AppData\Roaming")
    assert default_config_path() == Path(r"C:\Users\Example\AppData\Roaming") / "RefineKey" / "config.toml"


def test_default_path_uses_xdg_config_home_on_linux(monkeypatch, tmp_path):
    monkeypatch.setattr("refinekey.config.sys.platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert default_config_path() == tmp_path / "refinekey" / "config.toml"


def test_load_multiple_entries(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('''[menu]
hotkey = "<ctrl>+m"
[[entries]]
name = "Improve"
hotkey = "<ctrl>+r"
prompt = " Improve this "
[[entries]]
name = "Shorten"
prompt = "be brief"
''')
    assert load_config(path) == Config(
        (Entry("Improve this", "Improve", "<ctrl>+r"), Entry("be brief", "Shorten")),
        "<ctrl>+m",
    )


def test_load_optional_openai_api_key(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('''[openai]
api_key = " configured-secret "
[menu]
hotkey = "<ctrl>+m"
[[entries]]
name = "Improve"
prompt = "Improve this"
''')

    assert load_config(path).openai_api_key == "configured-secret"


def test_load_service_configuration(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('''[service]
base_url = "https://llm.example.com/llmaas/v1"
api_key = "service-secret"
model = "fast"
[menu]
hotkey = "<ctrl>+m"
[[entries]]
name = "Improve"
prompt = "Improve this"
''')

    config = load_config(path)
    assert config.service_base_url == "https://llm.example.com/llmaas/v1"
    assert config.service_api_key == "service-secret"
    assert config.service_model == "fast"
    assert config.service_api_type == "chat_completions"


def test_rejects_service_endpoint_url_instead_of_api_root(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('''[service]
base_url = "https://llm.example.com/llmaas/v1/chat/completions"
[menu]
hotkey = "<ctrl>+m"
[[entries]]
name = "Improve"
prompt = "Improve this"
''')

    with pytest.raises(RuntimeError, match="service.base_url"):
        load_config(path)


@pytest.mark.parametrize("contents, message", [
    ('[menu]\nhotkey="x"', "'entries'"),
    ('[menu]\nhotkey="x"\n[[entries]]\nname="N"', "prompt"),
    ('[menu]\nhotkey="x"\n[[entries]]\nprompt="P"', "name, a hotkey"),
    ('[[entries]]\nname="N"\nprompt="P"', "'menu'"),
    ('[menu]\nhotkey="x"\n[[entries]]\nhotkey="x"\nprompt="P"', "unique"),
    ('openai="secret"\n[menu]\nhotkey="x"\n[[entries]]\nname="N"\nprompt="P"', "'openai'"),
    ('[openai]\napi_key=""\n[menu]\nhotkey="x"\n[[entries]]\nname="N"\nprompt="P"', "openai.api_key"),
    ('[service]\napi_type="other"\n[menu]\nhotkey="x"\n[[entries]]\nname="N"\nprompt="P"', "service.api_type"),
])
def test_invalid_config(contents, message, tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(contents)
    with pytest.raises(RuntimeError, match=message):
        load_config(path)


def test_copy_default_config(tmp_path):
    destination = tmp_path / "nested" / "config.toml"
    assert copy_default_config(destination) == destination
    assert load_config(destination).entries
    with pytest.raises(RuntimeError, match="already exists"):
        copy_default_config(destination)
