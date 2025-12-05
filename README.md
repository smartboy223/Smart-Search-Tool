# 🔎 Smart Search Tool

A fast, desktop-friendly text search tool built with Python + Tkinter. Scan large directories of `.txt` files, filter with AND/OR/NOT/LIKE, edit results inline, and export clean lists — all in a modern dark UI.

## ✨ Highlights
- 🚀 Multi‑file streaming scan (no large file loads)
- 🧠 Logical queries: `AND`, `OR`, `NOT`, `LIKE` (SIEM‑style)
- ⚡ Fast Mode (concurrent scanning)
- 🧰 Inline tools: Sort A–Z, Replace (Ctrl+H), Remove Duplicates
- 💾 Export: Save As, Quick Save (`refined_results.txt`)
- 📊 Real progress with percent, files processed, and elapsed time
- 🎛 Clean, structured Settings panel with display toggles

## 📦 Requirements
- Python 3.7+
- Works best on Windows; cross‑platform scanning supported. Console is hidden on Windows.

## ▶️ Run
Clone and start:
```bash
git clone https://github.com/smartboy223/smart-search-tool.git
cd smart-search-tool
python smart_search.py
```

## 🧭 Usage
1. Change directory or use the default script directory
2. Select files (📁) — all `.txt` files are selected by default
3. Enter a query or leave it blank to scan all non‑empty lines
4. Optionally set Exclude keywords (comma‑separated)
5. Adjust Settings:
   - Max Results
   - Case Sensitive / Whole Word Only / Fast Mode
   - Display toggles and Content Only export
6. Click 🔍 Search to stream results into the table
7. Use Tools to Sort / Replace / De‑dup before saving
8. Save via 💾 Save As or 💾 Quick Save

## 🔤 Query Syntax (SIEM‑style)
- Precedence: `NOT > AND > OR`
- `A AND B`: both appear in the same line
- `A OR B`: either appears
- `NOT A`: `A` does not appear
- `A LIKE B`: equivalent to `A AND B`
- Parentheses: not supported (ignored)
- Matching is substring‑based (use Whole Word for boundary matching)

Examples:
- `error AND login`
- `error OR warning`
- `success AND NOT failed`
- `user LIKE admin` (same as `user AND admin`)
- `domain AND NOT .net`

## 🧰 Result Editing
- 🔡 Sort A–Z: Sorts by line content (case‑insensitive)
- 🔁 Replace (Ctrl+H): Replace across current results; optional case sensitive
- 🧹 Remove Duplicates: Removes duplicate lines and empties created by Replace

## 💾 Export
- Save As: writes the current UI results (tab‑separated when display columns enabled). If the UI is empty, it rescans using the last query/options
- Quick Save: writes `refined_results.txt` in the selected directory
- Content Only: exports only line content

## 📊 Progress
- Centered bar with percent, files processed, elapsed time
- Stops scanning immediately when Max Results is reached

## ⌨️ Shortcuts
- `Ctrl+F` Focus search
- `Ctrl+R` Run search
- `Ctrl+S` Save As
- `Ctrl+Shift+S` Quick Save
- `Ctrl+H` Replace dialog
- `Ctrl+D` Remove duplicates
- `Esc` Clear
- `F1` Syntax help

## 🏎️ Performance Tips
- Narrow queries and use Exclude to reduce high hit rates
- Whole Word adds boundary checks — keep off unless needed
- Fast Mode uses multiple threads; disk throughput is often the bottleneck
- Max Results stops the scan to keep the UI responsive

## 🧩 Notes
- LIKE is implemented as AND between two tokens
- Regex checkbox has been removed; matching is substring‑based or whole‑word via boundaries
- Parentheses are currently ignored; grouping not supported

## 📁 Files
- `smart_search.py` — main application
- `INSTRUCTIONS.txt` — quick usage guide
- `refined_results.txt` — quick save output (when used)
- `search_results_YYYYMMDD_HHMMSS.txt` — saved exports via Save As

Repository:
- https://github.com/smartboy223/smart-search-tool

## 📜 License
Specify a license before publishing (e.g., MIT).

---
Built to handle large text datasets with a simple, powerful desktop workflow. ✨
