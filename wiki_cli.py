#!/usr/bin/env python3
"""Mainframe LLM Wiki CLI (BM25 + PageIndex-style Tree + Section/Page Reader).

Examples:
  ./wiki_cli.py list
  ./wiki_cli.py search "SB37" --mode pages --limit 5
  ./wiki_cli.py search "DISP parameter" --manual zos_mvs_jcl_reference_3.1 --mode sections
  ./wiki_cli.py toc zos_mvs_jcl_reference_3.1 --max-depth 2
  ./wiki_cli.py read zos_mvs_jcl_reference_3.1 --node n0012
  ./wiki_cli.py read zos_mvs_jcl_reference_3.1 --pages 100 103
"""

import argparse
import json
import re
import sqlite3
import sys
import os
from pathlib import Path

WIKI_DIR = Path(os.environ.get("MAINFRAME_WIKI_DIR", Path(__file__).resolve().parent))
DB_PATH = WIKI_DIR / "wiki.db"
TREES_DIR = WIKI_DIR / "trees"


def get_conn():
    if not DB_PATH.exists():
        print(f"Error: {DB_PATH} not found. Run build_index.py first.", file=sys.stderr)
        sys.exit(1)
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def sanitize_fts_query(query: str) -> str:
    """Make a user query safe for SQLite FTS5 while preserving phrases and prefixes."""
    q = query.strip()
    if not q:
        return '""'
    # If user already used quotes or boolean operators, try as-is first; fallback handled by caller
    tokens = re.findall(r'"[^"]+"|[A-Za-z0-9_*$-]+', q)
    cleaned = []
    for t in tokens:
        if t.upper() in ("AND", "OR", "NOT"):
            cleaned.append(t.upper())
        elif t.startswith('"') and t.endswith('"'):
            cleaned.append(t)
        elif "*" in t:
            cleaned.append(t)
        else:
            cleaned.append(f'"{t}"')
    return " ".join(cleaned) if cleaned else f'"{q}"'


def cmd_list(args):
    conn = get_conn()
    sql = "SELECT manual_id, category, title, page_count, toc_count FROM manuals"
    params = []
    if args.category:
        sql += " WHERE category LIKE ?"
        params.append(f"%{args.category}%")
    sql += " ORDER BY category, manual_id"
    rows = conn.execute(sql, params).fetchall()
    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=2))
        return
    for r in rows:
        print(f"{r['manual_id']:55s} | {r['category']:28s} | {r['page_count']:4d} pp | {r['toc_count']:4d} nodes")
    print(f"\nTotal: {len(rows)} manuals")


def cmd_search(args):
    conn = get_conn()
    fts_q = sanitize_fts_query(args.query)

    where = []
    params = [fts_q]
    if args.manual:
        where.append("manual_id = ?")
        params.append(args.manual)
    if args.category:
        where.append("category LIKE ?")
        params.append(f"%{args.category}%")

    where_sql = (" AND " + " AND ".join(where)) if where else ""
    params.append(args.limit)

    if args.mode == "sections":
        sql = f"""
            SELECT manual_id, category, node_id, level, start_page, end_page, title, breadcrumb,
                   snippet(toc_fts, 8, '[', ']', '...', 24) AS snippet,
                   bm25(toc_fts, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 5.0, 3.0, 1.0) AS score
            FROM toc_fts
            WHERE toc_fts MATCH ? {where_sql}
            ORDER BY score
            LIMIT ?
        """
    else:
        sql = f"""
            SELECT manual_id, category, page_num, section_id, breadcrumb,
                   snippet(pages_fts, 5, '[', ']', '...', 32) AS snippet,
                   bm25(pages_fts, 0.0, 0.0, 0.0, 0.0, 3.0, 1.0) AS score
            FROM pages_fts
            WHERE pages_fts MATCH ? {where_sql}
            ORDER BY score
            LIMIT ?
        """

    rows = conn.execute(sql, params).fetchall()
    if not rows and " OR " not in fts_q and " " in fts_q:
        params[0] = " OR ".join(t for t in fts_q.split() if t not in ("AND", "OR", "NOT"))
        rows = conn.execute(sql, params).fetchall()
    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=2))
        return

    if not rows:
        print("No matches found.")
        return

    for i, r in enumerate(rows, 1):
        if args.mode == "sections":
            print(f"{i}. [{r['manual_id']}] {r['node_id']} (pp. {r['start_page']}-{r['end_page']}) — {r['breadcrumb']}")
            if r["snippet"]:
                print(f"   {r['snippet']}")
        else:
            print(f"{i}. [{r['manual_id']}] p.{r['page_num']} ({r['section_id']}) — {r['breadcrumb']}")
            print(f"   {r['snippet'].replace(chr(10), ' ')}")


