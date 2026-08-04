"""
PDF -> school-supply list, via Google Gemini.

Schools hand out supply lists as PDFs (often a scan or a table). This reads
one with Gemini's native PDF vision and returns a clean, structured list of
items and quantities -- ready to drop into supply.py's finder.

    pip install google-genai
    export GEMINI_API_KEY=...          # or GOOGLE_API_KEY, or --api-key
    python pdf_extractor.py "Grade 3 Supply List.pdf"

By default it writes items.txt (one search term per line, the format
supply.py reads) and supplies.json (full detail incl. quantities). Use
--grade to pull just one grade's section out of a multi-grade list.

Gemini reads PDFs directly -- no OCR step, and it handles scanned/photographed
lists as well as digital ones. Files under ~18 MB are sent inline; larger
ones go through the Files API automatically.
"""

import os
import sys
import json
import argparse
from pathlib import Path

from pydantic import BaseModel, Field
from google import genai
from google.genai import types

DEFAULT_MODEL = "gemini-2.5-flash"
INLINE_LIMIT = 18 * 1024 * 1024  # send bytes inline below this; else Files API


class SupplyItem(BaseModel):
    item: str = Field(description="Clean, search-friendly product name, "
                                  "e.g. 'wide-ruled spiral notebook'")
    quantity: int = Field(default=1, description="How many are requested")
    raw: str = Field(default="", description="The original line as written")


PROMPT = """You are reading a school supply list. Extract every distinct
school supply the student is asked to buy.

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
{grade_clause}
Return the items."""


def _build_client(api_key: str | None) -> genai.Client:
    key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        sys.exit("No API key. Set GEMINI_API_KEY (or GOOGLE_API_KEY), or pass --api-key.")
    return genai.Client(api_key=key)


def _pdf_part(client: genai.Client, pdf: Path):
    """Return a Gemini content part for the PDF, inline or via Files API."""
    data = pdf.read_bytes()
    if len(data) <= INLINE_LIMIT:
        return types.Part.from_bytes(data=data, mime_type="application/pdf")
    return client.files.upload(file=pdf, config={"mime_type": "application/pdf"})


def extract(pdf: Path, model: str, api_key: str | None, grade: str | None):
    if not pdf.exists():
        sys.exit(f"No such file: {pdf}")

    client = _build_client(api_key)
    grade_clause = (
        f"- This list covers multiple grades. Extract ONLY the items for "
        f"grade/section '{grade}'.\n" if grade else ""
    )
    prompt = PROMPT.format(grade_clause=grade_clause)

    resp = client.models.generate_content(
        model=model,
        contents=[_pdf_part(client, pdf), prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=list[SupplyItem],
            temperature=0,
        ),
    )

    # SDK parses into models when it can; fall back to raw JSON if not.
    items = resp.parsed
    if items is None:
        items = [SupplyItem(**d) for d in json.loads(resp.text)]
    return items


def main():
    ap = argparse.ArgumentParser(description="Extract a school supply list from a PDF using Gemini.")
    ap.add_argument("pdf", type=Path, help="path to the supply-list PDF")
    ap.add_argument("--out", type=Path, default=Path("items.txt"),
                    help="plain item-per-line file for supply.py (default: items.txt)")
    ap.add_argument("--json", dest="json_out", type=Path, default=Path("supplies.json"),
                    help="structured output with quantities (default: supplies.json)")
    ap.add_argument("--grade", help="if the list has multiple grades, pull just this one")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini model (default: {DEFAULT_MODEL})")
    ap.add_argument("--api-key", help="Gemini API key (else GEMINI_API_KEY / GOOGLE_API_KEY)")
    args = ap.parse_args()

    items = extract(args.pdf, args.model, args.api_key, args.grade)

    if not items:
        print("No supply items found in the PDF.")
        return

    print(f"Extracted {len(items)} item(s):\n")
    for it in items:
        qty = f"x{it.quantity}" if it.quantity != 1 else "  "
        print(f"  {qty:<4} {it.item}")

    args.out.write_text("\n".join(it.item for it in items) + "\n", encoding="utf-8")
    args.json_out.write_text(
        json.dumps([it.model_dump() for it in items], indent=2), encoding="utf-8"
    )
    print(f"\nWrote {args.out} ({len(items)} lines) and {args.json_out}.")
    print(f"Next: python supply.py   (it reads your items in the web UI)")


if __name__ == "__main__":
    main()
