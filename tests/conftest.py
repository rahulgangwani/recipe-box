import pytest

from recipe_box import create_app


@pytest.fixture
def client():
    return create_app({"TESTING": True}).test_client()
