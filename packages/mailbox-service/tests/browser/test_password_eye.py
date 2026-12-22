"""The eye beside a password field, in a browser: it shows what was
typed and hides it again, its icon follows, and the fields of the card
Change your password stand one under another, each as wide."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import browser_admin
from .conftest import apart, served, sign_in

FIELDS = ("#f-new", "#f-repeat")
# Which of the two icons of an eye is drawn: 0 the open one, 1 the struck.
DRAWN = """button => [...button.querySelectorAll("svg")]
    .findIndex(svg => getComputedStyle(svg).display !== "none")"""


def test_the_eye_shows_and_hides_and_the_fields_stand_alike(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/password")
        boxes = [page.locator(one).bounding_box() for one in FIELDS]
        assert all(boxes)
        lefts = {round(box["x"], 1) for box in boxes if box}
        widths = {round(box["width"], 1) for box in boxes if box}
        tops = [box["y"] for box in boxes if box]
        assert len(lefts) == 1 and len(widths) == 1, (lefts, widths)
        assert tops == sorted(tops) and len(set(tops)) == len(FIELDS)
        field = page.locator("#f-new")
        eye = page.locator('[data-reveal="f-new"]')
        field.fill("typed here")
        assert eye.evaluate(DRAWN) == 0
        eye.click()
        expect(field).to_have_attribute("type", "text")
        expect(eye).to_have_attribute("aria-pressed", "true")
        # The tooltip says what a click does now, the name stays.
        expect(eye).to_have_attribute("title", "Hide the new password")
        expect(eye).to_have_attribute("aria-label", "Show the new password")
        assert eye.evaluate(DRAWN) == 1
        eye.click()
        expect(field).to_have_attribute("type", "password")
        expect(eye).to_have_attribute("title", "Show the new password")
        assert eye.evaluate(DRAWN) == 0
        height = field.bounding_box()
        button = eye.bounding_box()
        assert height and button and abs(height["height"] - button["height"]) < 0.6


def test_the_eye_works_on_the_sign_in_page(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        page.goto(f"{base}/ui/login")
        page.fill("#f-password", "typed here")
        page.click('[data-reveal="f-password"]')
        expect(page.locator("#f-password")).to_have_attribute("type", "text")
