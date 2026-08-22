import argparse
import sys
from urllib.error import URLError

from smallprint.extract import extract, ExtractionError
from smallprint.segment import segment
from smallprint.classify import classify_all
from smallprint.explain import explain
from smallprint.taxonomy import TAXONOMY
from smallprint.report import render_terminal, render_json, render_html


def parse_args(argv=None):
    parser = argparse.ArgumentParser(add_help=True, prog="smallprint")
    parser.add_argument("input", nargs="?", default=None, help="File path or - for stdin")
    parser.add_argument("--json", action="store_true", help="Emit flags as JSON")
    parser.add_argument("--html", nargs="?", const=True, default=None, help="Write HTML report")
    parser.add_argument(
        "--severity",
        action="append",
        choices=["critical", "caution", "note"],
        default=["critical", "caution", "note"],
        dest="severity",
    )
    parser.add_argument("--labels", type=str, default=None, dest="labels_raw")
    parser.add_argument("--no-explain", action="store_true")
    parser.add_argument("--model", default="gemma4:e2b-mlx")
    parser.add_argument("--ollama-url", default="http://localhost:11434", dest="ollama_url")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    if args.labels_raw:
        args.labels = [l.strip() for l in args.labels_raw.split(",") if l.strip()]
    else:
        args.labels = list(TAXONOMY.keys())

    return args


def main(argv=None):
    args = parse_args(argv)

    input_path = args.input if args.input is not None else "-"
    input_name = args.input if args.input else "stdin"

    try:
        raw_text = extract(input_path)
    except ExtractionError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    clauses = segment(raw_text)

    try:
        flags = classify_all(
            clauses,
            model=args.model,
            ollama_url=args.ollama_url,
            timeout=args.timeout,
            quiet=args.quiet,
        )
    except URLError:
        print(f"error: could not reach Ollama at {args.ollama_url}. Is it running?", file=sys.stderr)
        return 1

    # ponytail fixes (orchestrator, not model output), three bugs in the raw output:
    #  1. explain() returns a NEW Flag (it's a frozen/immutable dataclass) --
    #     the raw code called explain(f, ...) and discarded the result, so no
    #     explanation was ever attached. Now reassigns flags = [explain(f, ...) ...].
    #  2. explain()'s real signature has no `quiet` kwarg -- passing it would
    #     raise TypeError. Removed.
    #  3. Flag is a dataclass, not a dict -- `.get(...)` doesn't exist on it and
    #     would raise AttributeError. Switched to attribute access.
    if not args.no_explain:
        flags = [
            explain(f, model=args.model, ollama_url=args.ollama_url, timeout=args.timeout)
            for f in flags
        ]

    filtered = []
    for f in flags:
        if f.severity not in args.severity:
            continue
        if f.label not in args.labels:
            continue
        filtered.append(f)

    if args.json:
        print(render_json(filtered))
    elif args.html is not None:
        html_out = render_html(filtered, input_name)
        if args.html is True:
            print(html_out)
        else:
            with open(args.html, "w", encoding="utf-8") as fh:
                fh.write(html_out)
    else:
        # ponytail fix: render_terminal() RETURNS a string (per report.py's
        # spec'd signature); the raw code called it and threw away the return
        # value, so the default (no --json/--html) path printed nothing.
        print(render_terminal(filtered, input_name))

    return 0


if __name__ == "__main__":
    sys.exit(main())
