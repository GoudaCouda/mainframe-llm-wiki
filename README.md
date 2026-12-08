# Mainframe LLM Wiki (BM25 + PageIndex Trees + MCP Server)

A fast, local, offline-ready **Mainframe Developer Documentation Wiki & MCP Server** covering **54+ official manuals (~30,000 pages)** across:

- **IBM z/OS 3.1:** JCL, JES2, TSO/E, REXX, UNIX System Services (USS / `BPXWDYN`), ISPF (Edit Macros, Services, User's Guides, SDSF), DFSMS (`IDCAMS`, `DFSMSdfp` Utilities, `DFSORT`, `DFSMS Managing Catalogs` / `IGGCSI00`, `DFSMS Using Data Sets`, `DFSMSdss`), MVS System Codes & Commands, Language Environment (LE), Program Management (Binder), Communications Server IP (`FTP`/TCP), JZOS (Java on z/OS)
- **IBM Enterprise COBOL 6.4:** Language Reference & Programming Guide
- **Broadcom:** CA 7 Workload Automation, SYSVIEW 17.0, CA Librarian 4.4 / ELIPS
- **Software AG:** Natural 9.2/9.3 & Adabas 8.6 (Mainframe)
- **Oracle:** Pro*COBOL 21c & Oracle Precompilers

Pre-computed **LLM-summarized PageIndex JSON trees** (`trees/*.json`, 30,089 TOC nodes) are committed in this repo so you can rebuild the full SQLite FTS5 (BM25) search index locally in ~60 seconds at **\$0 cost**.

---

## Quick Start

```bash
# 1. Install Python dependency (PyMuPDF)
pip install -r requirements.txt

# 2. Download all official vendor PDF manuals into ./docs
chmod +x download_docs.sh
./download_docs.sh

# 3. Build wiki.db (SQLite FTS5 BM25) + Markdown exports
#    Automatically reuses the pre-computed LLM summaries in ./trees/*.json
python3 build_index.py
```

---

## CLI Usage (`wiki_cli.py`)

```bash
# List all indexed manuals
./wiki_cli.py list

# Exact error code / command / syntax lookup (BM25 over pages)
./wiki_cli.py search "B37" --manual zos_mvs_system_codes_3.1
./wiki_cli.py search "IGGCSI00" --mode sections

# Open-ended cross-manual section routing (BM25 over LLM-summarized TOC trees)
./wiki_cli.py search "GDGORDER FIFO" --mode sections --limit 5

# Inspect a manual's PageIndex-style TOC tree
./wiki_cli.py toc zos_mvs_jcl_reference_3.1 --max-depth 2

# Read a full section or page range
./wiki_cli.py read zos_mvs_jcl_reference_3.1 --node n0417
./wiki_cli.py read zos_dfsms_managing_catalogs_3.1 --pages 221 225
```

---

## MCP Server (`mcp_server.py`)

Zero-dependency stdio MCP server exposing 5 tools:
- `list_manuals(category?)`
- `search_wiki(query, mode="pages"|"sections", manual_id?, category?, limit=10)`
- `get_toc(manual_id, node_id?, max_depth=2)`
- `read_section(manual_id, node_id, max_pages=15)`
- `read_pages(manual_id, start_page, end_page)`

Example MCP client configuration (Claude Code / Cursor / Antigravity):
```json
{
  "mcpServers": {
    "mainframe-wiki": {
      "command": "python3",
      "args": ["/absolute/path/to/mainframe-wiki/mcp_server.py"]
    }
  }
}
```

---

## Adding New Manuals & Optional LLM Summarization

1. Drop any new PDFs into `./docs/<category>/` and re-run `python3 build_index.py`.
2. *(Optional)* Enrich any newly added TOC nodes with concise LLM summaries via OpenRouter:
   ```bash
   # Preview node count and cost estimate first
   ./summarize_openrouter.py --dry-run --max-level 99

   # Run summarization (only summarizes nodes not already marked 'llm')
   OPENROUTER_API_KEY="sk-or-..." ./summarize_openrouter.py --max-level 99 --model upstage/solar-mini-4-5 --workers 32
   ```

## Environment Variables

- `MAINFRAME_WIKI_DIR` — Override wiki root directory (defaults to repo directory)
- `MAINFRAME_DOCS_DIR` — Override PDF source directory (defaults to `./docs`)
- `OPENROUTER_API_KEY` — Only needed if running `summarize_openrouter.py` on newly added PDFs
