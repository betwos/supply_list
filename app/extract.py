"""Supply-list document -> item names and quantities, via Google Gemini.

Works on bytes, not paths, so the same code serves the CLI (`extractor.py`,
reading files from disk) and the web upload endpoint (reading a file out of a
multipart request). No OCR step -- Gemini reads scans and photos directly.
"""

import json

from .config import config

# Optional imports: the price-search half of the app must keep working even if
# the Gemini SDK isn't installed. Anything that needs it raises
# ExtractUnavailable with a message the UI can show.
try:
    from google import genai
    from google.genai import errors as genai_errors, types
    from pydantic import BaseModel, Field
    _SDK_ERROR = None
except ImportError as e:  # pragma: no cover
    genai = None
    genai_errors = types = None
    _SDK_ERROR = str(e)
    BaseModel = object

    def Field(*_a, **kw):
        return kw.get("default")

INLINE_LIMIT = 18 * 1024 * 1024  # send bytes inline below this; else Files API

# Extension -> MIME type. Gemini needs to be told what it is being handed, and
# mimetypes.guess_type() is inconsistent across platforms for heic/webp.
MIME_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".txt": "text/plain",
    ".md": "text/plain",
    ".csv": "text/csv",
}

SUPPORTED = ", ".join(sorted(MIME_TYPES))


# Model names get retired -- "gemini-2.5-flash is no longer available to new
# users" is a 404, not a config mistake. Rather than pin one name, try these in
# order and remember whichever answers. The `-latest` aliases track Google's
# current model, so they should outlive any specific version here.
MODEL_CANDIDATES = [
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-flash-lite-latest",
    "gemini-2.0-flash",
]

_working_model: str | None = None


def _candidates(explicit: str | None = None) -> list[str]:
    """Model names to try, best first, without duplicates.

    An explicitly requested model (--model, or EXTRACTOR_MODEL) is tried first
    but is not the only option: if it has been retired, falling back beats
    failing the upload.
    """
    order = [explicit, config.EXTRACTOR_MODEL, _working_model, *MODEL_CANDIDATES]
    seen, out = set(), []
    for name in order:
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def _remember_model(name: str) -> None:
    """Cache the model that worked, so later calls in this process skip the
    dead names instead of re-paying the 404 round trip."""
    global _working_model
    _working_model = name


def list_models(api_key: str | None = None) -> list[str]:
    """Model names this key may call generateContent on."""
    client = build_client(api_key)
    try:
        return sorted(
            m.name for m in client.models.list()
            if "generateContent" in (getattr(m, "supported_actions", None) or [])
        )
    except genai_errors.APIError as e:
        raise ExtractError(
            f"Could not list models: {getattr(e, 'message', e)}") from e


class ExtractUnavailable(RuntimeError):
    """No API key, or the SDK isn't installed."""


class ExtractError(RuntimeError):
    """The extraction itself failed (bad file, API error, quota)."""


class UnsupportedFile(ExtractError):
    """The file extension isn't one Gemini can read."""


if _SDK_ERROR is None:
    class SupplyItem(BaseModel):
        item: str = Field(description="Clean, search-friendly product name, "
                                      "e.g. 'wide-ruled spiral notebook'")
        quantity: int = Field(default=1, description="How many are requested")
        raw: str = Field(default="", description="The original line as written")
else:  # pragma: no cover - only when the SDK is missing
    class SupplyItem:
        def __init__(self, item="", quantity=1, raw=""):
            self.item, self.quantity, self.raw = item, quantity, raw

        def model_dump(self):
            return {"item": self.item, "quantity": self.quantity, "raw": self.raw}


PROMPT = """You are reading a school supply list. It may be a typed document, a
scan, or a photo -- read it as carefully as a parent would. Extract every
distinct school supply the student is asked to buy.

Rules:
- One entry per distinct product. If a line says "4 glue sticks", that is
  quantity 4 of "glue sticks".
- `item` must be a concise, store-searchable product name. Keep meaningful
  specifics (color, size, ruling, pack count) but drop filler, brand-optional
  notes, teacher names, and grade headers.
- `quantity` is an integer; use 1 if no number is given.
- `raw` is the original text of that line, verbatim.
- Ignore non-supply text: greetings, policies, "please label everything",
  donation asks, dates, page numbers.
{multi_clause}{grade_clause}
Return the items."""