def find_node(nodes: list, node_id: str):
    for n in nodes:
        if n["node_id"] == node_id:
            return n
        found = find_node(n.get("children", []), node_id)
        if found:
            return found
    return None


def print_tree(nodes: list, max_depth: int, depth: int = 1, show_summary: bool = True):
    for n in nodes:
        indent = "  " * (depth - 1)
        pages = f"p.{n['start_page']}" if n["start_page"] == n["end_page"] else f"pp.{n['start_page']}-{n['end_page']}"
        print(f"{indent}- [{n['node_id']}] {n['title']} ({pages})")
        if show_summary and n.get("summary"):
            print(f"{indent}    {n['summary']}")
        if depth < max_depth and n.get("children"):
            print_tree(n["children"], max_depth, depth + 1, show_summary)


def cmd_toc(args):
    tree_path = TREES_DIR / f"{args.manual}.json"
    if not tree_path.exists():
        print(f"Error: manual '{args.manual}' not found.", file=sys.stderr)
        sys.exit(1)
    data = json.loads(tree_path.read_text(encoding="utf-8"))
    nodes = data["structure"]
    if args.node:
        target = find_node(nodes, args.node)
        if not target:
            print(f"Error: node '{args.node}' not found in {args.manual}.", file=sys.stderr)
            sys.exit(1)
        nodes = [target]

    if args.json:
        print(json.dumps(nodes, indent=2))
        return
    print(f"# TOC: {data['title']} ({data['page_count']} pages, {data['toc_count']} nodes)\n")
    print_tree(nodes, args.max_depth, 1, not args.no_summary)


def cmd_read(args):
    conn = get_conn()
    if args.node:
        row = conn.execute(
            "SELECT title, breadcrumb, start_page, end_page, summary FROM toc_nodes WHERE manual_id = ? AND node_id = ?",
            (args.manual, args.node),
        ).fetchone()
        if not row:
            print(f"Error: node '{args.node}' not found in '{args.manual}'.", file=sys.stderr)
            sys.exit(1)
        start_p, end_p = row["start_page"], min(row["end_page"], row["start_page"] + args.max_pages - 1)
        header = f"## [{args.manual}] {args.node}: {row['breadcrumb']} (pp. {row['start_page']}-{row['end_page']})"
        if end_p < row["end_page"]:
            header += f" [showing first {args.max_pages} pages; use --pages to read more]"
    elif args.pages:
        start_p, end_p = args.pages[0], min(args.pages[1], args.pages[0] + args.max_pages - 1)
        header = f"## [{args.manual}] Pages {start_p}-{end_p}"
    else:
        print("Error: specify either --node NODE_ID or --pages START END", file=sys.stderr)
        sys.exit(1)

    pages = conn.execute(
        "SELECT page_num, breadcrumb, text FROM pages WHERE manual_id = ? AND page_num BETWEEN ? AND ? ORDER BY page_num",
        (args.manual, start_p, end_p),
    ).fetchall()

    if args.json:
        print(json.dumps({"header": header, "pages": [dict(p) for p in pages]}, indent=2))
        return

    print(header + "\n")
    for p in pages:
        print(f"--- Page {p['page_num']} ({p['breadcrumb']}) ---")
        print(p["text"].rstrip())
        print()


def main():
    p = argparse.ArgumentParser(description="Mainframe LLM Wiki CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List available manuals")
    p_list.add_argument("--category", help="Filter by category substring")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_search = sub.add_parser("search", help="BM25 search across pages or TOC sections")
    p_search.add_argument("query", help="Search query")
    p_search.add_argument("--manual", help="Restrict to a single manual_id")
    p_search.add_argument("--category", help="Restrict to category substring")
    p_search.add_argument("--mode", choices=["pages", "sections"], default="pages")
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--json", action="store_true")
    p_search.set_defaults(func=cmd_search)

    p_toc = sub.add_parser("toc", help="Inspect PageIndex-style TOC tree for a manual")
    p_toc.add_argument("manual", help="manual_id")
    p_toc.add_argument("--node", help="Zoom into a specific node_id")
    p_toc.add_argument("--max-depth", type=int, default=2)
    p_toc.add_argument("--no-summary", action="store_true")
    p_toc.add_argument("--json", action="store_true")
    p_toc.set_defaults(func=cmd_toc)

    p_read = sub.add_parser("read", help="Read a section by node_id or a page range")
    p_read.add_argument("manual", help="manual_id")
    p_read.add_argument("--node", help="node_id from toc/search")
    p_read.add_argument("--pages", nargs=2, type=int, metavar=("START", "END"))
    p_read.add_argument("--max-pages", type=int, default=15)
    p_read.add_argument("--json", action="store_true")
    p_read.set_defaults(func=cmd_read)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
