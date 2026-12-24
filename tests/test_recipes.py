import base64
import io
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import anthropic
import pytest
from PIL import Image

from recipe_box import claude as claude_api, recipe_reader, web_page
from recipe_box.recipes import clean_url, file_stem

URL = "/api/recipes"
JAMBALAYA = {
    "is_recipe": True, "name": "Chicken Jambalaya", "description": "A one-pot dish.",
    "servings": 6, "prep_minutes": 5, "cook_minutes": 35, "total_minutes": 40,
    "ingredients": [
        {"quantity": 1.5, "unit": "lb", "name": "chicken breast", "note": "cut up"},
        {"quantity": 0.5, "unit": "", "name": "onion", "note": "diced"},
    ],
    "steps": ["Brown the chicken.", "Simmer with rice."],
    "categories": ["Cajun", "Dinner"],
    "notes": "", "source_url": "https://example.com/jambalaya/",
    "stated_macros": {"calories": 588, "fat_g": 32, "protein_g": 42, "carbs_g": 30, "fiber_g": None},
    "estimated_macros": {"calories": 610.4, "fat_g": 30, "protein_g": 45, "carbs_g": 33, "fiber_g": 2.26},
}


class FakeClaude:
    """Stands in for the API: records each request and returns a set answer."""

    def __init__(self):
        self.answer, self.stop_reason, self.error, self.requests = dict(JAMBALAYA), "end_turn", None, []
        self.messages, self.text = self, None

    def create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        text = self.text if self.text is not None else json.dumps(self.answer)
        return SimpleNamespace(
            stop_reason=self.stop_reason, _request_id="req_test",
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(input_tokens=5000, output_tokens=4000),
        )


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    fake = FakeClaude()
    monkeypatch.setattr(claude_api, "get_client", lambda: fake)
    return fake


def picture(size=(400, 300), kind="JPEG", **options):
    out = io.BytesIO()
    Image.new("RGB", size, "red").save(out, kind, **options)
    return out.getvalue()


def pdf(size=(400, 300)):
    out = io.BytesIO()
    Image.new("RGB", size, "red").save(out, "PDF")
    return out.getvalue()


def read(client, source, **form):
    if isinstance(form.get("file"), bytes):
        form["file"] = (io.BytesIO(form["file"]), "upload")
    return client.post(f"{URL}/read", data={"source": source, **form})


def draft(client):
    return read(client, "text", text="Jambalaya").get_json()["recipe"]


def save(client, recipe, image=None, **form):
    if image:
        form["image"] = (io.BytesIO(image), "picture")
    return client.post(URL, data={"recipe": json.dumps(recipe), **form})


@pytest.fixture
def folder(client):
    return Path(client.application.config["RECIPES_DIR"])


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


# ---------- Reading ----------

def test_pdf_is_read_by_sonnet_and_its_picture_is_found(client, claude):
    response = read(client, "pdf", file=pdf())
    assert response.status_code == 200
    assert response.get_json()["image"].startswith("data:image/jpeg;base64,")
    (request,) = claude.requests
    assert request["model"] == "claude-sonnet-5-6"
    assert request["messages"][0]["content"][0]["source"]["media_type"] == "application/pdf"


def test_pdf_icons_are_not_used_as_the_picture(client):
    assert read(client, "pdf", file=pdf((40, 40))).get_json()["image"] is None


def test_photo_is_read_by_opus_and_kept_as_the_picture(client, claude):
    response = read(client, "photo", file=picture())
    assert response.get_json()["image"]
    assert claude.requests[0]["model"] == "claude-opus-5-6"


def test_text_is_read_by_sonnet(client, claude):
    assert read(client, "text", text="Fry an egg").status_code == 200
    assert claude.requests[0]["model"] == "claude-sonnet-5-6"
    assert "Fry an egg" in claude.requests[0]["messages"][0]["content"][0]["text"]


def test_stated_macros_win_and_gaps_are_estimated(client):
    recipe = draft(client)
    assert recipe["macros"] == {
        "calories": 588, "fat_g": 32, "protein_g": 42, "carbs_g": 30, "fiber_g": 2.3,
    }
    assert recipe["estimated"] == ["fiber_g"]


def test_reading_saves_nothing(client, folder):
    read(client, "pdf", file=pdf())
    assert files(folder) == ["RecipeList.db"]