def mime_for(filename: str) -> str:
    """MIME type for a filename, or raise UnsupportedFile."""
    name = (filename or "").lower()
    for ext, mime in MIME_TYPES.items():
        if name.endswith(ext):
            return mime
    raise UnsupportedFile(
        f"Unsupported file type: {filename or '(no name)'}. Supported: {SUPPORTED}"
    )


def build_client(api_key: str | None = None):
    if genai is None:
        raise ExtractUnavailable(
            f"The Gemini SDK isn't installed ({_SDK_ERROR}). "
            "Run: pip install -r requirements.txt"
        )
    key = api_key or config.GEMINI_API_KEY
    if not key:
        raise ExtractUnavailable(
            "GEMINI_API_KEY is not set. Add it to .env locally, or to the "
            "Environment tab on Render."
        )
    return genai.Client(api_key=key)


def _part(client, data: bytes, filename: str):
    """A Gemini content part for one document, inline or via the Files API."""
    mime = mime_for(filename)
    if len(data) <= INLINE_LIMIT:
        return types.Part.from_bytes(data=data, mime_type=mime)
    import io
    return client.files.upload(file=io.BytesIO(data), config={"mime_type": mime})


def merge(items: list) -> list:
    """Collapse duplicates across documents, preserving first-seen order.

    Takes the larger quantity rather than summing: two photos of the same list,
    or an overlapping page break, would otherwise double every item -- a worse
    failure than under-counting a genuinely repeated line.
    """
    merged = {}
    for it in items:
        key = (it.item or "").strip().lower()
        if not key:
            continue
        prev = merged.get(key)
        if prev is None:
            merged[key] = it
        elif it.quantity > prev.quantity:
            prev.quantity = it.quantity
    return list(merged.values())


def extract_documents(docs: list[tuple[bytes, str]], grade: str | None = None,
                      model: str | None = None, api_key: str | None = None) -> list:
    """Extract supply items from `(bytes, filename)` pairs.

    Several documents are treated as pages of one list and de-duplicated.
    Raises ExtractUnavailable (not configured) or ExtractError (call failed).
    """
    if not docs:
        return []

    # Validate every filename before spending an API call.
    for _, name in docs:
        mime_for(name)

    client = build_client(api_key)
    grade_clause = (
        f"- This list covers multiple grades. Extract ONLY the items for "
        f"grade/section '{grade}'.\n" if grade else ""
    )
    multi_clause = (
        f"- You are given {len(docs)} documents: pages or photos of the same "
        f"list. Treat them as one list and do not repeat an item that appears "
        f"in more than one.\n" if len(docs) > 1 else ""
    )
    prompt = PROMPT.format(multi_clause=multi_clause, grade_clause=grade_clause)
    contents = [*(_part(client, data, name) for data, name in docs), prompt]
    gen_config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=list[SupplyItem],
        temperature=0,
    )

    tried = []
    for candidate in _candidates(model):
        tried.append(candidate)
        try:
            resp = client.models.generate_content(
                model=candidate, contents=contents, config=gen_config)
        except genai_errors.APIError as e:
            code = getattr(e, "code", None)
            # 404 means that model name is gone or not available to this key.
            # Retired names are the one failure we can recover from ourselves,
            # so try the next candidate instead of failing the upload.
            if code == 404:
                continue
            msg = getattr(e, "message", str(e))
            if code == 403:
                msg += (" -- enable the Gemini API for this key's project at "
                        "https://aistudio.google.com/apikey")
            elif code == 429:
                msg += " -- rate limit or quota exhausted; wait and retry"
            raise ExtractError(f"Gemini API error {code or ''}: {msg}") from e
        else:
            _remember_model(candidate)
            break
    else:
        raise ExtractError(
            "No usable Gemini model. Tried: " + ", ".join(tried) +
            ". Set EXTRACTOR_MODEL to a model your key can use -- see them "
            "with `python extractor.py --list-models`."
        )

    items = resp.parsed
    if items is None:
        try:
            items = [SupplyItem(**d) for d in json.loads(resp.text)]
        except (ValueError, TypeError) as e:
            raise ExtractError(f"Could not parse the model's response: {e}") from e
    return merge(items)


def to_lines(items: list) -> str:
    """items.txt / textarea format. Quantities use the `x4` suffix the UI parses."""
    if not items:
        return ""
    return "\n".join(
        f"{it.item} x{it.quantity}" if it.quantity > 1 else it.item
        for it in items
    ) + "\n"
