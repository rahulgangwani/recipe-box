import pytest

from recipe_box import create_app


@pytest.fixture
def client(tmp_path):
    """A client with its own empty database, so tests never touch real data."""
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.db"),
        "USAGE_DATABASE": str(tmp_path / "usage.db"),
        "RECIPES_DIR": str(tmp_path / "Recipes"),
    })
    return app.test_client()