@pytest.mark.parametrize("source, form, field", [
    ("pdf", {}, "file"), ("pdf", {"file": b"not a pdf"}, "file"),
    ("pdf", {"file": b"%PDF-1.7 broken"}, "file"),
    ("photo", {}, "file"), ("photo", {"file": b"not a photo"}, "file"),
    ("link", {}, "url"), ("text", {"text": "  "}, "text"),
    ("text", {"text": "x" * 50_001}, "text"), ("fax", {}, None),
])
def test_bad_uploads_never_reach_the_ai(client, claude, source, form, field):
    response = read(client, source, **form)
    assert response.status_code == 400
    assert response.get_json()["field"] == field
    assert claude.requests == []


def test_oversized_upload(client):
    client.application.config["MAX_CONTENT_LENGTH"] = 1000
    response = read(client, "pdf", file=b"x" * 5000)
    assert response.status_code == 413
    assert "too large" in response.get_json()["error"]


def test_no_recipe_found(client, claude):
    claude.answer.update(is_recipe=False)
    response = read(client, "text", text="Hello")
    assert response.status_code == 422
    assert "No recipe" in response.get_json()["error"]


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_unfinished_answers_are_rejected(client, claude, stop):
    claude.stop_reason = stop
    assert read(client, "text", text="Soup").status_code == 502


@pytest.mark.parametrize("text", ["", "{\"name\": \"Sou", "{}"])
def test_garbled_answers_are_rejected(client, claude, text):
    claude.text = text
    assert read(client, "text", text="Soup").status_code == 502


def usage(client):
    return client.get("/api/usage").get_json()


def test_each_request_is_priced_by_its_model(client):
    # Sonnet: 5,000 x $2/M + 4,000 x $10/M = $0.05, which is 1% of $5. Opus costs double.
    assert usage(client) == {"credit": 5, "used": 0, "percent": 0, "recent": []}
    read(client, "text", text="Soup")
    assert (usage(client)["used"], usage(client)["percent"]) == (0.05, 1)
    read(client, "photo", file=picture())
    after = usage(client)
    assert (after["used"], after["percent"]) == (0.15, 3)
    assert [(r["purpose"], r["cost"]) for r in after["recent"]] == [("photo", 0.1), ("text", 0.05)]


def test_unusable_answers_still_count(client, claude):
    claude.stop_reason = "max_tokens"
    read(client, "text", text="Soup")
    assert usage(client)["used"] == 0.05


def test_requests_that_never_ran_cost_nothing(client, claude):
    claude.error = TypeError("no credentials")
    read(client, "text", text="Soup")
    read(client, "pdf", file=b"not a pdf")
    assert usage(client)["used"] == 0


def test_a_reading_survives_a_broken_usage_file(client, monkeypatch):
    def broken():
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr("recipe_box.usage.get_usage_db", broken)
    assert read(client, "text", text="Soup").status_code == 200


def test_credit_can_be_changed_and_restarted(client):
    read(client, "text", text="Soup")
    changed = client.put("/api/usage/credit", json={"credit": "10"}).get_json()
    assert (changed["credit"], changed["used"], changed["percent"]) == (10, 0.05, 0.5)
    restarted = client.put("/api/usage/credit", json={"credit": 20, "restart": True}).get_json()
    assert (restarted["credit"], restarted["used"]) == (20, 0)
    assert len(restarted["recent"]) == 1
    read(client, "text", text="Soup")
    assert usage(client)["used"] == 0.05


@pytest.mark.parametrize("credit", [0, -5, "", None, "lots", "nan", "inf", True, 0.001, [5]])
def test_invalid_credit_is_refused(client, credit):
    response = client.put("/api/usage/credit", json={"credit": credit})
    assert response.status_code == 400
    assert usage(client)["credit"] == 5


def test_every_model_in_use_has_a_price():
    from recipe_box.usage import PRICES

    assert {recipe_reader.READ_MODEL, recipe_reader.PHOTO_MODEL} <= set(PRICES)


def api_error(kind, status):
    import httpx2

    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return kind("no", response=httpx2.Response(status, request=request), body=None)


@pytest.mark.parametrize("error, status, words", [
    (TypeError("Could not resolve authentication method"), 503, "isn't set up"),
    (lambda: api_error(anthropic.AuthenticationError, 401), 503, "sign-in"),
    (lambda: api_error(anthropic.RateLimitError, 429), 503, "busy"),
    (lambda: api_error(anthropic.InternalServerError, 500), 502, "problem"),
])
def test_ai_problems_are_explained(client, claude, error, status, words):
    claude.error = error if isinstance(error, Exception) else error()
    response = read(client, "text", text="Soup")
    assert response.status_code == status
    assert words in response.get_json()["error"]


# ---------- Categories ----------

