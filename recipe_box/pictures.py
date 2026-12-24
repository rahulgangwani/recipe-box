"""Clean up recipe pictures and pull them out of PDFs."""

import io
import warnings

from PIL import Image, ImageOps
from pypdf import PdfReader

from .errors import Invalid

FORMATS = ["JPEG", "PNG", "WEBP", "GIF"]
MAX_SIDE = 1600
MAX_PIXELS = 50_000_000
MAX_PDF_PAGES = 20


def _to_jpeg(image):
    if image.width * image.height > MAX_PIXELS:
        raise ValueError("too many pixels")
    image = ImageOps.exif_transpose(image)
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    if image.mode != "RGB":
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    out = io.BytesIO()
    # Saving afresh also drops hidden details such as where a photo was taken.
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def clean_picture(data, field="file"):
    """Return the picture as a reasonably sized JPEG."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            return _to_jpeg(Image.open(io.BytesIO(data), formats=FORMATS))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Invalid(field, "That picture can't be read. Use a JPEG, PNG, WebP or GIF.") from None


def check_pdf(data):
    if b"%PDF-" not in data[:1024]:
        raise Invalid("file", "That file isn't a PDF.")
    try:
        encrypted = PdfReader(io.BytesIO(data)).is_encrypted
    except Exception:  # pypdf raises many kinds of error on damaged files
        raise Invalid("file", "That PDF is damaged and can't be read.") from None
    if encrypted:
        raise Invalid("file", "That PDF is password-protected. Upload an unlocked copy.")


def picture_from_pdf(data):
    """Return the largest photo-shaped picture in a PDF, or None."""
    best, best_size = None, 0
    try:
        for page in PdfReader(io.BytesIO(data)).pages[:MAX_PDF_PAGES]:
            for name in page.images.keys():
                try:
                    image = page.images[name].image
                    width, height = image.size
                    # Skip icons, logos and rules.
                    if min(width, height) < 100 or max(width, height) > 3 * min(width, height):
                        continue
                    if width * height > best_size:
                        best, best_size = _to_jpeg(image), width * height
                except Exception:
                    continue  # One unreadable picture shouldn't hide the others.
    except Exception:
        pass  # A picture is a bonus: never fail the upload over it.
    return best
