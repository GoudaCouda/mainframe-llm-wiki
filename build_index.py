#!/usr/bin/env python3
"""Build the Mainframe LLM Wiki:
1. Extracts clean text from all PDFs in /home/antigravity/mainframe-docs/
2. Builds PageIndex-style hierarchical JSON trees from embedded PDF bookmarks
3. Exports clean Markdown files (with page markers) for rg / QMD compatibility
4. Builds a SQLite FTS5 (BM25) search database across both TOC sections and pages
"""

import glob
import json
import os
import re
import sqlite3
import time
from pathlib import Path
import pymupdf

WIKI_DIR = Path(os.environ.get("MAINFRAME_WIKI_DIR", Path(__file__).resolve().parent))
DOCS_DIR = Path(os.environ.get("MAINFRAME_DOCS_DIR", WIKI_DIR / "docs"))
if not DOCS_DIR.exists() and Path("/home/antigravity/mainframe-docs").exists():
    DOCS_DIR = Path("/home/antigravity/mainframe-docs")
TREES_DIR = WIKI_DIR / "trees"
MD_DIR = WIKI_DIR / "markdown"
DB_PATH = WIKI_DIR / "wiki.db"


def slugify(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("_").lower()


def clean_preview(text: str, title: str, max_chars: int = 240) -> str:
    """Extract a clean lead-in preview from the section's starting page."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # Skip header/footer noise and try to start near the section title
    title_norm = re.sub(r"\s+", " ", title).strip().lower()
    start_idx = 0
    for i, ln in enumerate(lines[:35]):
        ln_norm = re.sub(r"\s+", " ", ln).lower()
        if title_norm and (title_norm in ln_norm or ln_norm in title_norm) and len(ln_norm) > 3:
            start_idx = i + 1
            break
    snippet_lines = []
    for ln in lines[start_idx : start_idx + 12]:
        # Skip dotted TOC leaders or bare page numbers
        if re.match(r"^\d+$", ln) or "...." in ln:
            continue
        snippet_lines.append(ln)
    joined = re.sub(r"\s+", " ", " ".join(snippet_lines)).strip()
    if len(joined) > max_chars:
        joined = joined[: max_chars - 1].rsplit(" ", 1)[0] + "…"
    return joined


def build_tree(toc_raw: list, page_count: int, page_texts: list[str]):
    """Convert flat PyMuPDF TOC [(level, title, page), ...] into a PageIndex tree + flat node list."""
    flat_nodes = []
    for idx, entry in enumerate(toc_raw):
        level, title, page = entry[0], entry[1].strip(), max(1, min(int(entry[2]), page_count))
        node_id = f"n{idx + 1:04d}"
        flat_nodes.append(
            {
                "node_id": node_id,
                "level": level,
                "title": title,
                "start_page": page,
                "end_page": page_count,
                "parent_id": None,
                "breadcrumb": title,
                "summary": "",
                "summary_source": "preview",
                "children": [],
            }
        )

    # Compute end_page: next node with level <= current level (if on a later page, page-1 else same page)
    for i, node in enumerate(flat_nodes):
        for j in range(i + 1, len(flat_nodes)):
            if flat_nodes[j]["level"] <= node["level"]:
                next_start = flat_nodes[j]["start_page"]
                node["end_page"] = max(node["start_page"], next_start - 1 if next_start > node["start_page"] else next_start)
                break

    # Build hierarchy & breadcrumbs
    roots = []
    stack = []
    for node in flat_nodes:
        while stack and stack[-1]["level"] >= node["level"]:
            stack.pop()
        if stack:
            parent = stack[-1]
            node["parent_id"] = parent["node_id"]
            node["breadcrumb"] = f"{parent['breadcrumb']} > {node['title']}"
            parent["children"].append(node)
        else:
            roots.append(node)
        stack.append(node)

    # Attach zero-cost lead-in previews
    for node in flat_nodes:
        p_idx = node["start_page"] - 1
        if 0 <= p_idx < len(page_texts):
            node["summary"] = clean_preview(page_texts[p_idx], node["title"])

    return roots, flat_nodes


def init_db(conn: sqlite3.Connection):
    conn.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = NORMAL;

        DROP TABLE IF EXISTS manuals;
        DROP TABLE IF EXISTS toc_nodes;
        DROP TABLE IF EXISTS pages;
        DROP TABLE IF EXISTS pages_fts;
        DROP TABLE IF EXISTS toc_fts;

        CREATE TABLE manuals (
            manual_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            rel_path TEXT NOT NULL,
            md_path TEXT NOT NULL,
            tree_path TEXT NOT NULL,
            page_count INTEGER NOT NULL,
            toc_count INTEGER NOT NULL
        );

        CREATE TABLE toc_nodes (
            manual_id TEXT NOT NULL,
            node_id TEXT NOT NULL,
            parent_id TEXT,
            level INTEGER NOT NULL,
            title TEXT NOT NULL,
            breadcrumb TEXT NOT NULL,
            start_page INTEGER NOT NULL,
            end_page INTEGER NOT NULL,
            summary TEXT NOT NULL,
            summary_source TEXT NOT NULL,
            PRIMARY KEY (manual_id, node_id)
        );

        CREATE TABLE pages (
            manual_id TEXT NOT NULL,
            page_num INTEGER NOT NULL,
            section_id TEXT,
            breadcrumb TEXT,
            text TEXT NOT NULL,
            PRIMARY KEY (manual_id, page_num)
        );

        CREATE VIRTUAL TABLE pages_fts USING fts5(
            manual_id UNINDEXED,
            category UNINDEXED,
            page_num UNINDEXED,
            section_id UNINDEXED,
            breadcrumb,
            text,
            tokenize='porter unicode61 tokenchars ''_-*'''
        );

        CREATE VIRTUAL TABLE toc_fts USING fts5(
            manual_id UNINDEXED,
            category UNINDEXED,
            node_id UNINDEXED,
            level UNINDEXED,
            start_page UNINDEXED,
            end_page UNINDEXED,
            title,
            breadcrumb,
            summary,
            tokenize='porter unicode61 tokenchars ''_-*'''
        );
        """
    )