def categories_of(client, folder, saved):
    exported = json.loads((folder / saved.get_json()["json_path"]).read_text("utf-8"))
    db = sqlite3.connect(folder / "RecipeList.db")
    rows = {row[0] for row in db.execute("SELECT category FROM recipe_categories")}
    db.close()
    assert rows == set(exported["categories"])
    return exported["categories"]


def test_ai_suggestions_and_number_rules_are_combined(client):
    # 42 g of protein in 588 kcal earns High-protein; 30 g carbs and 40 minutes earn nothing.
    assert draft(client)["categories"] == ["Dinner", "High-protein", "Cajun"]


def test_the_ai_cannot_choose_number_based_categories(client, claude):
    read(client, "text", text="Soup")
    schema = json.dumps(claude.requests[0]["output_config"]["format"]["schema"])
    assert '"Vegan"' in schema and '"Keto"' not in schema and '"Quick"' not in schema


def test_categories_are_saved_and_optional(client, folder):
    saved = save(client, {**draft(client), "categories": ["Dinner", "Healthy"]})
    assert categories_of(client, folder, saved) == ["Dinner", "Healthy"]
    replaced = save(client, {**draft(client), "categories": []}, on_duplicate="1")
    assert categories_of(client, folder, replaced) == []


def test_own_categories_are_offered_again_with_one_spelling(client, folder):
    first = save(client, {**draft(client), "categories": [" Family  favorites ", "keto", "KETO"]})
    assert categories_of(client, folder, first) == ["Keto", "Family favorites"]
    body = read(client, "text", text="again").get_json()
    assert body["category_options"]["groups"][-1]["categories"] == ["Family favorites"]
    second = save(client, {**body["recipe"], "categories": ["family FAVORITES"]}, on_duplicate="1")
    assert categories_of(client, folder, second) == ["Family favorites"]


def test_own_categories_are_private_to_each_user(client, monkeypatch):
    save(client, {**draft(client), "categories": ["Secret"]})
    monkeypatch.setattr("recipe_box.recipes.current_user_id", lambda: 2)
    options = read(client, "text", text="x").get_json()["category_options"]
    assert options["groups"][-1]["categories"] == []


@pytest.mark.parametrize("numbers, expected", [
    ({"calories": 400, "fat_g": 32, "protein_g": 25, "carbs_g": 8, "fiber_g": 2},
     ["Keto", "Low-carb", "High-protein"]),
    ({"calories": 400, "fat_g": 26, "protein_g": 10, "carbs_g": 8, "fiber_g": 0}, ["Low-carb"]),
    ({"calories": 400, "fat_g": 30, "protein_g": 19.9, "carbs_g": 20.1, "fiber_g": 5.6}, ["High-fiber"]),
    ({"calories": 900, "fat_g": 40, "protein_g": 25, "carbs_g": 90, "fiber_g": 5}, []),
    ({"calories": 0, "fat_g": 0, "protein_g": 0, "carbs_g": 0, "fiber_g": 0}, ["Low-carb"]),
    ({"total_minutes": 30}, ["Quick"]), ({"total_minutes": 31}, []), ({"total_minutes": 0}, []),
    ({"carbs_g": "", "fiber_g": "oops", "total_minutes": "nan"}, []), ({}, []),
])
def test_number_rules(client, numbers, expected):
    response = client.get(f"{URL}/automatic-categories", query_string=numbers)
    assert response.get_json() == expected


# ---------- Links ----------

RECIPE_PAGE = """<html><head><meta property="og:image" content="/og.jpg">
<script type="application/ld+json">{"@graph": [{"@type": "WebPage"}, {"@type": ["Recipe"],
"name": "Soup", "image": [{"url": "/soup.jpg"}], "recipeIngredient": ["1 onion"],
"recipeInstructions": ["Boil"], "review": ["Lovely"]}]}</script></head>
<body><nav>Menu</nav><p>My life story</p><script>track()</script></body></html>"""


def test_page_uses_embedded_recipe_data():
    text, image = web_page.parse_page(RECIPE_PAGE, "https://example.com/a/soup")
    assert json.loads(text)["name"] == "Soup"
    assert "Lovely" not in text and "life story" not in text
    assert image == "https://example.com/soup.jpg"


def test_page_without_recipe_data_uses_visible_text():
    html = RECIPE_PAGE.replace("recipeIngredient", "other")
    text, _ = web_page.parse_page(html, "https://example.com/")
    assert text == "My life story"


