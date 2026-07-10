import asyncio

import pytest

from harness.showcase.interact import (
    execute_steps,
    interaction_leaderboard,
    normalize_steps,
    score_interaction,
)


class FakeKeyboard:
    def __init__(self, page: "FakePage") -> None:
        self.page = page

    async def press(self, key: str) -> None:
        self.page.pressed.append(key)


class FakePage:
    """Minimal Playwright-page stand-in: selectors map to element text."""

    def __init__(self, elements: dict[str, str], body_text: str = "") -> None:
        self.elements = elements
        self.body_text = body_text
        self.clicked: list[str] = []
        self.filled: list[tuple[str, str]] = []
        self.pressed: list[str] = []
        self.keyboard = FakeKeyboard(self)

    async def click(self, selector: str, timeout: int = 0) -> None:
        if selector not in self.elements:
            raise RuntimeError(f"no element: {selector}")
        self.clicked.append(selector)

    async def fill(self, selector: str, text: str, timeout: int = 0) -> None:
        if selector not in self.elements:
            raise RuntimeError(f"no element: {selector}")
        self.filled.append((selector, text))

    async def press(self, selector: str, key: str, timeout: int = 0) -> None:
        if selector not in self.elements:
            raise RuntimeError(f"no element: {selector}")
        self.pressed.append(key)

    async def wait_for_timeout(self, ms: int) -> None:
        pass

    async def wait_for_selector(self, selector: str, timeout: int = 0) -> None:
        if selector not in self.elements:
            raise RuntimeError(f"timeout waiting for {selector}")

    async def inner_text(self, selector: str) -> str:
        return self.body_text


def test_normalize_steps_rejects_unknown_action() -> None:
    with pytest.raises(ValueError, match="unknown interaction action"):
        normalize_steps([{"action": "hover", "selector": "#x"}], "t1")


def test_normalize_steps_requires_fields() -> None:
    with pytest.raises(ValueError, match="requires 'selector'"):
        normalize_steps([{"action": "click"}], "t1")


def test_execute_steps_continues_after_failure() -> None:
    page = FakePage({"#inc": "button"}, body_text="Count: 1")
    steps = normalize_steps(
        [
            {"action": "click", "selector": "#missing"},
            {"action": "click", "selector": "#inc"},
            {"action": "expect_text", "text": "Count: 1"},
            {"action": "expect_not_text", "text": "Error"},
            {"action": "expect_selector", "selector": "#inc"},
        ]
    )
    results = asyncio.run(execute_steps(page, steps))
    assert [item["ok"] for item in results] == [False, True, True, True, True]
    assert "no element" in results[0]["error"]
    assert page.clicked == ["#inc"]


def test_execute_steps_expect_text_failure() -> None:
    page = FakePage({}, body_text="hello")
    results = asyncio.run(execute_steps(page, normalize_steps([{"action": "expect_text", "text": "goodbye"}])))
    assert results[0]["ok"] is False
    assert "text not found" in results[0]["error"]


def test_score_interaction_includes_page_error_check() -> None:
    steps = [{"index": 0, "action": "click", "ok": True, "error": None}]
    clean = score_interaction(steps, [], [])
    assert clean["score"] == 1.0
    assert clean["passed"] is True

    broken = score_interaction(steps, ["TypeError: x is undefined"], ["console boom"])
    assert broken["checks"] == 2
    assert broken["passed_checks"] == 1
    assert broken["score"] == 0.5
    assert broken["passed"] is False


def test_interaction_leaderboard_orders_by_score() -> None:
    leaderboard = interaction_leaderboard(
        [
            {"model_name": "alpha", "score": 1.0, "passed": True},
            {"model_name": "alpha", "score": 0.5, "passed": False},
            {"model_name": "beta", "score": 0.9, "passed": False, "error": "artifact load failed"},
        ]
    )
    assert leaderboard[0]["model_name"] == "beta"
    by_name = {item["model_name"]: item for item in leaderboard}
    assert by_name["alpha"]["rows"] == 2
    assert by_name["alpha"]["passed_rows"] == 1
    assert abs(by_name["alpha"]["avg_interaction_score"] - 0.75) < 1e-9
    assert by_name["beta"]["errors"] == 1