def main():
    t0 = time.time()
    TREES_DIR.mkdir(parents=True, exist_ok=True)
    MD_DIR.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(glob.glob(str(DOCS_DIR / "**" / "*.pdf"), recursive=True))
    print(f"Found {len(pdfs)} PDFs in {DOCS_DIR}")

    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    total_pages = 0
    total_nodes = 0

    for idx, pdf_path in enumerate(pdfs, 1):
        p = Path(pdf_path)
        rel_path = p.relative_to(DOCS_DIR)
        category = str(rel_path.parent)
        manual_id = slugify(p.stem)
        title = p.stem.replace("_", " ")

        doc = pymupdf.open(pdf_path)
        page_count = len(doc)
        toc_raw = doc.get_toc()

        # Extract text per page
        page_texts = []
        for i in range(page_count):
            txt = doc[i].get_text("text") or ""
            page_texts.append(txt)
        doc.close()

        # Build PageIndex-style tree
        roots, flat_nodes = build_tree(toc_raw, page_count, page_texts)

        # Preserve pre-computed LLM summaries if trees/<manual_id>.json already exists
        tree_file = TREES_DIR / f"{manual_id}.json"
        if tree_file.exists():
            try:
                old_data = json.loads(tree_file.read_text(encoding="utf-8"))
                old_summaries = {}
                def _collect(nodes):
                    for n in nodes:
                        if n.get("summary_source") == "llm" and n.get("summary"):
                            old_summaries[n["node_id"]] = n["summary"]
                        _collect(n.get("children", []))
                _collect(old_data.get("structure", []))
                for n in flat_nodes:
                    if n["node_id"] in old_summaries:
                        n["summary"] = old_summaries[n["node_id"]]
                        n["summary_source"] = "llm"
            except Exception:
                pass

        # Map each page -> deepest TOC node starting on or before that page
        page_to_node = [None] * page_count
        for node in flat_nodes:
            for pnum in range(node["start_page"], node["end_page"] + 1):
                cur = page_to_node[pnum - 1]
                if cur is None or node["level"] >= cur["level"]:
                    page_to_node[pnum - 1] = node

        # Save JSON tree
        tree_payload = {
            "manual_id": manual_id,
            "category": category,
            "title": title,
            "source_pdf": str(rel_path),
            "page_count": page_count,
            "toc_count": len(flat_nodes),
            "structure": roots,
        }
        tree_file.write_text(json.dumps(tree_payload, indent=2), encoding="utf-8")

        # Save Markdown file (for rg / QMD / direct reading)
        md_subdir = MD_DIR / category
        md_subdir.mkdir(parents=True, exist_ok=True)
        md_file = md_subdir / f"{manual_id}.md"
        with md_file.open("w", encoding="utf-8") as mf:
            mf.write(f"# {title}\n\n")
            mf.write(f"- **Manual ID:** `{manual_id}`\n")
            mf.write(f"- **Category:** `{category}`\n")
            mf.write(f"- **Pages:** {page_count}\n\n")
            for i, txt in enumerate(page_texts, 1):
                node = page_to_node[i - 1]
                bc = node["breadcrumb"] if node else ""
                mf.write(f"\n<!-- page: {i} | section: {bc} -->\n\n")
                mf.write(txt.rstrip() + "\n")

        # Insert into SQLite
        conn.execute(
            "INSERT INTO manuals VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                manual_id,
                category,
                title,
                str(rel_path),
                str(md_file.relative_to(WIKI_DIR)),
                str(tree_file.relative_to(WIKI_DIR)),
                page_count,
                len(flat_nodes),
            ),
        )

        conn.executemany(
            "INSERT INTO toc_nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    manual_id,
                    n["node_id"],
                    n["parent_id"],
                    n["level"],
                    n["title"],
                    n["breadcrumb"],
                    n["start_page"],
                    n["end_page"],
                    n["summary"],
                    n["summary_source"],
                )
                for n in flat_nodes
            ],
        )

        conn.executemany(
            "INSERT INTO toc_fts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    manual_id,
                    category,
                    n["node_id"],
                    n["level"],
                    n["start_page"],
                    n["end_page"],
                    n["title"],
                    n["breadcrumb"],
                    n["summary"],
                )
                for n in flat_nodes
            ],
        )

        page_rows = []
        page_fts_rows = []
        for i, txt in enumerate(page_texts, 1):
            node = page_to_node[i - 1]
            sec_id = node["node_id"] if node else None
            bc = node["breadcrumb"] if node else ""
            page_rows.append((manual_id, i, sec_id, bc, txt))
            page_fts_rows.append((manual_id, category, i, sec_id or "", bc, txt))

        conn.executemany("INSERT INTO pages VALUES (?, ?, ?, ?, ?)", page_rows)
        conn.executemany("INSERT INTO pages_fts VALUES (?, ?, ?, ?, ?, ?)", page_fts_rows)
        conn.commit()

        total_pages += page_count
        total_nodes += len(flat_nodes)
        print(f"[{idx:2d}/{len(pdfs)}] {manual_id:55s} | {page_count:4d} pp | {len(flat_nodes):4d} nodes")

    conn.execute("INSERT INTO pages_fts(pages_fts) VALUES('optimize')")
    conn.execute("INSERT INTO toc_fts(toc_fts) VALUES('optimize')")
    conn.commit()
    conn.close()

    elapsed = time.time() - t0
    db_mb = DB_PATH.stat().st_size / (1024 * 1024)
    print("-" * 75)
    print(f"Done in {elapsed:.1f}s | {len(pdfs)} manuals | {total_pages:,} pages | {total_nodes:,} TOC nodes | wiki.db: {db_mb:.1f} MB")


if __name__ == "__main__":
    main()