def test_link_reads_the_page_and_saves_its_picture(client, claude, monkeypatch):
    monkeypatch.setattr(web_page, "read_page", lambda url: ("Soup recipe", "https://example.com/s.jpg"))
    monkeypatch.setattr(web_page, "fetch", lambda url, accept: (url, {}, picture()))
    body = read(client, "link", url="example.com/soup?utm_source=x#top").get_json()
    assert body["image"]
    assert body["recipe"]["source_url"] == "https://example.com/soup"
    assert claude.requests[0]["model"] == "claude-sonnet-5-6"


def test_link_still_works_when_its_picture_fails(client, monkeypatch):
    def fail(url, accept):
        raise web_page.FetchError("no")

    monkeypatch.setattr(web_page, "read_page", lambda url: ("Soup", "https://example.com/s.jpg"))
    monkeypatch.setattr(web_page, "fetch", fail)
    response = read(client, "link", url="https://example.com/soup")
    assert response.status_code == 200
    assert response.get_json()["image"] is None


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://192.168.1.1/", "http://10.0.0.1/",
    "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
    "http://0.0.0.0/", "file:///etc/passwd", "ftp://example.com/", "http://example.com:22/",
    "http://", "https://example.com:port/",
])
def test_private_and_unusual_links_are_refused(client, claude, url):
    response = read(client, "link", url=url)
    assert response.status_code == 422
    assert response.get_json()["suggest"] == "text"
    assert claude.requests == []


class FakePage:
    def __init__(self, status=200, body=b"", **headers):
        import email.message

        self.status, self._body, self.headers = status, io.BytesIO(body), email.message.Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value

    def read1(self, size):
        return self._body.read(size)

    def close(self):
        pass


def test_redirect_to_a_private_address_is_refused(monkeypatch):
    original = web_page._request
    first = FakePage(302, Location="http://127.0.0.1/admin")
    monkeypatch.setattr(
        web_page, "_request",
        lambda url, accept: (first, first) if "example" in url else original(url, accept),
    )
    with pytest.raises(web_page.FetchError, match="private"):
        web_page.fetch("https://example.com/")


@pytest.mark.parametrize("page, words", [
    (FakePage(403), "wouldn't let"), (FakePage(404), "doesn't exist"),
    (FakePage(302, Location="https://example.com/"), "too many"),
    (FakePage(200, b"x" * (web_page.MAX_BYTES + 1)), "too large"),
])
def test_fetch_problems_are_explained(monkeypatch, page, words):
    monkeypatch.setattr(web_page, "_request", lambda url, accept: (page, page))
    with pytest.raises(web_page.FetchError, match=words):
        web_page.fetch("https://example.com/")


# ---------- Saving ----------

def test_save_writes_database_json_and_picture(client, folder):
    response = save(client, {**draft(client), "difficulty": "Easy"}, picture())
    assert response.status_code == 201
    saved = response.get_json()
    assert files(folder) == [
        "Recipe Export/chicken-jambalaya-1.json", "Recipe Images/chicken-jambalaya-1.jpg", "RecipeList.db",
    ]
    exported = json.loads((folder / saved["json_path"]).read_text("utf-8"))
    assert exported["name"] == "Chicken Jambalaya"
    assert exported["difficulty"] == "Easy"
    assert exported["macros"]["per_serving"]["calories"] == 588
    assert exported["macros"]["total"]["calories"] == 3528
    assert exported["macros"]["estimated"] == ["fiber_g"]
    assert exported["ingredients"][0]["quantity"] == 1.5
    assert exported["image"] == saved["image_path"]

    db = sqlite3.connect(folder / "RecipeList.db")
    row = db.execute("SELECT name, difficulty, calories, fiber_g, json_path FROM recipes").fetchone()
    db.close()
    assert row == ("Chicken Jambalaya", "Easy", 588, 2.3, saved["json_path"])


def test_difficulty_and_picture_are_optional(client, folder):
    saved = save(client, draft(client)).get_json()
    assert saved["image_path"] is None
    exported = json.loads((folder / saved["json_path"]).read_text("utf-8"))
    assert exported["difficulty"] is None and exported["image"] is None


def test_saved_pictures_lose_hidden_details_and_are_resized(client, folder):
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"
    saved = save(client, draft(client), picture((3000, 2000), exif=exif)).get_json()
    data = (folder / saved["image_path"]).read_bytes()
    assert b"SecretCamera" not in data
    assert Image.open(io.BytesIO(data)).size == (1600, 1067)


