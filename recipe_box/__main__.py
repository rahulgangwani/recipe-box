"""Run the development server: python -m recipe_box"""

from dotenv import load_dotenv

from . import ROOT, create_app

if __name__ == "__main__":
    load_dotenv(ROOT / ".env")  # Private settings, such as an API key.
    create_app().run(host="127.0.0.1", port=5000, debug=True)
