"""JSON API. Each tab's endpoints get added here as the tab is built."""

from flask import Blueprint, jsonify

api = Blueprint("api", __name__)


@api.get("/health")
def health():
    return jsonify(status="ok")
