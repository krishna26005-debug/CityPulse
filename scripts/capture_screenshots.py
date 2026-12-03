"""Capture full-page screenshots of a running CityPulse app with headless Chromium.

Usage: python scripts/capture_screenshots.py [--url http://localhost:8501] [--out docs/screenshots]
Also reports page load time and any visible Streamlit exception per page.
"""
import argparse
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = [("overview", ""), ("geography", "geography"), ("time_patterns", "time_patterns"),
         ("forecasts", "forecasts"), ("allocation", "allocation"), ("incoming", "incoming"),
         ("methodology", "methodology")]


def wait_ready(page, timeout=90):
    page.wait_for_selector('[data-testid="stApp"]', timeout=timeout * 1000)
    page.wait_for_selector('[data-testid="stMainBlockContainer"] h1', timeout=timeout * 1000)
    t0 = time.time()
    while time.time() - t0 < timeout:
        running = page.locator('[data-testid="stStatusWidget"]').count()
        if running == 0 and page.locator('[data-testid="stMainBlockContainer"]').count():
            time.sleep(1.5)
            if page.locator('[data-testid="stStatusWidget"]').count() == 0:
                return
        time.sleep(0.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--out", default="docs/screenshots")
    ap.add_argument("--pages", default=",".join(p for p, _ in PAGES))
    ap.add_argument("--height", default="2400", help="viewport height (Streamlit scrolls inside the page)")
    ap.add_argument("--click", default="", help="button label to click on the incoming page before capture")
    ap.add_argument("--suffix", default="", help="appended to file names, e.g. _after_batch")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    wanted = set(a.pages.split(","))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": int(a.height)})
        for name, path in PAGES:
            if name not in wanted:
                continue
            t = time.time()
            page.goto(f"{a.url}/{path}")
            wait_ready(page)
            if page.locator(".js-plotly-plot .geo").count():   # map: wait until the zone shapes are drawn
                page.wait_for_function("document.querySelectorAll('.choroplethlocation').length > 0", timeout=60000)
                time.sleep(1)
            if name == "incoming" and a.click:
                page.get_by_role("button", name=a.click).click()
                time.sleep(1)
                wait_ready(page)
            elapsed = time.time() - t
            exc = page.locator('[data-testid="stException"]').count()
            errs = page.locator('[data-testid="stAlertContentError"]').all_inner_texts()
            page.screenshot(path=str(out / f"{name}{a.suffix}.png"), full_page=True)
            print(f"{name:14s} loaded in {elapsed:5.1f}s  exceptions={exc}  errors={errs}")
        browser.close()


if __name__ == "__main__":
    main()
