"""Supply list document -> item names and quantities, via Google Gemini.

Schools hand out supply lists in whatever format they like: a PDF, a scan, a
photo of a sheet taped to a classroom door, a screenshot of a web page. This
reads any of those with Gemini's native document/vision support and returns a
clean, structured list of items and quantities -- ready to paste into the web
app.

    pip install -r requirements-tools.txt
    cp .env.example .env         # then put GEMINI_API_KEY in it
    python extractor.py "Grade 3 Supply List.pdf"
    python extractor.py photo1.jpg photo2.jpg      # pages of one list

Supported: PDF, PNG, JPEG, WEBP, HEIC/HEIF, GIF, BMP, TIFF, and plain
text/markdown/CSV. No OCR step -- Gemini reads scans and photos directly.
Files under ~18 MB are sent inline; larger ones go through the Files API.

By default it writes items.txt (the format the web app's textarea reads,
including `x4` quantities) and supplies.json (full detail). Use --grade to
pull just one grade's section out of a multi-grade list.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field

# Optional dependency: the CLI still works from real env vars if python-dotenv
# isn't installed.
try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*_args, **_kwargs):
        return False

load_dotenv(Path(__file__).resolve().parent / ".env")

DEFAULT_MODEL = os.environ.get("EXTRACTOR_MODEL", "gemini-2.5-flash")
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


class SupplyItem(BaseModel):
    item: str = Field(description="Clean, search-friendly product name, "
                                  "e.g. 'wide-ruled spiral notebook'")
    quantity: int = Field(default=1, description="How many are requested")
    raw: str = Field(default="", description="The original line as written")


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


def _build_client(api_key: str | None) -> genai.Client:
    key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        sys.exit(
            "No API key. Put GEMINI_API_KEY in .env (copy .env.example), "
            "export it, or pass --api-key."
        )
    return genai.Client(api_key=key)


def _mime_for(path: Path) -> str:
    mime = MIME_TYPES.get(path.suffix.lower())
    if not mime:
        sys.exit(
            f"Unsupported file type: {path.name}\n"
            f"Supported: {', '.join(sorted(MIME_TYPES))}"
        )
    return mime


def _doc_part(client: genai.Client, path: Path):
    """Return a Gemini content part for one document, inline or via Files API."""
    mime = _mime_for(path)
    data = path.read_bytes()
    if len(data) <= INLINE_LIMIT:
        return types.Part.from_bytes(data=data, mime_type=mime)
    return client.files.upload(file=path, config={"mime_type": mime})


def _merge(items: list[SupplyItem]) -> list[SupplyItem]:
    """Collapse duplicates across documents, preserving first-seen order.

    Takes the larger quantity rather than summing: two photos of the same list,
    or an overlapping page break, would otherwise double every item -- a worse
    failure than under-counting a genuinely repeated line.
    """
    merged: dict[str, SupplyItem] = {}
    for it in items:
        key = it.item.strip().lower()
        if not key:
            continue
        prev = merged.get(key)
        if prev is None:
            merged[key] = it
        elif it.quantity > prev.quantity:
            prev.quantity = it.quantity
    return list(merged.values())


def extract(paths: list[Path], model: str, api_key: str | None,
            grade: str | None) -> list[SupplyItem]:
    # Validate the inputs before building a client or reading bytes, so a typo
    # in a filename doesn't come back as "No API key".
    missing = [p for p in paths if not p.exists()]
    if missing:
        sys.exit("No such file: " + ", ".join(str(p) for p in missing))
    for p in paths:
        _mime_for(p)

    client = _build_client(api_key)
    grade_clause = (
        f"- This list covers multiple grades. Extract ONLY the items for "
        f"grade/section '{grade}'.\n" if grade else ""
    )
    multi_clause = (
        f"- You are given {len(paths)} documents: pages or photos of the same "
        f"list. Treat them as one list and do not repeat an item that appears "
        f"in more than one.\n" if len(paths) > 1 else ""
    )
    prompt = PROMPT.format(multi_clause=multi_clause, grade_clause=grade_clause)

    try:
        resp = client.models.generate_content(
            model=model,
            contents=[*(_doc_part(client, p) for p in paths), prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=list[SupplyItem],
                temperature=0,
            ),
        )
    except errors.APIError as e:
        # A stack trace tells the user nothing useful here -- the causes are
        # almost always account-side (key, quota, API not enabled).
        hint = ""
        if getattr(e, "code", None) == 403:
            hint = ("\nHint: enable the Gemini API for this key's project at "
                    "https://aistudio.google.com/apikey (or the Cloud console "
                    "link in the message above).")
        elif getattr(e, "code", None) == 429:
            hint = "\nHint: rate limit or quota exhausted -- wait and retry."
        sys.exit(f"Gemini API error {getattr(e, 'code', '')}: "
                 f"{getattr(e, 'message', e)}{hint}")

    # SDK parses into models when it can; fall back to raw JSON if not.
    items = resp.parsed
    if items is None:
        items = [SupplyItem(**d) for d in json.loads(resp.text)]
    return _merge(items)


def to_lines(items: list[SupplyItem]) -> str:
    """items.txt format. Quantities use the `x4` suffix the web app parses."""
    return "\n".join(
        f"{it.item} x{it.quantity}" if it.quantity > 1 else it.item
        for it in items
    ) + "\n"


def main():
    ap = argparse.ArgumentParser(
        description="Extract a school supply list (items + quantities) from a "
                    "PDF, image, or text document using Gemini.")
    ap.add_argument("docs", type=Path, nargs="+",
                    help="one or more supply-list files (PDF/PNG/JPG/...); "
                         "several are treated as pages of one list")
    ap.add_argument("--out", type=Path, default=Path("items.txt"),
                    help="item-per-line file for the web app (default: items.txt)")
    ap.add_argument("--json", dest="json_out", type=Path, default=Path("supplies.json"),
                    help="structured output with quantities (default: supplies.json)")
    ap.add_argument("--grade", help="if the list has multiple grades, pull just this one")
    ap.add_argument("--model", default=DEFAULT_MODEL,
                    help=f"Gemini model (default: {DEFAULT_MODEL})")
    ap.add_argument("--api-key", help="Gemini API key (else GEMINI_API_KEY in .env)")
    args = ap.parse_args()

    items = extract(args.docs, args.model, args.api_key, args.grade)

    if not items:
        print("No supply items found.")
        return

    label = args.docs[0].name if len(args.docs) == 1 else f"{len(args.docs)} documents"
    print(f"Extracted {len(items)} item(s) from {label}:\n")
    for it in items:
        qty = f"x{it.quantity}" if it.quantity != 1 else "  "
        print(f"  {qty:<4} {it.item}")

    args.out.write_text(to_lines(items), encoding="utf-8")
    args.json_out.write_text(
        json.dumps([it.model_dump() for it in items], indent=2), encoding="utf-8"
    )
    print(f"\nWrote {args.out} ({len(items)} lines) and {args.json_out}.")
    print("Next: python supply.py, then paste items.txt into a list.")


if __name__ == "__main__":
    main()
