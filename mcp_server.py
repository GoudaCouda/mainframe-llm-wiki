#!/usr/bin/env python3
"""Zero-dependency stdio MCP Server for the Mainframe LLM Wiki.

Exposes 5 tools to any MCP-compatible agent harness:
  - list_manuals(category?)
  - search_wiki(query, mode="pages"|"sections", manual_id?, category?, limit=10)
  - get_toc(manual_id, node_id?, max_depth=2)
  - read_section(manual_id, node_id, max_pages=15)
  - read_pages(manual_id, start_page, end_page)
"""

import json
import re
import sqlite3
import sys
import os
from pathlib import Path

WIKI_DIR = Path(os.environ.get("MAINFRAME_WIKI_DIR", Path(__file__).resolve().parent))
DB_PATH = WIKI_DIR / "wiki.db"
TREES_DIR = WIKI_DIR / "trees"

TOOLS = [
    {
        "name": "list_manuals",
        "description": "List all available mainframe documentation manuals with manual_id, category, page_count, and toc_count.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "Optional category substring filter (e.g., 'jcl', 'ca7', 'natural', 'oracle')."}
            },
        },
    },
    {
        "name": "search_wiki",
        "description": "BM25 full-text search across all 42 mainframe manuals (~23,165 pages). Use mode='sections' to route to chapters/topics, or mode='pages' for exact error codes, parameters, and syntax.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query (e.g., 'SB37', 'DISP parameter', 'LJOB command', 'Pro*COBOL SQLCA')."},
                "mode": {"type": "string", "enum": ["pages", "sections"], "default": "pages"},
                "manual_id": {"type": "string", "description": "Optional manual_id to restrict search."},
                "category": {"type": "string", "description": "Optional category substring filter."},
                "limit": {"type": "integer", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_toc",
        "description": "Get the PageIndex-style hierarchical Table of Contents tree (with node_ids, page ranges, and summaries) for a manual, or zoom into a specific node_id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manual_id": {"type": "string"},
                "node_id": {"type": "string", "description": "Optional node_id to inspect its subtree."},
                "max_depth": {"type": "integer", "default": 2},
            },
            "required": ["manual_id"],
        },
    },
    {
        "name": "read_section",
        "description": "Read the full text of a TOC section by manual_id and node_id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manual_id": {"type": "string"},
                "node_id": {"type": "string"},
                "max_pages": {"type": "integer", "default": 15},
            },
            "required": ["manual_id", "node_id"],
        },
    },
    {
        "name": "read_pages",
        "description": "Read a specific inclusive page range from a manual.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manual_id": {"type": "string"},
                "start_page": {"type": "integer"},
                "end_page": {"type": "integer"},
            },
            "required": ["manual_id", "start_page", "end_page"],
        },
    },
]


def get_conn():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def sanitize_fts_query(query: str) -> str:
    tokens = re.findall(r'"[^"]+"|[A-Za-z0-9_*$-]+', query.strip())
    out = []
    for t in tokens:
        if t.upper() in ("AND", "OR", "NOT") or (t.startswith('"') and t.endswith('"')) or "*" in t:
            out.append(t.upper() if t.upper() in ("AND", "OR", "NOT") else t)
        else:
            out.append(f'"{t}"')
    return " ".join(out) if out else '""'


def find_node(nodes: list, node_id: str):
    for n in nodes:
        if n["node_id"] == node_id:
            return n
        found = find_node(n.get("children", []), node_id)
        if found:
            return found
    return None


def format_tree(nodes: list, max_depth: int, depth: int = 1) -> str:
    lines = []
    for n in nodes:
        indent = "  " * (depth - 1)
        pages = f"p.{n['start_page']}" if n["start_page"] == n["end_page"] else f"pp.{n['start_page']}-{n['end_page']}"
        lines.append(f"{indent}- [{n['node_id']}] {n['title']} ({pages})")
        if n.get("summary"):
            lines.append(f"{indent}    {n['summary']}")
        if depth < max_depth and n.get("children"):
            lines.append(format_tree(n["children"], max_depth, depth + 1))
    return "\n".join(lines)


