#!/usr/bin/env python3
import argparse
import base64
import json
import pathlib
import sys

import anthropic
import fitz  # pymupdf

DEFAULT_MODEL = "claude-opus-4-7"
CHUNK_SIZE = 500  # pages per chunk (API limit is 600)


def _count_tokens_for_pdf_data(pdf_data: bytes, model: str, client: anthropic.Anthropic) -> int:
    encoded = base64.standard_b64encode(pdf_data).decode("ascii")
    response = client.messages.count_tokens(
        model=model,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": encoded,
                        },
                    }
                ],
            }
        ],
    )
    return response.input_tokens


def count_pdf_tokens(pdf_path: pathlib.Path, model: str, client: anthropic.Anthropic) -> int:
    doc = fitz.open(pdf_path)
    total_pages = doc.page_count

    if total_pages <= CHUNK_SIZE:
        print(f"  {total_pages} pages, sending as single request...", file=sys.stderr, flush=True)
        doc.close()
        with open(pdf_path, "rb") as f:
            pdf_data = f.read()
        return _count_tokens_for_pdf_data(pdf_data, model, client)

    # Split into 500-page chunks and sum token counts
    num_chunks = (total_pages + CHUNK_SIZE - 1) // CHUNK_SIZE
    print(f"  {total_pages} pages, splitting into {num_chunks} chunks of up to {CHUNK_SIZE} pages...", file=sys.stderr, flush=True)
    total_tokens = 0
    for i, start in enumerate(range(0, total_pages, CHUNK_SIZE), 1):
        end = min(start + CHUNK_SIZE, total_pages)
        print(f"  Chunk {i}/{num_chunks}: pages {start+1}-{end}, building PDF...", file=sys.stderr, flush=True)
        chunk_doc = fitz.open()
        chunk_doc.insert_pdf(doc, from_page=start, to_page=end - 1)
        chunk_data = chunk_doc.tobytes()
        chunk_doc.close()
        print(f"  Chunk {i}/{num_chunks}: {len(chunk_data)//1024}KB, counting tokens...", file=sys.stderr, flush=True)
        chunk_tokens = _count_tokens_for_pdf_data(chunk_data, model, client)
        total_tokens += chunk_tokens
        print(f"  Chunk {i}/{num_chunks}: {chunk_tokens:,} tokens (running total: {total_tokens:,})", file=sys.stderr, flush=True)

    doc.close()
    return total_tokens


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Estimate token count for PDFs sent to Claude's API (no generation cost)"
    )
    parser.add_argument("files", nargs="+", metavar="FILE", help="PDF file(s) to count tokens for")
    parser.add_argument(
        "--model", "-m",
        default=DEFAULT_MODEL,
        metavar="MODEL",
        help=f"Claude model to use for counting (default: {DEFAULT_MODEL})",
    )
    parser.add_argument("--json", action="store_true", dest="json_output", help="Output as JSON")
    parser.add_argument("--api-key", metavar="KEY", help="Anthropic API key (default: $ANTHROPIC_API_KEY)")
    args = parser.parse_args()

    try:
        client = anthropic.Anthropic(api_key=args.api_key)
    except anthropic.AuthenticationError:
        print("Error: Invalid API key.", file=sys.stderr)
        sys.exit(1)

    results = []
    has_error = False

    for file_str in args.files:
        path = pathlib.Path(file_str)

        if not path.exists():
            print(f"Error: File not found: {path}", file=sys.stderr)
            has_error = True
            continue

        if path.suffix.lower() != ".pdf":
            print(f"Warning: {path} does not have a .pdf extension", file=sys.stderr)

        try:
            tokens = count_pdf_tokens(path, args.model, client)
            results.append({"file": str(path), "tokens": tokens})
        except anthropic.AuthenticationError:
            print(
                "Error: Invalid API key. Set ANTHROPIC_API_KEY or pass --api-key.",
                file=sys.stderr,
            )
            sys.exit(1)
        except (anthropic.APIError, Exception) as e:
            print(f"Error processing {path}: {e}", file=sys.stderr)
            has_error = True

    if not results:
        sys.exit(1)

    total = sum(r["tokens"] for r in results)

    if args.json_output:
        print(json.dumps({"model": args.model, "files": results, "total_tokens": total}, indent=2))
    else:
        name_width = max(len(r["file"]) for r in results)
        name_width = max(name_width, 4)
        col = max(len(f"{total:,}"), 6)

        header = f"{'File':<{name_width}}  {'Tokens':>{col}}"
        sep = f"{'-' * name_width}  {'-' * col}"
        print(header)
        print(sep)
        for r in results:
            print(f"{r['file']:<{name_width}}  {r['tokens']:>{col},}")
        if len(results) > 1:
            print(sep)
            print(f"{'Total':<{name_width}}  {total:>{col},}")

    if has_error:
        sys.exit(1)


if __name__ == "__main__":
    main()
