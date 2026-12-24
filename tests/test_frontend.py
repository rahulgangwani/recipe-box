import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest


class Page(HTMLParser):
    """Collects the tabs, panels and local assets from the served page."""

    def __init__(self, html):
        super().__init__()
        self.tabs, self.panels, self.assets = [], {}, []
        self._tab = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("role") == "tab":
            self._tab = {"label": "", **attrs}
            self.tabs.append(self._tab)
        elif attrs.get("role") == "tabpanel":
            self.panels[attrs["id"]] = attrs
        if tag == "script" and "src" in attrs:
            self.assets.append(attrs["src"])
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.assets.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "button":
            self._tab = None

    def handle_data(self, data):
        if self._tab is not None:
            self._tab["label"] += data


@pytest.fixture
def page(client):
    response = client.get("/")
    assert response.status_code == 200
    return Page(response.get_data(as_text=True))


def test_page_has_the_four_tabs_in_order(page):
    assert [tab["label"] for tab in page.tabs] == [
        "Ingredients",
        "Recipe Upload",
        "Recipe List",
        "Find New Recipes",
    ]


def test_every_tab_controls_its_own_panel(page):
    assert [tab["aria-controls"] for tab in page.tabs] == list(page.panels)
    for tab in page.tabs:
        assert page.panels[tab["aria-controls"]]["aria-labelledby"] == tab["id"]


def test_only_the_first_panel_is_visible_on_load(page):
    visible = [id for id, attrs in page.panels.items() if "hidden" not in attrs]
    assert visible == ["ingredients"]


def test_assets_load_and_use_relative_paths(client, page):
    # GitHub Pages serves the site from a sub-path, so "/app.js" would break there.
    assert page.assets
    for asset in page.assets:
        assert not asset.startswith(("/", "http"))
        assert client.get(f"/{asset}").status_code == 200


@pytest.mark.parametrize("script", [
    "config.js", "app.js", "api.js", "autocomplete.js", "ingredients.js", "upload.js", "usage.js",
    "dom.js", "filters.js", "recipe-form.js", "recipes.js", "route.js",
])
def test_scripts_are_served_as_javascript(client, script):
    assert client.get(f"/{script}").mimetype == "text/javascript"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_recipe_filters():
    script = Path(__file__).with_name("filters.test.mjs")
    result = subprocess.run(["node", "--test", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
