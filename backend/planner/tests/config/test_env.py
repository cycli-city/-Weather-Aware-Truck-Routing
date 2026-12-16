"""Environment parsing fails fast and precisely on malformed configuration."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from django.core.exceptions import ImproperlyConfigured

from config.env import env_bool, env_float, env_int, env_list, env_optional_str, env_str

NAME = "WXROUTE_TEST_SETTING"
SetEnv = Callable[[str | None], None]


@pytest.fixture
def setenv(monkeypatch: pytest.MonkeyPatch) -> SetEnv:
    """Set (or, with None, unset) the variable under test."""

    def set_value(value: str | None) -> None:
        if value is None:
            monkeypatch.delenv(NAME, raising=False)
        else:
            monkeypatch.setenv(NAME, value)

    return set_value


def test_strings_are_trimmed_and_blank_means_unset(setenv: SetEnv) -> None:
    setenv("  value  ")
    assert env_str(NAME) == "value"
    setenv("   ")
    assert env_str(NAME, "fallback") == "fallback"
    assert env_optional_str(NAME) is None


def test_a_required_string_must_be_present(setenv: SetEnv) -> None:
    setenv(None)
    with pytest.raises(ImproperlyConfigured, match=f"{NAME} is required"):
        env_str(NAME)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", True),
        ("TRUE", True),
        ("yes", True),
        ("on", True),
        ("0", False),
        ("off", False),
        ("", False),
    ],
)
def test_booleans(setenv: SetEnv, raw: str, expected: bool) -> None:
    setenv(raw)
    assert env_bool(NAME, default=not expected) is expected


def test_booleans_reject_anything_else(setenv: SetEnv) -> None:
    setenv("maybe")
    with pytest.raises(ImproperlyConfigured, match="must be a boolean"):
        env_bool(NAME, default=False)
    setenv(None)
    assert env_bool(NAME, default=True) is True


def test_integers_validate_type_and_minimum(setenv: SetEnv) -> None:
    setenv(None)
    assert env_int(NAME, 7) == 7
    setenv("42")
    assert env_int(NAME, 7, minimum=0) == 42
    setenv("4.2")
    with pytest.raises(ImproperlyConfigured, match="must be an integer"):
        env_int(NAME, 7)
    setenv("-1")
    with pytest.raises(ImproperlyConfigured, match=">= 0"):
        env_int(NAME, 7, minimum=0)


def test_floats_validate_type_and_minimum(setenv: SetEnv) -> None:
    setenv("")
    assert env_float(NAME, 1.5) == 1.5
    setenv("2.5")
    assert env_float(NAME, 1.5, minimum=1.0) == 2.5
    setenv("fast")
    with pytest.raises(ImproperlyConfigured, match="must be a number"):
        env_float(NAME, 1.5)
    setenv("0.5")
    with pytest.raises(ImproperlyConfigured, match=r">= 1\.0"):
        env_float(NAME, 1.5, minimum=1.0)


def test_lists_split_on_commas_and_drop_blanks(setenv: SetEnv) -> None:
    setenv(None)
    assert env_list(NAME, ["a"]) == ["a"]
    setenv(" a, b ,, c ")
    assert env_list(NAME, []) == ["a", "b", "c"]
    setenv("")
    assert env_list(NAME, ["a"]) == []  # explicitly empty, unlike unset
