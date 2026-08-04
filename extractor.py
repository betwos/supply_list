"""Supply list document -> item names and quantities, via Google Gemini.

The command-line front end for `app/extract.py`, which the web app's upload
button also uses -- one implementation, so both paths behave identically.

    pip install -r requirements.txt
    cp .env.example .env         # then put GEMINI_API_KEY in it
    python extractor.py "Grade 3 Supply List.pdf"
    python extractor.py photo1.jpg photo2.jpg      # pages of one list

Supported: PDF, PNG, JPEG, WEBP, HEIC/HEIF, GIF, BMP, TIFF, and plain
text/markdown/CSV. No OCR step -- Gemini reads scans and photos directly.

Writes items.txt (the format the web app's textarea reads, including `x4`
quantities) and supplies.json (full detail). Use --grade to pull one grade's
section out of a multi-grade list.

If you'd rather not use the terminal, the web app does the same thing: run
`python supply.py`, open a list, and upload the document there.
"""

import argparse
import json
import sys
from pathlib import Path

from app.config import config
from app.extract import (ExtractError, ExtractUnavailable, extract_documents,
                         list_models, mime_for, to_lines)


def main():
    ap = argparse.ArgumentParser(
        description="Extract a school supply list (items + quantities) from a "
                    "PDF, image, or text document using Gemini.")
    ap.add_argument("docs", type=Path, nargs="*",
                    help="one or more supply-list files (PDF/PNG/JPG/...); "
                         "several are treated as pages of one list")
    ap.add_argument("--list-models", action="store_true",
                    help="print the models this API key can use, and exit")
    ap.add_argument("--out", type=Path, default=Path("items.txt"),
                    help="item-per-line file for the web app (default: items.txt)")
    ap.add_argument("--json", dest="json_out", type=Path, default=Path("supplies.json"),
                    help="structured output with quantities (default: supplies.json)")
    ap.add_argument("--grade", help="if the list has multiple grades, pull just this one")
    ap.add_argument("--model", default=config.EXTRACTOR_MODEL or None,
                    help="Gemini model (default: try known models, keep the "
                         "first that answers)")
    ap.add_argument("--api-key", help="Gemini API key (else GEMINI_API_KEY in .env)")
    args = ap.parse_args()

    if args.list_models:
        try:
            names = list_models(args.api_key)
        except (ExtractUnavailable, ExtractError) as e:
            sys.exit(str(e))
        print("\n".join(names) if names else "No models available to this key.")
        return

    if not args.docs:
        ap.error("give at least one document, or use --list-models")

    # Check the inputs before spending an API call, and report every bad path
    # at once rather than one per run.
    missing = [p for p in args.docs if not p.exists()]
    if missing:
        sys.exit("No such file: " + ", ".join(str(p) for p in missing))
    for p in args.docs:
        try:
            mime_for(p.name)
        except ExtractError as e:
            sys.exit(str(e))

    docs = [(p.read_bytes(), p.name) for p in args.docs]
    try:
        items = extract_documents(docs, grade=args.grade, model=args.model,
                                  api_key=args.api_key)
    except (ExtractUnavailable, ExtractError) as e:
        sys.exit(str(e))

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
