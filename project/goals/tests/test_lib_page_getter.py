from pathlib import Path

import pytest
from mock import MagicMock, PropertyMock, patch
from selenium.common.exceptions import NoSuchElementException, WebDriverException

from ..lib.page_getter import StravaData


def _save_png(filename):
    Path(filename).write_bytes(b"png")
    return True


@pytest.fixture(autouse=True)
def _no_sleep():
    with patch("project.goals.lib.page_getter.sleep"):
        yield


@pytest.fixture
def strava(tmp_path):
    # __init__ starts a real Chrome, so build the object without it
    obj = StravaData.__new__(StravaData)
    obj._conf = {"DEBUG_DIR": str(tmp_path), "STRAVA_LEADERBOARD_ID": "1"}
    obj._browser = MagicMock(
        page_source="<html>page</html>",
        current_url="https://www.strava.com/login",
        title="Log In | Strava",
    )
    obj._browser.save_screenshot.side_effect = _save_png
    return obj


def test_dump_debug_saves_html_and_screenshot(strava, tmp_path):
    strava._dump_debug("leaderboard")

    html = tmp_path / "strava-leaderboard.html"
    assert html.read_text(encoding="utf-8") == "<html>page</html>"
    assert (tmp_path / "strava-leaderboard.png").read_bytes() == b"png"


def test_dump_debug_saves_html_when_screenshot_fails(strava, tmp_path):
    strava._browser.save_screenshot.side_effect = WebDriverException("no capture")

    strava._dump_debug("leaderboard")

    assert (tmp_path / "strava-leaderboard.html").exists()


def test_dump_debug_saves_screenshot_when_html_fails(strava, tmp_path):
    type(strava._browser).page_source = PropertyMock(
        side_effect=WebDriverException("no source")
    )

    actual = strava._dump_debug("leaderboard")

    assert (tmp_path / "strava-leaderboard.png").exists()
    assert "HTML not saved: no source" in actual


def test_dump_debug_describes_page(strava):
    actual = strava._dump_debug("leaderboard")

    assert actual == "Page: 'Log In | Strava' https://www.strava.com/login."


def test_dump_debug_drops_url_query_and_fragment(strava):
    strava._browser.current_url = "https://www.strava.com/check?token=secret#abc"

    actual = strava._dump_debug("leaderboard")

    assert "https://www.strava.com/check." in actual
    assert "secret" not in actual
    assert "abc" not in actual


def test_dump_debug_reports_first_line_of_screenshot_error(strava):
    strava._browser.save_screenshot.side_effect = WebDriverException(
        "no capture\nStacktrace: long"
    )

    actual = strava._dump_debug("leaderboard")

    assert "Screenshot not saved: no capture." in actual
    assert "Stacktrace" not in actual


def test_dump_debug_reports_screenshot_not_written(strava):
    # selenium returns False, and raises nothing, when the file cannot be written
    strava._browser.save_screenshot.side_effect = None
    strava._browser.save_screenshot.return_value = False

    actual = strava._dump_debug("leaderboard")

    assert "Screenshot not saved: file not written." in actual


def test_dump_debug_never_raises_when_browser_is_dead(strava):
    error = WebDriverException("disconnected")
    browser = type(strava._browser)
    browser.title = PropertyMock(side_effect=error)
    browser.page_source = PropertyMock(side_effect=error)
    strava._browser.save_screenshot.side_effect = error

    actual = strava._dump_debug("leaderboard")

    assert "Page unknown: disconnected." in actual
    assert "HTML not saved: disconnected." in actual
    assert "Screenshot not saved: disconnected." in actual


def test_leaderboard_error_describes_page(strava):
    strava._browser.find_element.side_effect = NoSuchElementException("x")

    with (
        patch.object(StravaData, "_login"),
        pytest.raises(NoSuchElementException) as e,
    ):
        strava._get_leaderboard("For current week.")

    assert e.value.msg.startswith("Leaderboard not found. For current week. Page: ")
    assert "https://www.strava.com/login" in e.value.msg


@pytest.mark.parametrize(
    ("missing", "message"),
    [
        ("STRAVA_USER", "Email field not found."),
        ("STRAVA_PASSWORD", "Password field not found"),
    ],
)
def test_login_field_error_describes_page(strava, missing, message):
    def fill(_, conf_name):
        if conf_name == missing:
            raise NoSuchElementException("x")

    with (
        patch.object(StravaData, "_find_and_fill_element", side_effect=fill),
        pytest.raises(NoSuchElementException) as e,
    ):
        strava._login()

    assert e.value.msg.startswith(message)
    assert "Page: 'Log In | Strava'" in e.value.msg


def test_login_button_error_describes_page(strava):
    with (
        patch.object(StravaData, "_wait_for", side_effect=NoSuchElementException("x")),
        pytest.raises(NoSuchElementException) as e,
    ):
        strava._press_login_button()

    assert e.value.msg.startswith("Login button not found. Page: ")
