"""Command line interface.

    python -m reprocheck audit samples/1706.03762.pdf
    python -m reprocheck audit --arxiv 2106.09685 --out reports/
    python -m reprocheck serve --port 8000
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .audit import AuditOptions, audit_arxiv, run_audit
from .llm import Groq
from .report import render_markdown, save_report


def _progress(stage, message, pct):
    bar = int(pct / 4)
    sys.stderr.write(f"\r[{'#' * bar}{'.' * (25 - bar)}] {pct:3d}%  {message:<45}")
    sys.stderr.flush()


def cmd_audit(args):
    llm = None
    if not args.no_llm:
        llm = Groq(api_key_file=args.api_key_file, models=args.model or None)
        if not llm.available:
            sys.stderr.write("No Groq API key found; running the rule-based layer only.\n")
    options = AuditOptions(use_llm=not args.no_llm, max_excerpt_chars=args.excerpt_chars)

    if args.arxiv:
        result = audit_arxiv(args.arxiv, llm=llm, options=options, progress=_progress)
    elif args.pdf:
        result = run_audit(args.pdf, source=args.source or "", filename=os.path.basename(args.pdf),
                           llm=llm, options=options, progress=_progress)
    else:
        raise SystemExit("Give a PDF path or --arxiv <id>.")

    sys.stderr.write("\n")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.out:
        paths = save_report(result, args.out)
        print(f"score {result['score']}/100 - {result['band']}")
        print(f"html  {paths['html']}")
        print(f"md    {paths['md']}")
        print(f"json  {paths['json']}")
        return 0
    print(render_markdown(result))
    return 0


def cmd_serve(args):
    from .server import serve

    serve(host=args.host, port=args.port, reports_dir=args.out or "reports",
          api_key_file=args.api_key_file, model=args.model, open_browser=args.open)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="reprocheck", description="Evidence-grounded reproducibility audits for research papers.")
    parser.add_argument("--api-key-file", default=os.environ.get("GROQ_API_KEY_FILE"), help="file holding a Groq API key (or set GROQ_API_KEY)")
    parser.add_argument("--model", action="append", help="Groq model id (repeatable, first is preferred)")
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="audit one paper")
    audit.add_argument("pdf", nargs="?", help="path to a PDF")
    audit.add_argument("--arxiv", help="arXiv id, e.g. 2106.09685")
    audit.add_argument("--source", default="", help="label for where the paper came from")
    audit.add_argument("--out", help="directory to write html/md/json reports into")
    audit.add_argument("--json", action="store_true", help="print the raw result JSON")
    audit.add_argument("--no-llm", action="store_true", help="skip the model pass")
    audit.add_argument("--excerpt-chars", type=int, default=20000)
    audit.set_defaults(func=cmd_audit)

    serve = sub.add_parser("serve", help="run the web app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--out", default="reports")
    serve.add_argument("--open", action="store_true", help="open a browser tab")
    serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
