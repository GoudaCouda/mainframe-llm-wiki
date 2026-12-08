#!/usr/bin/env python3
"""Optional OpenRouter LLM Summarizer for PageIndex TOC nodes.

Enriches level 1..max_level TOC nodes in wiki.db + trees/*.json with concise
LLM-generated summaries. Supports --dry-run to estimate exact token & dollar cost
before making any API calls.

Usage:
  ./summarize_openrouter.py --dry-run --max-level 2
  OPENROUTER_API_KEY=sk-or-... ./summarize_openrouter.py --max-level 2 --model google/gemini-2.5-flash
"""

import argparse
import concurrent.futures
import json
import os
import sqlite3
import sys
import urllib.request
from pathlib import Path

WIKI_DIR = Path(os.environ.get("MAINFRAME_WIKI_DIR", Path(__file__).resolve().parent))
DB_PATH = WIKI_DIR / "wiki.db"
TREES_DIR = WIKI_DIR / "trees"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def fetch_section_sample(conn: sqlite3.Connection, manual_id: str, start_p: int, end_p: int, max_chars: int = 2500) -> str:
    rows = conn.execute(
        "SELECT text FROM pages WHERE manual_id = ? AND page_num BETWEEN ? AND ? ORDER BY page_num LIMIT 3",
        (manual_id, start_p, end_p),
    ).fetchall()
    text = "\n".join(r[0] for r in rows)
    return text[:max_chars]


def call_openrouter(api_key: str, model: str, manual_id: str, breadcrumb: str, sample: str) -> tuple[str, float]:
    import time
    prompt = (
        f"Manual: {manual_id}\nSection: {breadcrumb}\n\n"
        "Write a single concise 1-2 sentence technical summary (max 35 words) describing what "
        "commands, parameters, syntax, error codes, or concepts this section covers so an AI developer "
        "agent knows when to open it. Return ONLY the summary text.\n\n"
        f"Excerpt:\n{sample}"
    )
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 90,
        "temperature": 0.1,
    }).encode("utf-8")

    for attempt in range(4):
        req = urllib.request.Request(
            OPENROUTER_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://local.mainframe-wiki",
                "X-Title": "Mainframe LLM Wiki Indexer",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                content = (data["choices"][0]["message"].get("content") or "").strip()
                cost = float(data.get("usage", {}).get("cost") or 0.0)
                if content:
                    return content, cost
        except urllib.error.HTTPError as e:
            if e.code == 402:
                raise RuntimeError("CREDIT_LIMIT")
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(1.5 * (2 ** attempt))
                continue
            raise
        except Exception:
            if attempt < 3:
                time.sleep(1.5 * (2 ** attempt))
                continue
            raise
    return "", 0.0


def update_tree_json(manual_id: str, updates: dict[str, str]):
    tree_path = TREES_DIR / f"{manual_id}.json"
    if not tree_path.exists():
        return
    data = json.loads(tree_path.read_text(encoding="utf-8"))

    def walk(nodes):
        for n in nodes:
            if n["node_id"] in updates:
                n["summary"] = updates[n["node_id"]]
                n["summary_source"] = "llm"
            if n.get("children"):
                walk(n["children"])

    walk(data["structure"])
    tree_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description="Enrich Mainframe Wiki TOC nodes with OpenRouter LLM summaries")
    p.add_argument("--model", default="upstage/solar-mini-4-5", help="OpenRouter model slug")
    p.add_argument("--max-level", type=int, default=2, help="Summarize TOC nodes up to this depth (default: 2)")
    p.add_argument("--manual", help="Only summarize a single manual_id")
    p.add_argument("--workers", type=int, default=20, help="Concurrent OpenRouter requests")
    p.add_argument("--dry-run", action="store_true", help="Estimate node count, tokens, and cost without calling API")
    args = p.parse_args()

    conn = sqlite3.connect(DB_PATH)
    sql = "SELECT manual_id, node_id, breadcrumb, start_page, end_page FROM toc_nodes WHERE level <= ? AND summary_source != 'llm'"
    params = [args.max_level]
    if args.manual:
        sql += " AND manual_id = ?"
        params.append(args.manual)
    nodes = conn.execute(sql, params).fetchall()

    if args.dry_run:
        est_in_tokens = len(nodes) * 650
        est_out_tokens = len(nodes) * 45
        est_cost = (est_in_tokens / 1e6) * 0.01 + (est_out_tokens / 1e6) * 0.04
        print(f"Nodes to summarize (level <= {args.max_level}): {len(nodes):,}")
        print(f"Estimated input tokens:  ~{est_in_tokens:,}")
        print(f"Estimated output tokens: ~{est_out_tokens:,}")
        print(f"Estimated cost (solar-mini-4-5 @ $0.01/$0.04): ~${est_cost:.2f}")
        return

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("Error: set OPENROUTER_API_KEY environment variable.", file=sys.stderr)
        sys.exit(1)

    print(f"Summarizing {len(nodes):,} nodes using {args.model} ({args.workers} workers)...", flush=True)
    jobs = [(m, nid, bc, fetch_section_sample(conn, m, sp, ep)) for (m, nid, bc, sp, ep) in nodes]

    updates_by_manual: dict[str, dict[str, str]] = {}
    done = 0
    errors = 0
    total_cost = 0.0

    def worker(item):
        m, nid, bc, sample = item
        summary, cost = call_openrouter(api_key, args.model, m, bc, sample)
        return m, nid, summary, cost

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(worker, j) for j in jobs]
        for fut in concurrent.futures.as_completed(futs):
            try:
                m, nid, summary, cost = fut.result()
                if not summary:
                    continue
                total_cost += cost
                conn.execute(
                    "UPDATE toc_nodes SET summary = ?, summary_source = 'llm' WHERE manual_id = ? AND node_id = ?",
                    (summary, m, nid),
                )
                updates_by_manual.setdefault(m, {})[nid] = summary
                done += 1
                if done % 250 == 0 or done == len(jobs):
                    conn.commit()
                    print(f"  Progress: {done:,}/{len(jobs):,} | errors: {errors} | cost so far: ${total_cost:.4f}", flush=True)
            except Exception as e:
                errors += 1
                if "CREDIT_LIMIT" in str(e):
                    print(f"  Hit credit limit after {done:,} nodes (${total_cost:.4f}). Stopping cleanly.", flush=True)
                    for f in futs:
                        f.cancel()
                    break
                if errors <= 10:
                    print(f"  Warn: {e}", file=sys.stderr, flush=True)

    # Rebuild toc_fts from updated toc_nodes
    conn.execute("DELETE FROM toc_fts")
    conn.execute(
        """
        INSERT INTO toc_fts (manual_id, category, node_id, level, start_page, end_page, title, breadcrumb, summary)
        SELECT t.manual_id, m.category, t.node_id, t.level, t.start_page, t.end_page, t.title, t.breadcrumb, t.summary
        FROM toc_nodes t JOIN manuals m ON t.manual_id = m.manual_id
        """
    )
    conn.execute("INSERT INTO toc_fts(toc_fts) VALUES('optimize')")
    conn.commit()
    conn.close()

    for m, upd in updates_by_manual.items():
        update_tree_json(m, upd)

    print(f"Done! Enriched {done:,} TOC nodes across {len(updates_by_manual)} manuals | Total cost: ${total_cost:.4f}", flush=True)


if __name__ == "__main__":
    main()