def handle_tool(name: str, args: dict) -> str:
    conn = get_conn()
    try:
        if name == "list_manuals":
            cat = args.get("category")
            sql = "SELECT manual_id, category, title, page_count, toc_count FROM manuals"
            params = []
            if cat:
                sql += " WHERE category LIKE ?"
                params.append(f"%{cat}%")
            sql += " ORDER BY category, manual_id"
            rows = conn.execute(sql, params).fetchall()
            return "\n".join(
                f"- `{r['manual_id']}` ({r['category']}) — {r['title']} ({r['page_count']} pp, {r['toc_count']} TOC nodes)"
                for r in rows
            )

        if name == "search_wiki":
            mode = args.get("mode", "pages")
            limit = min(int(args.get("limit", 10)), 30)
            fts_q = sanitize_fts_query(args["query"])
            where, params = [], [fts_q]
            if args.get("manual_id"):
                where.append("manual_id = ?")
                params.append(args["manual_id"])
            if args.get("category"):
                where.append("category LIKE ?")
                params.append(f"%{args['category']}%")
            wsql = (" AND " + " AND ".join(where)) if where else ""
            params.append(limit)
            if mode == "sections":
                sql = f"""
                    SELECT manual_id, node_id, start_page, end_page, breadcrumb,
                           snippet(toc_fts, 8, '[', ']', '...', 24) AS snippet
                    FROM toc_fts WHERE toc_fts MATCH ? {wsql}
                    ORDER BY bm25(toc_fts, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 5.0, 3.0, 1.0) LIMIT ?
                """
                rows = conn.execute(sql, params).fetchall()
                if not rows and " OR " not in fts_q and " " in fts_q:
                    params[0] = " OR ".join(t for t in fts_q.split() if t not in ("AND", "OR", "NOT"))
                    rows = conn.execute(sql, params).fetchall()
                if not rows:
                    return "No matching sections found."
                return "\n".join(
                    f"{i}. `{r['manual_id']}` `{r['node_id']}` (pp. {r['start_page']}-{r['end_page']}) — {r['breadcrumb']}\n   {r['snippet']}"
                    for i, r in enumerate(rows, 1)
                )
            else:
                sql = f"""
                    SELECT manual_id, page_num, section_id, breadcrumb,
                           snippet(pages_fts, 5, '[', ']', '...', 32) AS snippet
                    FROM pages_fts WHERE pages_fts MATCH ? {wsql}
                    ORDER BY bm25(pages_fts, 0.0, 0.0, 0.0, 0.0, 3.0, 1.0) LIMIT ?
                """
                rows = conn.execute(sql, params).fetchall()
                if not rows and " OR " not in fts_q and " " in fts_q:
                    params[0] = " OR ".join(t for t in fts_q.split() if t not in ("AND", "OR", "NOT"))
                    rows = conn.execute(sql, params).fetchall()
                if not rows:
                    return "No matching pages found."
                return "\n".join(
                    f"{i}. `{r['manual_id']}` p.{r['page_num']} (`{r['section_id']}`) — {r['breadcrumb']}\n   {r['snippet'].replace(chr(10), ' ')}"
                    for i, r in enumerate(rows, 1)
                )

        if name == "get_toc":
            tree_path = TREES_DIR / f"{args['manual_id']}.json"
            if not tree_path.exists():
                return f"Manual '{args['manual_id']}' not found."
            data = json.loads(tree_path.read_text(encoding="utf-8"))
            nodes = data["structure"]
            if args.get("node_id"):
                target = find_node(nodes, args["node_id"])
                if not target:
                    return f"Node '{args['node_id']}' not found in '{args['manual_id']}'."
                nodes = [target]
            return f"# {data['title']} ({data['page_count']} pages)\n\n" + format_tree(nodes, int(args.get("max_depth", 2)))

        if name == "read_section":
            max_p = min(int(args.get("max_pages", 15)), 30)
            row = conn.execute(
                "SELECT breadcrumb, start_page, end_page FROM toc_nodes WHERE manual_id = ? AND node_id = ?",
                (args["manual_id"], args["node_id"]),
            ).fetchone()
            if not row:
                return f"Section '{args['node_id']}' not found in '{args['manual_id']}'."
            start_p = row["start_page"]
            end_p = min(row["end_page"], start_p + max_p - 1)
            pages = conn.execute(
                "SELECT page_num, text FROM pages WHERE manual_id = ? AND page_num BETWEEN ? AND ? ORDER BY page_num",
                (args["manual_id"], start_p, end_p),
            ).fetchall()
            out = [f"## {args['manual_id']} | {args['node_id']}: {row['breadcrumb']} (pp. {start_p}-{end_p} of {row['start_page']}-{row['end_page']})\n"]
            for p in pages:
                out.append(f"--- Page {p['page_num']} ---\n{p['text'].rstrip()}\n")
            return "\n".join(out)

        if name == "read_pages":
            start_p = int(args["start_page"])
            end_p = min(int(args["end_page"]), start_p + 25)
            pages = conn.execute(
                "SELECT page_num, breadcrumb, text FROM pages WHERE manual_id = ? AND page_num BETWEEN ? AND ? ORDER BY page_num",
                (args["manual_id"], start_p, end_p),
            ).fetchall()
            if not pages:
                return f"No pages found for '{args['manual_id']}' in range {start_p}-{end_p}."
            out = [f"## {args['manual_id']} | Pages {start_p}-{end_p}\n"]
            for p in pages:
                out.append(f"--- Page {p['page_num']} ({p['breadcrumb']}) ---\n{p['text'].rstrip()}\n")
            return "\n".join(out)

        return f"Unknown tool: {name}"
    finally:
        conn.close()


def send(msg: dict):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        req_id = req.get("id")
        method = req.get("method")

        if method == "initialize":
            send({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "mainframe-wiki", "version": "1.0.0"},
                },
            })
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            params = req.get("params", {})
            try:
                text = handle_tool(params["name"], params.get("arguments", {}))
                send({"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": text}]}})
            except Exception as e:
                send({"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}})
        elif req_id is not None:
            send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})


if __name__ == "__main__":
    main()
