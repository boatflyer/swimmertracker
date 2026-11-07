from io import BytesIO
import warnings

from PIL import Image, UnidentifiedImageError

from swimresults.clubs.branding import repository
from swimresults.clubs.repository import fetch_current_club
from swimresults.platform.transactions import transaction
from swimresults.shared.branding import ClubBranding, theme_preset

MAX_LOGO_BYTES = 1024 * 1024


def branding_profile(connection):
    return ClubBranding.from_row(fetch_current_club(connection), repository.fetch_branding(connection))


def normalize_logo(upload):
    content = upload.read(MAX_LOGO_BYTES + 1)
    if len(content) > MAX_LOGO_BYTES:
        raise ValueError("Choose a logo smaller than 1 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as image:
                if image.format not in {"PNG", "JPEG", "WEBP"}:
                    raise ValueError("Choose a PNG, JPEG, or WebP logo.")
                if max(image.size) > 2048:
                    raise ValueError("Logo dimensions must be 2048 pixels or smaller.")
                image.load()
                normalized = image.convert("RGBA")
                normalized.thumbnail((256, 256))
                output = BytesIO()
                normalized.save(output, format="PNG", optimize=True)
                return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValueError("Choose a valid PNG, JPEG, or WebP logo.") from None


def update_branding(connection, form, *, upload=None, reset=False):
    logo = normalize_logo(upload) if upload and upload.filename and not reset else None
    with transaction(connection):
        club = fetch_current_club(connection)
        current = repository.fetch_branding(connection) or {}
        try:
            revision = int(form.get("revision", ""))
        except (TypeError, ValueError):
            raise ValueError("Refresh these settings before saving.") from None
        if revision != int(current.get("revision") or 0):
            raise ValueError("Branding changed in another session. Refresh before saving.")
        name = club["display_name"] if reset else " ".join(str(form.get("display_name", "")).split())
        short = "" if reset else " ".join(str(form.get("short_name", "")).split())
        theme = "warm" if reset else str(form.get("theme_key", ""))
        if not name or len(name) > 100:
            raise ValueError("Enter a club name of 1–100 characters.")
        if len(short) > 24:
            raise ValueError("Use a short name of 24 characters or fewer.")
        theme_preset(theme)
        if reset or form.get("remove_logo") == "1":
            logo = None
        elif logo is None:
            logo = current.get("logo_data")
        repository.save_branding(connection, display_name=name, short_name=short,
                                theme_key=theme, logo_data=logo, revision=revision + 1)
    return branding_profile(connection)
