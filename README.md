# Recipe Box

A web app for keeping track of ingredients and recipes. HTML front end, Python (Flask) backend.

| Tab | Status |
|---|---|
| Ingredients | Not built yet |
| Recipe Upload | Not built yet |
| Recipe List | Not built yet |
| Find New Recipes | Not built yet |

## Running it locally

Needs Python 3.13. In PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m recipe_box
```

Then open http://127.0.0.1:5000.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Tests cover the API, the page structure and response times. They also run on GitHub for every push to `main` and every pull request.

## Layout

```
frontend/      HTML, CSS and JavaScript (config.js sets where the API lives)
recipe_box/    Flask app; api.py holds the JSON endpoints
tests/         pytest suite
```
