"""Fetch a recipe web page, or a picture from one.

The address comes from the user, so every hop is checked: only ordinary web ports,
and never a private address, which could expose things on the server's own network.
"""

import http.client
import ipaddress
import json
import socket
import ssl
import time
import zlib
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

from .errors import Invalid

TIMEOUT = 10
DEADLINE = 25
MAX_REDIRECTS = 5
MAX_BYTES = 10 * 1024 * 1024
MAX_TEXT = 150_000
PASTE = "Copy the recipe from the page and use Paste text instead."


class FetchError(Invalid):
    def __init__(self, message):
        super().__init__("url", message, 422, suggest="text")


def _public_address(host, port):
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise FetchError("That site couldn't be found. Check the link.") from None
    addresses = [info[4][0] for info in found]
    if not all(ipaddress.ip_address(address).is_global for address in addresses):
        raise FetchError("That link points to a private address, so it can't be opened.")
    return addresses[0]


def _request(url, accept):
    parts = urlsplit(url)
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        host = (parts.hostname or "").encode("idna").decode()
    except (ValueError, UnicodeError):
        raise FetchError("Enter a full link, starting with https://") from None
    if parts.scheme not in ("http", "https") or not host or port not in (80, 443):
        raise FetchError("Enter a full link, starting with https://")

    # Connect to the exact address that was checked, so it can't change in between.
    sock = socket.create_connection((_public_address(host, port), port), TIMEOUT)
    try:
        if parts.scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        connection = http.client.HTTPConnection(host, port, timeout=TIMEOUT)
        connection.sock = sock
        target = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        connection.request("GET", target, headers={
            "Host": host, "User-Agent": "RecipeBox/1.0", "Accept": accept,
            "Accept-Encoding": "gzip", "Connection": "close",
        })
        return connection.getresponse(), sock
    except BaseException:
        sock.close()
        raise


def _read_body(response, deadline):
    unzip = None
    if response.headers.get("Content-Encoding", "").lower() == "gzip":
        unzip = zlib.decompressobj(wbits=31)
    body = bytearray()
    while chunk := response.read1(65536):
        body += unzip.decompress(chunk, MAX_BYTES + 1) if unzip else chunk
        if len(body) > MAX_BYTES:
            raise FetchError(f"That page is too large to read. {PASTE}")
        if time.monotonic() > deadline:
            raise TimeoutError
    return bytes(body)


def fetch(url, accept="text/html"):
    """Return (final_url, headers, body), following redirects."""
    deadline = time.monotonic() + DEADLINE
    try:
        for _ in range(MAX_REDIRECTS + 1):
            response, sock = _request(url, accept)
            try:
                location = response.headers.get("Location")
                if response.status in (301, 302, 303, 307, 308) and location:
                    url = urljoin(url, location)
                    continue
                if response.status in (404, 410):
                    raise FetchError("That page doesn't exist. Check the link.")
                if response.status != 200:
                    raise FetchError(f"The site wouldn't let the app read that page. {PASTE}")
                return url, response.headers, _read_body(response, deadline)
            finally:
                response.close()
                sock.close()
    except (OSError, ValueError, http.client.HTTPException, zlib.error):
        raise FetchError(f"The site didn't respond properly. {PASTE}") from None
    raise FetchError(f"The link redirects too many times. {PASTE}")


class _Page(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "footer", "iframe"}

    def __init__(self, html):
        super().__init__()
        self.text, self.linked_data, self.og_image = [], [], None
        self._skipping, self._json = [], None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and (attrs.get("type") or "").lower() == "application/ld+json":
            self._json = []
        if tag in self.SKIP:
            self._skipping.append(tag)
        if tag == "meta" and attrs.get("property") == "og:image" and not self.og_image:
            self.og_image = attrs.get("content")

    def handle_endtag(self, tag):
        if tag == "script" and self._json is not None:
            self.linked_data.append("".join(self._json))
            self._json = None
        if tag in self._skipping:
            while self._skipping.pop() != tag:
                pass

    def handle_data(self, data):
        if self._json is not None:
            self._json.append(data)
        elif not self._skipping and data.strip():
            self.text.append(data.strip())


def _find_recipe(node):
    """Find the schema.org Recipe that most recipe sites embed for search engines."""
    if isinstance(node, list):
        return next((found for item in node if (found := _find_recipe(item))), None)
    if not isinstance(node, dict):
        return None
    types = node.get("@type")
    if "Recipe" in (types if isinstance(types, list) else [types]):
        return node
    return _find_recipe(list(node.values()))


def _image_url(value):
    if isinstance(value, list):
        return next((url for item in value if (url := _image_url(item))), None)
    if isinstance(value, dict):
        return _image_url(value.get("url"))
    return value if isinstance(value, str) and value else None


def parse_page(html, url):
    """Return (recipe text for the AI, picture URL or None)."""
    page = _Page(html)
    recipe = None
    for block in page.linked_data:
        try:
            recipe = recipe or _find_recipe(json.loads(block, strict=False))
        except (ValueError, RecursionError):
            continue
    if recipe and recipe.get("recipeIngredient") and recipe.get("recipeInstructions"):
        keep = {k: v for k, v in recipe.items() if k not in ("review", "comment", "video", "image")}
        text = json.dumps(keep, ensure_ascii=False)
    else:
        text = "\n".join(page.text)
    if len(text) > MAX_TEXT:
        raise FetchError(f"That page is too long to read. {PASTE}")
    image = _image_url((recipe or {}).get("image")) or page.og_image
    return text, urljoin(url, image) if image else None


def read_page(url):
    final_url, headers, body = fetch(url)
    if headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
        raise FetchError("That link isn't a web page. If it's a PDF, download it and upload it here.")
    try:
        html = body.decode(headers.get_content_charset() or "utf-8")
    except (LookupError, UnicodeDecodeError):
        html = body.decode("cp1252", errors="replace")
    return parse_page(html, final_url)