def test_duplicate_needs_a_decision(client, folder):
    save(client, draft(client))
    recipe = {**draft(client), "name": "chicken jambalaya recipe", "source_url": ""}
    response = save(client, recipe)
    assert response.status_code == 409
    assert [d["name"] for d in response.get_json()["duplicates"]] == ["Chicken Jambalaya"]
    assert len(files(folder)) == 2


def test_same_link_is_a_duplicate_even_with_another_name(client):
    save(client, draft(client))
    body = read(client, "text", text="again").get_json()
    assert body["duplicates"][0]["id"] == 1
    assert save(client, {**body["recipe"], "name": "Dinner"}).status_code == 409


def test_keep_both(client, folder):
    save(client, draft(client))
    assert save(client, draft(client), on_duplicate="keep").status_code == 201
    assert len([f for f in files(folder) if f.endswith(".json")]) == 2


def test_replace_removes_the_old_files(client, folder):
    save(client, draft(client), picture())
    response = save(client, {**draft(client), "name": "Jambalaya II"}, on_duplicate="1")
    assert response.status_code == 200
    assert files(folder) == ["Recipe Export/jambalaya-ii-1.json", "RecipeList.db"]


def test_replace_only_accepts_a_listed_duplicate(client):
    save(client, draft(client))
    assert save(client, draft(client), on_duplicate="99").status_code == 409


def test_failed_save_leaves_nothing_behind(client, folder, monkeypatch):
    import recipe_box.recipes as recipes

    recipe, write = draft(client), recipes.write_file

    def fail_on_json(path, data):
        if path.suffix == ".json":
            raise OSError("disk full")
        write(path, data)

    monkeypatch.setattr(recipes, "write_file", fail_on_json)
    with pytest.raises(OSError):
        save(client, recipe, picture())
    monkeypatch.undo()
    assert files(folder) == ["RecipeList.db"]


@pytest.mark.parametrize("change, field", [
    ({"name": " "}, "name"), ({"servings": 0}, "servings"), ({"servings": ""}, "servings"),
    ({"servings": "nan"}, "servings"), ({"ingredients": []}, "ingredients"),
    ({"ingredients": ["egg"]}, "ingredients"), ({"ingredients": [{"quantity": 1}]}, "ingredients"),
    ({"ingredients": [{"name": "egg", "quantity": -1}]}, "ingredients"),
    ({"steps": ["", " "]}, "steps"), ({"difficulty": "Impossible"}, "difficulty"),
    ({"difficulty": ["Easy"]}, "difficulty"), ({"prep_minutes": "ages"}, "prep_minutes"),
    ({"categories": ["x" * 41]}, "categories"), ({"categories": [5]}, "categories"),
    ({"categories": [str(i) for i in range(41)]}, "categories"),
    ({"macros": {}}, "calories"), ({"source": "fax"}, None), ({"source": ["pdf"]}, None),
])
def test_invalid_recipes_are_not_saved(client, folder, change, field):
    response = save(client, {**draft(client), **change})
    assert response.status_code == 400
    assert response.get_json()["field"] == field
    assert files(folder) == ["RecipeList.db"]


def test_other_sites_cannot_post(client, claude):
    response = client.post(
        f"{URL}/read", data={"source": "text", "text": "x"}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403
    assert claude.requests == []
    same = client.post(
        f"{URL}/read", data={"source": "text", "text": "x"}, headers={"Origin": "http://localhost"}
    )
    assert same.status_code == 200


@pytest.mark.parametrize("url, cleaned", [
    ("https://Example.com/a/?utm_medium=x&id=2#c", "https://example.com/a?id=2"),
    ("javascript:alert(1)", ""), ("", ""), (None, ""), ("https://[bad", ""),
])
def test_clean_url(url, cleaned):
    assert clean_url(url) == cleaned


@pytest.mark.parametrize("name, stem", [
    ("Crème Brûlée!", "creme-brulee-3"), ("../../etc/passwd", "etc-passwd-3"), ("寿司", "recipe-3"),
])
def test_file_names_are_safe(name, stem):
    assert file_stem(name, 3) == stem


JAMBALAYA_PDF = Path(__file__).parent.parent / "Example Recipe - Chicken Jambalaya.pdf"


@pytest.mark.skipif(not JAMBALAYA_PDF.exists(), reason="The example PDF isn't in Git")
def test_example_pdf_is_accepted_and_has_a_picture(client, claude):
    data = JAMBALAYA_PDF.read_bytes()
    response = read(client, "pdf", file=data)
    assert response.status_code == 200
    assert response.get_json()["image"]
    sent = claude.requests[0]["messages"][0]["content"][0]["source"]["data"]
    assert base64.b64decode(sent) == data
