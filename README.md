# Recipe Box

A web app for keeping track of ingredients and recipes. HTML front end, Python (Flask) backend.

| Tab | Status |
|---|---|
| Ingredients | Working |
| Recipe Upload | Working |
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

Your ingredients are saved in `Ingredients/IngredientsList.db`, which stays out of Git. Set the `RECIPE_BOX_DB` environment variable to use a different file.

There is no login yet: the app runs as a single development user.

## Setting up the AI

Recipe Upload uses the Claude API to read recipes and estimate macros, billed to your own [Claude Console](https://platform.claude.com) account. Use either:

- **Browser sign-in:** `ant auth login` ([install the ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).
- **API key:** create one in the Console and put it in a file named `.env` in this folder, as `ANTHROPIC_API_KEY=your-key`. Git ignores that file.

Restart the app afterwards. PDFs, links and pasted text use Claude Sonnet 5.6. Food photos use Claude Opus 5.6. The models are set in `recipe_box/recipe_reader.py`.

The bar at the top of the app compares what its AI requests have cost with the credit you've added. Select **Change** to set the amount, or to start again from zero after a top-up. It only counts requests made by this app, using the prices in `recipe_box/usage.py`; the Console has the official balance. The history is kept in `Usage/AIUsage.db`, which stays out of Git.

## Recipes

Every upload opens a form to check before anything is saved. Saved recipes are kept in `Recipes/`, which stays out of Git:

- `RecipeList.db`: the master list, with macros per serving, difficulty and the path to each export
- `Recipe Export/`: one JSON file per recipe
- `Recipe Images/`: pictures

Categories are suggested by the AI, except the ones that follow a recipe's numbers. Those, and the full list, are in `recipe_box/categories.py`.

Set `RECIPE_BOX_RECIPES` to use a different folder.

## Expiration dates

Adding an ingredient estimates its expiration date from the food, where it's stored and the date it was added. The estimates are in `recipe_box/shelf_life.py`. Meat, fish, egg, deli and leftover times follow the [FoodSafety.gov cold storage chart](https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts); the rest are cautious general estimates. If there's no estimate, the app asks for a date. A date printed on the package always beats an estimate.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Tests cover the API, the page structure and response times. They also run on GitHub for every push to `main` and every pull request.

## Layout

```
frontend/      HTML, CSS and JavaScript (config.js sets where the API lives)
recipe_box/    Flask app: API, databases, AI recipe reading, AI costs and shelf-life estimates
tests/         pytest suite
```
