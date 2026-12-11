"""HASP's settings: a profile overrides the environment, which only gives
defaults; the shipped profiles name their homes."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hasp_settings import ProfileError, load  # noqa: E402

HERE = Path(__file__).resolve().parents[1]

# An environment as .env gives it: another home's areas and config.
ENV = {
    "HA_TOKEN": "token-from-env",
    "HA_URL": "ws://env-host:8123/api/websocket",
    "AREAS": "lab308",
    "SEMANTIC_CONFIG": "lab308.yaml",
    "BASE_WS_URI": "http://localhost:8080/",
    "CLOCK_ENTITY": "sensor.env_clock",
}


# -- precedence --------------------------------------------------------------------


class TestPrecedence:
    def test_no_profile_uses_the_environment(self):
        settings = load(env=ENV)
        assert settings.areas == {"lab308"}
        assert settings.semantic_config == "lab308.yaml"
        assert settings.clock_entity == "sensor.env_clock"
        assert settings.ha_base_url == "http://env-host:8123"
        assert settings.profile_path is None

    def test_the_profile_overrides_every_variable_it_sets(self):
        settings = load(env=ENV, profile="beia")
        assert settings.areas == {"peroni_22", "garaj", "telemetrie",
                                  "invertoare", "solaredge"}
        assert settings.clock_entity == "sensor.sim_time"
        assert settings.ha_url == "ws://localhost:8123/api/websocket"
        # The profile is its own semantic config, whatever SEMANTIC_CONFIG says.
        assert settings.semantic_config == str(HERE / "beia.yaml")
        assert settings.port == 8080

    def test_what_the_profile_leaves_out_comes_from_the_environment(self):
        assert load(env=ENV, profile="beia").ha_token == "token-from-env"

    def test_an_empty_profile_value_still_overrides(self):
        """lab308e runs in real time even when the shell names a clock."""
        assert load(env=ENV, profile="lab308e").clock_entity == ""

    def test_hasp_profile_variable_selects_the_profile(self):
        settings = load(env={**ENV, "HASP_PROFILE": "lab308e"})
        assert settings.areas == {"lab308e"}

    def test_the_profile_argument_beats_hasp_profile(self):
        """A profile passed to load wins over HASP_PROFILE."""
        settings = load(env={**ENV, "HASP_PROFILE": "lab308e"}, profile="beia")
        assert "garaj" in settings.areas

    def test_defaults_without_anything(self):
        settings = load(env={})
        assert settings.ha_url == "ws://localhost:8123/api/websocket"
        assert settings.base_ws_uri == "http://localhost:8080/"
        assert settings.areas == set()
        assert (settings.host, settings.port) == ("0.0.0.0", 8080)


# -- profiles ------------------------------------------------------------------------


class TestProfiles:
    def test_unknown_profile_names_the_known_ones(self):
        with pytest.raises(ProfileError, match="beia"):
            load(env=ENV, profile="no-such-home")

    def test_unknown_keys_are_refused(self, tmp_path):
        path = tmp_path / "bad.yaml"
        path.write_text("hasp:\n  area: [x]\n")
        with pytest.raises(ProfileError, match="area"):
            load(env=ENV, profile=str(path))

    def test_a_path_works_and_areas_may_be_a_string(self, tmp_path):
        path = tmp_path / "home.yaml"
        path.write_text("hasp:\n  areas: 'a, b'\n  port: 9000\n")
        settings = load(env={"HA_TOKEN": "t"}, profile=str(path))
        assert settings.areas == {"a", "b"}
        assert settings.base_ws_uri == "http://localhost:9000/"


# -- the .env layer ---------------------------------------------------------------------


class TestDotenvLayer:
    def test_profile_beats_shell_beats_dotenv(self, tmp_path, monkeypatch):
        """.env gives defaults; the shell overrides it; the profile overrides both."""
        dotenv = tmp_path / ".env"
        dotenv.write_text("HA_TOKEN=from-dotenv\nAREAS=lab308\nCLOCK_ENTITY=sensor.dotenv\n")
        monkeypatch.setenv("HASP_DOTENV", str(dotenv))
        monkeypatch.delenv("HA_TOKEN", raising=False)
        monkeypatch.delenv("AREAS", raising=False)
        monkeypatch.setenv("CLOCK_ENTITY", "sensor.shell")

        # 1. No profile: .env fills what the shell leaves out.
        plain = load()
        assert (plain.ha_token, plain.areas, plain.clock_entity) == \
            ("from-dotenv", {"lab308"}, "sensor.shell")

        # 2. A profile overrides both layers for what it sets.
        beia = load(profile="beia")
        assert "garaj" in beia.areas and beia.clock_entity == "sensor.sim_time"
        assert beia.ha_token == "from-dotenv"

    def test_empty_hasp_dotenv_reads_no_file(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HASP_DOTENV", "")
        monkeypatch.delenv("HA_TOKEN", raising=False)
        assert load().ha_token == ""
