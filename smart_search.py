import tkinter as tk
from tkinter import messagebox, ttk, filedialog
import os
import threading
import queue
import subprocess
import time
from datetime import datetime
import sys
import re

default_max_results = 100000
searching = False
stop_search = False
live_result_queue = queue.Queue()
search_start_time = 0
DEBUG = True
default_excluded_keywords = []
file_excluded_keywords = []
DARK_BG = "#2b2b2b"
DARK_FG = "#ffffff"
DARK_ENTRY_BG = "#404040"
DARK_BUTTON_BG = "#505050"
DARK_BUTTON_HOVER = "#606060"
ACCENT_BLUE = "#4a9eff"
ACCENT_GREEN = "#4caf50"
ACCENT_RED = "#f44336"
ACCENT_YELLOW = "#ffb74d"
ACCENT_ORANGE = "#ff9800"

def debug_print(msg):
    if DEBUG:
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {msg}")

if sys.platform == "win32":
    import ctypes
    _kernel32 = ctypes.WinDLL("kernel32")
    _user32 = ctypes.WinDLL("user32")
    _hWnd = _kernel32.GetConsoleWindow()
    if _hWnd:
        _user32.ShowWindow(_hWnd, 0)
    CREATE_NO_WINDOW = 0x08000000
    subprocess_flags = CREATE_NO_WINDOW
else:
    subprocess_flags = 0

try:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    selected_directory = script_dir
except NameError:
    selected_directory = os.getcwd()

try:
    current_script = os.path.basename(__file__)
except NameError:
    current_script = "script.py"
excluded_files = {"refined_results.txt", current_script.lower(), "search_results.txt"}
selected_files = {}

def _hex_to_rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def _rgb_to_hex(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"

def _adjust_color(hex_color, delta):
    r, g, b = _hex_to_rgb(hex_color)
    r = max(0, min(255, r + delta))
    g = max(0, min(255, g + delta))
    b = max(0, min(255, b + delta))
    return _rgb_to_hex(r, g, b)

# Search state for saving all results
ui_capped = False
last_parsed_query = None
last_combined_exclude = []
last_search_options = {}
last_selected_file_list = []
progress_update_running = False
progress_glow_running = False
progress_glow_phase = 0
progress_border = None

def get_file_size_mb(filepath):
    try:
        return os.path.getsize(filepath) / (1024 * 1024)
    except:
        return 0

def format_file_size(size_mb):
    if size_mb >= 1024:
        return f"{size_mb / 1024:.2f} GB"
    if size_mb >= 1:
        return f"{size_mb:.2f} MB"
    return f"{size_mb * 1024:.2f} KB"

def load_input_files(directory):
    files = []
    total_size = 0
    try:
        for filename in os.listdir(directory):
            if filename.lower().endswith('.txt') and filename.lower() not in excluded_files:
                filepath = os.path.join(directory, filename)
                files.append(filepath)
                total_size += get_file_size_mb(filepath)
        debug_print(f"Found {len(files)} files, total size: {format_file_size(total_size)}")
    except Exception as e:
        debug_print(f"Error loading files: {e}")
    return files

input_files = load_input_files(selected_directory)

class QueryParser:
    def __init__(self):
        self.operators = ['AND', 'OR', 'NOT']
        
    def parse_query(self, query_text):
        if not query_text.strip():
            return {'type': 'empty', 'conditions': []}
        query_text = query_text.strip()
        if not any(op in query_text.upper() for op in self.operators) and '(' not in query_text:
            keywords = [kw.strip() for kw in query_text.split(",") if kw.strip()]
            if len(keywords) > 1:
                return {'type': 'or', 'conditions': [{'type': 'keyword', 'value': kw} for kw in keywords]}
            elif len(keywords) == 1:
                return {'type': 'keyword', 'value': keywords[0]}
        return self._parse_complex_query(query_text)
    
    def _parse_complex_query(self, query):
        try:
            query = self._handle_parentheses(query)
            or_parts = self._split_by_operator(query, 'OR')
            if len(or_parts) > 1:
                return {'type': 'or', 'conditions': [self._parse_complex_query(part.strip()) for part in or_parts]}
            and_parts = self._split_by_operator(query, 'AND')
            if len(and_parts) > 1:
                return {'type': 'and', 'conditions': [self._parse_complex_query(part.strip()) for part in and_parts]}
            if query.upper().startswith('NOT '):
                return {'type': 'not', 'condition': self._parse_complex_query(query[4:].strip())}
            like_parts = self._split_by_operator(query, 'LIKE')
            if len(like_parts) == 2:
                return {'type': 'like', 'keyword': like_parts[0].strip(), 'pattern': like_parts[1].strip()}
            return {'type': 'keyword', 'value': query.strip()}
        except Exception as e:
            debug_print(f"Query parsing error: {e}")
            return {'type': 'keyword', 'value': query.strip()}
    
    def _handle_parentheses(self, query):
        return query.replace('(', '').replace(')', '')
    
    def _split_by_operator(self, query, operator):
        pattern = r'\b' + operator + r'\b'
        return re.split(pattern, query, flags=re.IGNORECASE)
    
    def evaluate_line(self, line_content, parsed_query, case_sensitive=False):
        return self._evaluate_condition(line_content, parsed_query, case_sensitive)
    
    def _evaluate_condition(self, line_content, condition, case_sensitive=False):
        if not case_sensitive:
            line_content = line_content.lower()
        condition_type = condition.get('type', 'keyword')
        if condition_type == 'keyword':
            keyword = condition['value']
            if not case_sensitive:
                keyword = keyword.lower()
            return keyword in line_content
        elif condition_type == 'and':
            return all(self._evaluate_condition(line_content, cond, case_sensitive) for cond in condition['conditions'])
        elif condition_type == 'or':
            return any(self._evaluate_condition(line_content, cond, case_sensitive) for cond in condition['conditions'])
        elif condition_type == 'not':
            return not self._evaluate_condition(line_content, condition['condition'], case_sensitive)
        elif condition_type == 'like':
            keyword = condition['keyword']
            pattern = condition['pattern']
            if not case_sensitive:
                keyword = keyword.lower()
                pattern = pattern.lower()
            return keyword in line_content and pattern in line_content
        elif condition_type == 'empty':
            return True
        return False
    
    def get_keywords_for_ripgrep(self, parsed_query):
        keywords = set()
        self._extract_keywords(parsed_query, keywords)
        return list(keywords)
    
    def _extract_keywords(self, condition, keywords):
        condition_type = condition.get('type', 'keyword')
        if condition_type == 'keyword':
            keywords.add(condition['value'])
        elif condition_type in ['and', 'or']:
            for cond in condition.get('conditions', []):
                self._extract_keywords(cond, keywords)
        elif condition_type == 'not':
            self._extract_keywords(condition.get('condition', {}), keywords)
        elif condition_type == 'like':
            keywords.add(condition.get('keyword', ''))
            keywords.add(condition.get('pattern', ''))

query_parser = QueryParser()

def show_file_selector():
    global selected_files
    file_window = tk.Toplevel(root)
    file_window.title("Select Files to Search")
    file_window.geometry("600x500")
    file_window.configure(bg=DARK_BG)
    header_frame = tk.Frame(file_window, bg=DARK_BG)
    header_frame.pack(fill=tk.X, padx=10, pady=10)
    tk.Label(header_frame, text="Select files to include in search:", font=("Segoe UI", 12, "bold"), fg=DARK_FG, bg=DARK_BG).pack(side=tk.LEFT)
    button_frame = tk.Frame(file_window, bg=DARK_BG)
    button_frame.pack(fill=tk.X, padx=10, pady=5)
    
    def select_all():
        for item in file_listbox.get_children():
            file_listbox.set(item, 'selected', '✓')
            filepath = file_listbox.set(item, 'filepath')
            selected_files[filepath] = True
    
    def select_none():
        for item in file_listbox.get_children():
            file_listbox.set(item, 'selected', '')
            filepath = file_listbox.set(item, 'filepath')
            selected_files[filepath] = False
    
    tk.Button(button_frame, text="Select All", command=select_all, bg=ACCENT_GREEN, fg=DARK_FG, font=("Segoe UI", 9), padx=15, pady=5).pack(side=tk.LEFT, padx=5)
    tk.Button(button_frame, text="Deselect All", command=select_none, bg=ACCENT_ORANGE, fg=DARK_FG, font=("Segoe UI", 9), padx=15, pady=5).pack(side=tk.LEFT, padx=5)
    list_frame = tk.Frame(file_window, bg=DARK_BG)
    list_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    file_listbox = ttk.Treeview(list_frame, columns=('selected', 'filename', 'size', 'filepath'), show='tree headings', style="Dark.Treeview")
    file_listbox.heading('#0', text='')
    file_listbox.heading('selected', text='✓')
    file_listbox.heading('filename', text='File Name')
    file_listbox.heading('size', text='Size')
    file_listbox.heading('filepath', text='Path')
    file_listbox.column('#0', width=0, stretch=False)
    file_listbox.column('selected', width=40, anchor='center')
    file_listbox.column('filename', width=250)
    file_listbox.column('size', width=80, anchor='e')
    file_listbox.column('filepath', width=200)
    scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=file_listbox.yview)
    file_listbox.configure(yscrollcommand=scrollbar.set)
    file_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    
    for filepath in input_files:
        filename = os.path.basename(filepath)
        size_mb = get_file_size_mb(filepath)
        size_display = format_file_size(size_mb)
        is_selected = selected_files.get(filepath, True)
        selected_mark = '✓' if is_selected else ''
        file_listbox.insert('', 'end', values=(selected_mark, filename, size_display, filepath))
    
    def toggle_selection(event):
        item = file_listbox.identify('item', event.x, event.y)
        if item:
            current = file_listbox.set(item, 'selected')
            new_val = '' if current == '✓' else '✓'
            file_listbox.set(item, 'selected', new_val)
            filepath = file_listbox.set(item, 'filepath')
            selected_files[filepath] = (new_val == '✓')
    
    file_listbox.bind('<Button-1>', toggle_selection)
    
    def update_status():
        selected_count = sum(1 for v in selected_files.values() if v)
        total_count = len(input_files)
        status_text = f"Selected: {selected_count} / {total_count} files"
        status_label.config(text=status_text)
    
    status_label = tk.Label(file_window, text="", font=("Segoe UI", 10), fg=ACCENT_BLUE, bg=DARK_BG)
    status_label.pack(pady=5)
    
    def apply_selection():
        update_file_count_display()
        file_window.destroy()
    
    tk.Button(file_window, text="Apply Selection", command=apply_selection, bg=ACCENT_BLUE, fg=DARK_FG, font=("Segoe UI", 10, "bold"), padx=20, pady=8).pack(pady=10)
    if not selected_files:
        for filepath in input_files:
            selected_files[filepath] = True
    update_status()

def change_directory():
    global selected_directory, input_files, selected_files
    new_dir = filedialog.askdirectory(initialdir=selected_directory, title="Select Directory to Scan")
    if new_dir:
        selected_directory = new_dir
        input_files = load_input_files(selected_directory)
        selected_files = {f: True for f in input_files}
        directory_label.config(text=f"Directory: {selected_directory}")
        update_file_count_display()

def update_file_count_display():
    if not selected_files:
        for filepath in input_files:
            selected_files[filepath] = True
    selected_count = sum(1 for f, selected in selected_files.items() if selected and os.path.exists(f))
    total_count = len([f for f in input_files if os.path.exists(f)])
    selected_size = sum(get_file_size_mb(f) for f, selected in selected_files.items() if selected and os.path.exists(f))
    total_size = sum(get_file_size_mb(f) for f in input_files if os.path.exists(f))
    file_count_label.config(text=f"Files: {selected_count}/{total_count} selected | Size: {format_file_size(selected_size)}/{format_file_size(total_size)}")

def load_excluded_file():
    global file_excluded_keywords
    file_path = filedialog.askopenfilename(title="Select Exclude Keywords File", filetypes=[("Text Files", "*.txt")])
    if file_path:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                file_excluded_keywords = [line.strip() for line in f if line.strip()]
            messagebox.showinfo("Loaded", f"Loaded {len(file_excluded_keywords)} exclude keywords")
            excluded_keywords_label.config(text=f"Exclusions: {len(file_excluded_keywords)} keywords")
        except Exception as e:
            messagebox.showerror("Error", f"Error loading file: {e}")

def search_file_with_logical_operators(file_path, parsed_query, exclude_keywords, search_options, progress_hook=None):
    case_sensitive = search_options.get('case_sensitive', False)
    whole_word = search_options.get('whole_word', False)
    file_size = get_file_size_mb(file_path)
    file_name = os.path.basename(file_path)
    debug_print(f"\n>>> Starting full file scan in {file_name} ({file_size:.1f} MB)")
    matches_found = 0
    lines_scanned = 0
    compiled_word_patterns = None
    exclude_pattern = None
    if whole_word:
        kws = query_parser.get_keywords_for_ripgrep(parsed_query)
        flags = 0 if case_sensitive else re.IGNORECASE
        compiled_word_patterns = [re.compile(r"\b" + re.escape(k) + r"\b", flags) for k in kws]
    if exclude_keywords:
        parts = [re.escape(x) for x in exclude_keywords if x]
        if parts:
            flags = 0 if case_sensitive else re.IGNORECASE
            exclude_pattern = re.compile("|".join(parts), flags)
    try:
        with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
            for line_num, line in enumerate(f, 1):
                if stop_search:
                    break
                lines_scanned += 1
                line = line.rstrip('\n\r')
                if not line:
                    continue
                if exclude_pattern and exclude_pattern.search(line):
                    continue
                if progress_hook and (line_num & 255) == 0:
                    try:
                        progress_hook(file_path, f.tell())
                    except Exception:
                        pass
                if compiled_word_patterns is not None:
                    ok = True
                    for pat in compiled_word_patterns:
                        if not pat.search(line):
                            ok = False
                            break
                    if not ok:
                        continue
                if not query_parser.evaluate_line(line, parsed_query, case_sensitive):
                    continue
                matches_found += 1
                result = (line_num, file_path, line, str(parsed_query.get('type', 'complex')))
                yield result
                if matches_found % 100 == 0:
                    debug_print(f"    ...found {matches_found} matches in {lines_scanned} lines...")
        debug_print(f"<<< Completed {file_name}: {matches_found} matches from {lines_scanned} total lines")
    except Exception as e:
        debug_print(f"  Error scanning file: {e}")
        yield (None, file_path, f"Error: {e}", "error")

def fast_scan_files(file_list, parsed_query, exclude_keywords, search_options, on_result=None, on_file_done=None, progress_hook=None):
    import concurrent.futures
    total_results = 0
    def process_one(fp):
        nonlocal total_results
        try:
            for res in search_file_with_logical_operators(fp, parsed_query, exclude_keywords, search_options, progress_hook=progress_hook):
                if stop_search:
                    break
                if res[0] is None:
                    continue
                total_results += 1
                if on_result:
                    on_result(res)
        finally:
            if on_file_done:
                on_file_done(fp)
    workers = min(8, (os.cpu_count() or 4))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(process_one, fp) for fp in file_list]
        for f in futures:
            try:
                f.result()
            except Exception as e:
                debug_print(f"Fast scan error: {e}")
    return total_results

def add_result_to_tree(result):
    global result_counter
    line_num, file_path, content, query_type = result
    result_counter += 1
    tag = "oddrow" if result_counter % 2 == 1 else "evenrow"
    display_content = content[:800] if len(content) > 800 else content
    full_data = {'number': result_counter, 'line': line_num, 'file': os.path.basename(file_path), 'content': content}
    values = []
    if show_number_var.get():
        values.append(result_counter)
    if show_line_var.get():
        values.append(line_num if line_num else "N/A")
    if show_file_var.get():
        values.append(os.path.basename(file_path))
    values.append(display_content)
    item_id = tree.insert("", "end", values=values, tags=(tag,))
    tree_items_data[item_id] = full_data
    tree.see(tree.get_children()[-1])
    total_label.config(text=f"Results: {result_counter} (Live)")

def update_tree_columns():
    columns = []
    headings = []
    widths = []
    if show_number_var.get():
        columns.append("No.")
        headings.append("No.")
        widths.append(60)
    if show_line_var.get():
        columns.append("Line")
        headings.append("Line")
        widths.append(80)
    if show_file_var.get():
        columns.append("File")
        headings.append("File")
        widths.append(250)
    columns.append("Content")
    headings.append("Content")
    widths.append(1200)
    tree.configure(columns=columns)
    tree.heading("#0", text="")
    tree.column("#0", width=0, stretch=False)
    for i, (col, heading, width) in enumerate(zip(columns, headings, widths)):
        tree.heading(col, text=heading)
        if col == "Content":
            tree.column(col, width=width, anchor="w", minwidth=300)
        elif col in ["No.", "Line"]:
            tree.column(col, width=width, anchor="center", minwidth=50)
        else:
            tree.column(col, width=width, anchor="w", minwidth=150)

def stop_search_func():
    global stop_search
    stop_search = True
    status_label.config(text="Stopping search...")
    stop_button.config(state=tk.DISABLED)

def refine_lines():
    global searching, search_start_time, stop_search, result_counter, tree_items_data
    if searching:
        return
    include_text = keyword_entry.get().strip()
    parsed_query = query_parser.parse_query(include_text)
    search_start_time = time.time()
    stop_search = False
    result_counter = 0
    tree_items_data = {}
    stop_button.config(state=tk.NORMAL)
    exclude_text = exclude_entry.get().strip()
    user_exclude = [kw.strip() for kw in exclude_text.split(",") if kw.strip()] if exclude_text else []
    combined_exclude = list(set(user_exclude + file_excluded_keywords + default_excluded_keywords))
    try:
        max_results = int(result_limit_entry.get())
    except ValueError:
        max_results = default_max_results
    search_options = {'case_sensitive': case_var.get(), 'whole_word': whole_word_var.get()}
    global last_parsed_query, last_combined_exclude, last_search_options, ui_capped, last_selected_file_list
    last_parsed_query = parsed_query
    last_combined_exclude = combined_exclude
    last_search_options = search_options
    ui_capped = False
    debug_print(f"\n{'='*70}")
    debug_print(f"STARTING ENHANCED LOGICAL SEARCH")
    debug_print(f"Original query: {include_text}")
    debug_print(f"Parsed query: {parsed_query}")
    debug_print(f"Options: Case={search_options['case_sensitive']}, WholeWord={search_options['whole_word']}, FastMode={fast_mode_var.get()}")
    debug_print(f"{'='*70}\n")
    progress_var.set(0)
    status_label.config(text="Searching with logical operators...")
    tree.delete(*tree.get_children())
    update_tree_columns()
    
    def search_thread():
        global searching, stop_search, result_counter
        searching = True
        selected_file_list = [f for f, selected in selected_files.items() if selected and os.path.exists(f)]
        last_selected_file_list = list(selected_file_list)
        num_files = len(selected_file_list)
        if num_files == 0:
            root.after(0, lambda: messagebox.showwarning("No Files", "No files selected for search"))
            searching = False
            return
        files_processed = 0
        total_results = 0
        file_sizes = {fp: os.path.getsize(fp) for fp in selected_file_list}
        total_bytes = sum(file_sizes.values())
        file_bytes_done = {fp: 0 for fp in selected_file_list}
        global progress_update_running
        progress_update_running = True
        def progress_glow_tick():
            global progress_glow_phase
            if not progress_update_running:
                return
            progress_glow_phase = (progress_glow_phase + 1) % 40
            delta = -10 + int(6 * (1 + __import__('math').sin(progress_glow_phase / 40 * 3.14159 * 2)))
            try:
                style.configure("Dark.Horizontal.TProgressbar", background=_adjust_color(ACCENT_BLUE, delta))
            except Exception:
                pass
            root.after(120, progress_glow_tick)
        def progress_updater():
            if not progress_update_running:
                return
            done_bytes = sum(file_bytes_done.values())
            pct = (done_bytes / total_bytes) * 100 if total_bytes > 0 else 0
            progress_var.set(pct)
            elapsed = time.time() - search_start_time
            progress_label.config(text=f"{pct:.1f}% | {files_processed}/{num_files} files | {elapsed:.1f}s")
            root.after(200, progress_updater)
        def progress_hook(fp, pos):
            file_bytes_done[fp] = min(pos, file_sizes.get(fp, pos))
        root.after(0, progress_updater)
        root.after(0, progress_glow_tick)
        try:
            insert_to_ui = True
            fast_done = threading.Event()
            processed_files = 0
            def drain_queue():
                nonlocal insert_to_ui, total_results
                drained = 0
                while drained < 500:
                    try:
                        res = live_result_queue.get_nowait()
                    except queue.Empty:
                        break
                    drained += 1
                    if insert_to_ui:
                        add_result_to_tree(res)
                    total_results += 1
                    if total_results % 50 == 0:
                        status_label.config(text=f"Found {total_results} results (logical search...)")
                    if total_results >= max_results:
                        stop_search = True
                        progress_update_running = False
                        fast_done.set()
                        status_label.config(text=f"Reached max {max_results} results")
                        break
                # update progress based on processed_files
                if num_files > 0:
                    pct = (processed_files / num_files) * 100
                    progress_var.set(pct)
                if searching and not fast_done.is_set() and not stop_search:
                    root.after(50, drain_queue)
            if fast_mode_var.get():
                root.after(0, drain_queue)
                def on_result(res):
                    if not stop_search:
                        live_result_queue.put(res)
                def on_file_done(fp):
                    nonlocal processed_files
                    processed_files += 1
                progress_label.config(text=f"Fast mode scanning {num_files} files...")
                fast_scan_files(selected_file_list, parsed_query, combined_exclude, search_options, on_result=on_result, on_file_done=on_file_done, progress_hook=progress_hook)
                fast_done.set()
                files_processed = num_files
            else:
                for file_idx, file_path in enumerate(selected_file_list):
                    if stop_search:
                        break
                    progress_label.config(text=f"File {file_idx + 1}/{num_files}: {os.path.basename(file_path)}")
                    for result in search_file_with_logical_operators(file_path, parsed_query, combined_exclude, search_options, progress_hook=progress_hook):
                        if stop_search:
                            break
                        if insert_to_ui:
                            root.after(0, add_result_to_tree, result)
                        total_results += 1
                        if total_results % 10 == 0:
                            root.after(0, lambda tr=total_results: status_label.config(text=f"Found {tr} results (logical search...)"))
                        if total_results >= max_results:
                            stop_search = True
                            progress_update_running = False
                            status_label.config(text=f"Reached max {max_results} results")
                            break
                    file_bytes_done[file_path] = file_sizes.get(file_path, file_bytes_done.get(file_path, 0))
                    files_processed += 1
                    if stop_search:
                        break
            elapsed = time.time() - search_start_time
            debug_print(f"\n{'='*70}")
            debug_print(f"ENHANCED SEARCH COMPLETE")
            debug_print(f"Query type: {parsed_query.get('type', 'unknown')}")
            debug_print(f"Total results: {total_results}")
            debug_print(f"Files processed: {files_processed}/{num_files}")
            debug_print(f"Time: {elapsed:.2f} seconds")
            debug_print(f"{'='*70}\n")
            root.after(0, lambda: progress_var.set(100))
            root.after(0, lambda: progress_label.config(text=f"100.0% | {files_processed}/{num_files} files | {elapsed:.1f}s"))
            root.after(0, lambda: status_label.config(text=f"Complete: {total_results} results in {elapsed:.1f}s"))
            root.after(0, lambda: total_label.config(text=f"Total Results: {total_results}"))
        except Exception as e:
            debug_print(f"Search error: {e}")
            root.after(0, lambda: status_label.config(text=f"Error: {e}"))
        progress_update_running = False
        searching = False
        stop_search = False
        root.after(0, lambda: stop_button.config(state=tk.DISABLED))
    
    thread = threading.Thread(target=search_thread, daemon=True)
    thread.start()

def clear_results():
    global stop_search, tree_items_data
    stop_search = True
    tree.delete(*tree.get_children())
    tree_items_data = {}
    keyword_entry.delete(0, tk.END)
    exclude_entry.delete(0, tk.END)
    total_label.config(text="Total Results: 0")
    progress_var.set(0)
    progress_label.config(text="Ready")
    status_label.config(text="Ready")
    stop_button.config(state=tk.DISABLED)

def copy_selected_result():
    selection = tree.selection()
    if not selection:
        messagebox.showinfo("No Selection", "Please select results to copy.")
        return
    copied = []
    for item in selection:
        if export_content_only_var.get():
            if item in tree_items_data:
                copied.append(tree_items_data[item]['content'])
        else:
            values = tree.item(item, "values")
            copied.append(" | ".join(str(v) for v in values))
    root.clipboard_clear()
    root.clipboard_append("\n".join(copied))
    root.update()
    status_label.config(text=f"Copied {len(copied)} result(s)")
    root.after(2000, lambda: status_label.config(text="Ready"))

def copy_all_results():
    items = tree.get_children()
    if not items:
        messagebox.showinfo("No Results", "No results to copy.")
        return
    copied = []
    for item in items:
        if export_content_only_var.get():
            if item in tree_items_data:
                copied.append(tree_items_data[item]['content'])
        else:
            values = tree.item(item, "values")
            copied.append(" | ".join(str(v) for v in values))
    root.clipboard_clear()
    root.clipboard_append("\n".join(copied))
    root.update()
    status_label.config(text=f"Copied {len(copied)} results")
    root.after(2000, lambda: status_label.config(text="Ready"))

def get_all_full_data():
    items = tree.get_children()
    datas = []
    for item in items:
        if item in tree_items_data:
            datas.append(tree_items_data[item])
    return datas

def insert_edited_row(full_data):
    global result_counter
    result_counter += 1
    tag = "oddrow" if result_counter % 2 == 1 else "evenrow"
    display_content = full_data['content'][:800] if len(full_data['content']) > 800 else full_data['content']
    values = []
    if show_number_var.get():
        values.append(result_counter)
    if show_line_var.get():
        values.append(full_data.get('line', "N/A"))
    if show_file_var.get():
        values.append(full_data.get('file', ""))
    values.append(display_content)
    item_id = tree.insert("", "end", values=values, tags=(tag,))
    tree_items_data[item_id] = {
        'number': result_counter,
        'line': full_data.get('line'),
        'file': full_data.get('file') if full_data.get('file') else full_data.get('file'),
        'content': full_data['content']
    }
    tree.see(tree.get_children()[-1])
    total_label.config(text=f"Results: {result_counter} (Edited)")

def rebuild_tree_from_data(datas):
    global tree_items_data, result_counter
    tree.delete(*tree.get_children())
    tree_items_data = {}
    result_counter = 0
    update_tree_columns()
    for d in datas:
        insert_edited_row(d)

def sort_results_az():
    datas = get_all_full_data()
    datas.sort(key=lambda d: d['content'].lower())
    rebuild_tree_from_data(datas)
    status_label.config(text=f"Sorted A-Z ({len(datas)} rows)")

def remove_duplicates():
    datas = get_all_full_data()
    seen = set()
    unique = []
    empties_removed = 0
    for d in datas:
        c = d['content']
        if not c.strip():
            empties_removed += 1
            continue
        if c not in seen:
            seen.add(c)
            unique.append(d)
    removed = len(datas) - len(unique)
    rebuild_tree_from_data(unique)
    status_label.config(text=f"Removed duplicates ({removed} removed, {empties_removed} empty)")
    messagebox.showinfo("De-dup", f"Removed {removed} line(s) including {empties_removed} empty.\nRemaining: {len(unique)} line(s).")

def show_replace_dialog():
    dlg = tk.Toplevel(root)
    dlg.title("Replace (Ctrl+H)")
    dlg.configure(bg=DARK_BG)
    dlg.transient(root)
    dlg.grab_set()
    tk.Label(dlg, text="Find:", fg=DARK_FG, bg=DARK_BG, font=("Segoe UI", 10)).pack(pady=(10,0))
    find_entry = tk.Entry(dlg, width=60, font=("Segoe UI", 11), bg=DARK_ENTRY_BG, fg=DARK_FG, insertbackground=DARK_FG, relief="flat")
    find_entry.pack(pady=5)
    tk.Label(dlg, text="Replace with:", fg=DARK_FG, bg=DARK_BG, font=("Segoe UI", 10)).pack()
    repl_entry = tk.Entry(dlg, width=60, font=("Segoe UI", 11), bg=DARK_ENTRY_BG, fg=DARK_FG, insertbackground=DARK_FG, relief="flat")
    repl_entry.pack(pady=5)
    cs_var = tk.BooleanVar(value=False)
    tk.Checkbutton(dlg, text="Case Sensitive", variable=cs_var, bg=DARK_BG, fg=DARK_FG, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10)).pack(pady=5)
    def do_replace():
        f = find_entry.get()
        r = repl_entry.get()
        if not f:
            return
        datas = get_all_full_data()
        new_datas = []
        if cs_var.get():
            for d in datas:
                new_datas.append({**d, 'content': d['content'].replace(f, r)})
        else:
            pattern = re.compile(re.escape(f), re.IGNORECASE)
            for d in datas:
                new_datas.append({**d, 'content': pattern.sub(r, d['content'])})
        rebuild_tree_from_data(new_datas)
        status_label.config(text="Replace complete")
        dlg.destroy()
    tk.Button(dlg, text="Replace All", command=do_replace, bg=ACCENT_BLUE, fg=DARK_FG, font=("Segoe UI", 10, "bold"), padx=15, pady=5).pack(pady=8)
    tk.Button(dlg, text="Close", command=dlg.destroy, bg=DARK_BUTTON_BG, fg=DARK_FG, font=("Segoe UI", 10), padx=15, pady=5).pack()
    dlg.update_idletasks()
    try:
        req_w = dlg.winfo_reqwidth()
        req_h = dlg.winfo_reqheight()
        dlg.minsize(req_w, req_h)
        dlg.resizable(False, False)
        x = root.winfo_rootx() + (root.winfo_width() - req_w) // 2
        y = root.winfo_rooty() + (root.winfo_height() - req_h) // 2
        dlg.geometry(f"{req_w}x{req_h}+{x}+{y}")
    except Exception:
        pass
    find_entry.focus_set()

def remove_urls(text):
    text = re.sub(r'https?://[^\s]+', '', text)
    text = re.sub(r'www\.[^\s]+', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def clean_content_for_export(text, remove_urls_flag=False):
    cleaned = text
    if remove_urls_flag:
        cleaned = remove_urls(cleaned)
    return cleaned.strip()

def save_results():
    items = tree.get_children()
    if not items and last_parsed_query is None:
        messagebox.showinfo("Save Error", "No results to save.")
        return
    filename = f"search_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    output_file = filedialog.asksaveasfilename(initialdir=selected_directory, initialfile=filename, defaultextension=".txt", filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")])
    if not output_file:
        return
    try:
        with open(output_file, "w", encoding="utf-8") as f:
            if not export_content_only_var.get():
                f.write("="*80 + "\n")
                f.write("ENHANCED SEARCH RESULTS - WITH LOGICAL OPERATORS\n")
                f.write("="*80 + "\n")
                f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"Directory: {selected_directory}\n")
                f.write(f"Query: {keyword_entry.get()}\n")
                f.write("="*80 + "\n\n")
            if items:
                for item in items:
                    if export_content_only_var.get():
                        if item in tree_items_data:
                            clean_content = clean_content_for_export(tree_items_data[item]['content'])
                            if clean_content:
                                f.write(clean_content + "\n")
                    else:
                        values = tree.item(item, "values")
                        clean_values = list(values)
                        f.write("\t".join(str(v) for v in clean_values) + "\n")
            elif last_parsed_query is not None and last_selected_file_list:
                for file_path in last_selected_file_list:
                    for res in search_file_with_logical_operators(file_path, last_parsed_query, last_combined_exclude, last_search_options):
                        ln, fp, content, qt = res
                        if ln is None:
                            continue
                        if export_content_only_var.get():
                            clean_content = clean_content_for_export(content)
                            if clean_content:
                                f.write(clean_content + "\n")
                        else:
                            row = []
                            if show_number_var.get():
                                row.append(str(ln))
                            if show_line_var.get():
                                row.append(str(ln))
                            if show_file_var.get():
                                row.append(os.path.basename(fp))
                            row.append(content)
                            f.write("\t".join(row) + "\n")
            if not export_content_only_var.get():
                f.write("\n" + "="*80 + "\n")
                f.write("End of Results\n")
        messagebox.showinfo("Saved", f"Results saved to:\n{output_file}")
    except Exception as e:
        messagebox.showerror("Save Error", f"Error saving: {e}")

def save_results_quick():
    items = tree.get_children()
    if not items and last_parsed_query is None:
        messagebox.showinfo("Save Error", "No results to save.")
        return
    output_file = os.path.join(selected_directory, "refined_results.txt")
    try:
        with open(output_file, "w", encoding="utf-8") as f:
            if not export_content_only_var.get():
                f.write(f"Enhanced Search Results - {datetime.now()}\n")
                f.write(f"Query: {keyword_entry.get()}\n")
                f.write(f"Total: {len(items)} results\n\n")
            if items:
                for item in items:
                    if export_content_only_var.get():
                        if item in tree_items_data:
                            clean_content = clean_content_for_export(tree_items_data[item]['content'])
                            if clean_content:
                                f.write(clean_content + "\n")
                    else:
                        values = tree.item(item, "values")
                        clean_values = list(values)
                        f.write("\t".join(str(v) for v in clean_values) + "\n")
            elif last_parsed_query is not None and last_selected_file_list:
                for file_path in last_selected_file_list:
                    for res in search_file_with_logical_operators(file_path, last_parsed_query, last_combined_exclude, last_search_options):
                        ln, fp, content, qt = res
                        if ln is None:
                            continue
                        if export_content_only_var.get():
                            clean_content = clean_content_for_export(content)
                            if clean_content:
                                f.write(clean_content + "\n")
                        else:
                            row = []
                            if show_number_var.get():
                                row.append(str(ln))
                            if show_line_var.get():
                                row.append(str(ln))
                            if show_file_var.get():
                                row.append(os.path.basename(fp))
                            row.append(content)
                            f.write("\t".join(row) + "\n")
        messagebox.showinfo("Quick Save", f"Saved to refined_results.txt")
    except Exception as e:
        messagebox.showerror("Error", f"Save failed: {e}")

def show_query_help():
    help_text = """QUERY SYNTAX HELP (SIEM-style)

Basics:
• Single word: error → lines containing "error"
• Comma list: error, warning → error OR warning

Operators (precedence: NOT > AND > OR):
• A AND B → both A and B appear in the same line
• A OR B → either A or B appear
• NOT A → A does not appear

LIKE:
• A LIKE B → same as A AND B (both A and B appear)

Notes:
• Whole Word Only uses word boundaries for each keyword
• Parentheses are not supported and are ignored
• Case Sensitive toggles exact-case matching

Examples:
• error AND login
• error OR warning
• success AND NOT failed
• user LIKE admin (equivalent to user AND admin)
• domain AND NOT .net
"""
    help_window = tk.Toplevel(root)
    help_window.title("Query Syntax Help")
    help_window.geometry("600x700")
    help_window.configure(bg=DARK_BG)
    text_frame = tk.Frame(help_window, bg=DARK_BG)
    text_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)
    text_widget = tk.Text(text_frame, wrap=tk.WORD, bg=DARK_ENTRY_BG, fg=DARK_FG, font=("Consolas", 11), padx=10, pady=10)
    scrollbar = ttk.Scrollbar(text_frame, orient=tk.VERTICAL, command=text_widget.yview)
    text_widget.configure(yscrollcommand=scrollbar.set)
    text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    text_widget.insert(tk.END, help_text)
    text_widget.config(state=tk.DISABLED)
    tk.Button(help_window, text="Close", command=help_window.destroy, bg=DARK_BUTTON_BG, fg=DARK_FG, font=("Segoe UI", 10), padx=20, pady=5).pack(pady=10)

if __name__ == "__main__":
    root = tk.Tk()
    root.title("Enhanced Search Tool")
    root.geometry("1700x1000")
    root.configure(bg=DARK_BG)
    tree_items_data = {}
    result_counter = 0
    style = ttk.Style()
    style.theme_use('clam')
    style.configure("Dark.Treeview", background=DARK_ENTRY_BG, foreground=DARK_FG, fieldbackground=DARK_ENTRY_BG, font=("Consolas", 10))
    style.configure("Dark.Treeview.Heading", background=DARK_BUTTON_BG, foreground=DARK_FG, font=("Segoe UI", 11, "bold"))
    style.map("Dark.Treeview", background=[('selected', ACCENT_BLUE)], foreground=[('selected', 'white')])
    style.configure("Dark.Horizontal.TProgressbar", background=ACCENT_BLUE, troughcolor=DARK_ENTRY_BG)
    dir_frame = tk.Frame(root, bg=DARK_BG)
    dir_frame.grid(row=0, column=0, columnspan=3, padx=15, pady=10, sticky="ew")
    directory_label = tk.Label(dir_frame, text=f"Directory: {selected_directory}", font=("Segoe UI", 12), fg=ACCENT_BLUE, bg=DARK_BG)
    directory_label.pack(side=tk.LEFT)
    tk.Button(dir_frame, text="Change Directory", command=change_directory, bg=DARK_BUTTON_BG, fg=DARK_FG, font=("Segoe UI", 10), activebackground=DARK_BUTTON_HOVER, relief="flat", padx=15, pady=5).pack(side=tk.LEFT, padx=15)
    tk.Button(dir_frame, text="📁 Select Files", command=show_file_selector, bg=ACCENT_GREEN, fg=DARK_FG, font=("Segoe UI", 10, "bold"), activebackground=DARK_BUTTON_HOVER, relief="flat", padx=15, pady=5).pack(side=tk.LEFT, padx=5)
    file_count_label = tk.Label(dir_frame, text="", font=("Segoe UI", 10), fg=ACCENT_GREEN, bg=DARK_BG)
    file_count_label.pack(side=tk.RIGHT)
    input_frame = tk.Frame(root, bg=DARK_BG)
    input_frame.grid(row=1, column=0, columnspan=3, padx=15, pady=10, sticky="ew")
    query_frame = tk.Frame(input_frame, bg=DARK_BG)
    query_frame.grid(row=0, column=0, columnspan=3, pady=8, sticky="ew")
    tk.Label(query_frame, text="Search Query:", font=("Segoe UI", 12, "bold"), fg=DARK_FG, bg=DARK_BG).pack(side=tk.LEFT, padx=5)
    tk.Button(query_frame, text="❓ Syntax Help", command=show_query_help, bg=ACCENT_ORANGE, fg=DARK_FG, font=("Segoe UI", 9), activebackground=DARK_BUTTON_HOVER, relief="flat", padx=10, pady=2).pack(side=tk.LEFT, padx=10)
    tk.Label(query_frame, text="Supports: AND, OR, NOT, LIKE operators", font=("Segoe UI", 9), fg=ACCENT_GREEN, bg=DARK_BG).pack(side=tk.LEFT, padx=15)
    keyword_entry = tk.Entry(input_frame, width=80, font=("Segoe UI", 11), bg=DARK_ENTRY_BG, fg=DARK_FG, insertbackground=DARK_FG, relief="flat", bd=5)
    keyword_entry.grid(row=1, column=0, columnspan=2, padx=5, pady=8, sticky="ew")
    keyword_entry.bind("<Return>", lambda e: refine_lines())
    include_hint = tk.Label(input_frame, text="Examples: error AND login | warning OR error | user LIKE admin (LIKE = AND)", font=("Segoe UI", 10), fg="#aaa", bg=DARK_BG)
    include_hint.grid(row=2, column=0, columnspan=3, padx=5, sticky="w")
    tk.Label(input_frame, text="Exclude Keywords:", font=("Segoe UI", 12), fg=DARK_FG, bg=DARK_BG).grid(row=3, column=0, padx=5, pady=8, sticky="w")
    exclude_entry = tk.Entry(input_frame, width=70, font=("Segoe UI", 11), bg=DARK_ENTRY_BG, fg=DARK_FG, insertbackground=DARK_FG, relief="flat", bd=5)
    exclude_entry.grid(row=3, column=1, padx=10, pady=8, sticky="ew")
    tk.Button(input_frame, text="Load Exclude File", command=load_excluded_file, bg=DARK_BUTTON_BG, fg=DARK_FG, font=("Segoe UI", 10), activebackground=DARK_BUTTON_HOVER, relief="flat", padx=15, pady=5).grid(row=3, column=2, padx=10)
    exclude_hint = tk.Label(input_frame, text="Exclude examples: .net, admin, test (comma-separated)", font=("Segoe UI", 10), fg="#aaa", bg=DARK_BG)
    exclude_hint.grid(row=4, column=0, columnspan=3, padx=5, sticky="w")
    settings_panel = tk.Frame(input_frame, bg=DARK_BG)
    settings_panel.grid(row=5, column=0, columnspan=3, pady=8, sticky="ew")
    # Row A: Max results
    rowA = tk.Frame(settings_panel, bg=DARK_BG)
    rowA.pack(fill=tk.X)
    tk.Label(rowA, text="Max Results:", font=("Segoe UI", 12), fg=DARK_FG, bg=DARK_BG).pack(side=tk.LEFT, padx=5)
    result_limit_entry = tk.Entry(rowA, width=10, font=("Segoe UI", 11), bg=DARK_ENTRY_BG, fg=DARK_FG, insertbackground=DARK_FG, relief="flat", bd=5)
    result_limit_entry.pack(side=tk.LEFT, padx=5)
    result_limit_entry.insert(0, str(default_max_results))
    tk.Label(rowA, text="🔴 LIVE results", font=("Segoe UI", 10, "bold"), fg="#ff5555", bg=DARK_BG).pack(side=tk.LEFT, padx=20)
    # Row B: Options
    rowB = tk.Frame(settings_panel, bg=DARK_BG)
    rowB.pack(fill=tk.X, pady=4)
    tk.Label(rowB, text="Options:", font=("Segoe UI", 12, "bold"), fg=ACCENT_YELLOW, bg=DARK_BG).pack(side=tk.LEFT, padx=5)
    case_var = tk.BooleanVar(value=False)
    whole_word_var = tk.BooleanVar(value=False)
    fast_mode_var = tk.BooleanVar(value=False)
    tk.Checkbutton(rowB, text="Case Sensitive", variable=case_var, bg=DARK_BG, fg=DARK_FG, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=10)
    tk.Checkbutton(rowB, text="Whole Word Only", variable=whole_word_var, bg=DARK_BG, fg=DARK_FG, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=10)
    tk.Checkbutton(rowB, text="Fast Mode", variable=fast_mode_var, bg=DARK_BG, fg=ACCENT_GREEN, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT, padx=10)
    # Row C: Display & Export
    rowC = tk.Frame(settings_panel, bg=DARK_BG)
    rowC.pack(fill=tk.X, pady=4)
    tk.Label(rowC, text="Display:", font=("Segoe UI", 12, "bold"), fg=ACCENT_YELLOW, bg=DARK_BG).pack(side=tk.LEFT, padx=5)
    show_number_var = tk.BooleanVar(value=False)
    show_line_var = tk.BooleanVar(value=False)
    show_file_var = tk.BooleanVar(value=False)
    tk.Checkbutton(rowC, text="Show Number", variable=show_number_var, command=update_tree_columns, bg=DARK_BG, fg=DARK_FG, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=10)
    tk.Checkbutton(rowC, text="Show Line", variable=show_line_var, command=update_tree_columns, bg=DARK_BG, fg=DARK_FG, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=10)
    tk.Checkbutton(rowC, text="Show File", variable=show_file_var, command=update_tree_columns, bg=DARK_BG, fg=DARK_FG, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=10)
    tk.Label(rowC, text="Export:", font=("Segoe UI", 10), fg=DARK_FG, bg=DARK_BG).pack(side=tk.LEFT, padx=(20, 5))
    export_content_only_var = tk.BooleanVar(value=True)
    tk.Checkbutton(rowC, text="Content Only", variable=export_content_only_var, bg=DARK_BG, fg=ACCENT_GREEN, selectcolor=DARK_ENTRY_BG, font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT, padx=5)
    excluded_keywords_label = tk.Label(input_frame, text="No exclusions loaded", font=("Segoe UI", 9), fg="#888", bg=DARK_BG)
    excluded_keywords_label.grid(row=7, column=0, columnspan=2, padx=5, pady=5, sticky="w")
    def create_button(parent, text, command, bg_color, width=15):
        btn = tk.Button(parent, text=text, command=command, bg=bg_color, fg=DARK_FG, font=("Segoe UI", 10, "bold"), activebackground=DARK_BUTTON_HOVER, relief="flat", bd=2, padx=20, pady=8, width=width, cursor="hand2", highlightthickness=1, highlightbackground=_adjust_color(bg_color, -30))
        hover_bg = _adjust_color(bg_color, 20)
        press_bg = _adjust_color(bg_color, -15)
        def on_enter(e):
            btn.config(relief="raised", bg=hover_bg)
        def on_leave(e):
            btn.config(relief="flat", bg=bg_color)
        def on_press(e):
            btn.config(relief="sunken", bg=press_bg)
        def on_release(e):
            btn.config(relief="raised", bg=hover_bg)
        btn.bind("<Enter>", on_enter)
        btn.bind("<Leave>", on_leave)
        btn.bind("<ButtonPress-1>", on_press)
        btn.bind("<ButtonRelease-1>", on_release)
        return btn
    tools_frame = tk.Frame(input_frame, bg=DARK_BG)
    tools_frame.grid(row=8, column=0, columnspan=3, pady=8, sticky="w")
    tk.Label(tools_frame, text="Tools:", font=("Segoe UI", 12, "bold"), fg=ACCENT_YELLOW, bg=DARK_BG).pack(side=tk.LEFT, padx=5)
    create_button(tools_frame, "🔡 Sort A–Z", sort_results_az, ACCENT_BLUE, width=12).pack(side=tk.LEFT, padx=10)
    create_button(tools_frame, "🔁 Replace", show_replace_dialog, ACCENT_ORANGE, width=10).pack(side=tk.LEFT, padx=10)
    create_button(tools_frame, "🧹 Remove Duplicates", remove_duplicates, ACCENT_GREEN, width=18).pack(side=tk.LEFT, padx=10)
    input_frame.grid_columnconfigure(1, weight=1)
    button_frame = tk.Frame(root, bg=DARK_BG)
    button_frame.grid(row=2, column=0, columnspan=3, pady=15)
    
    search_button = create_button(button_frame, "🔍 Search", refine_lines, ACCENT_BLUE, width=18)
    search_button.grid(row=0, column=0, padx=8)
    stop_button = create_button(button_frame, "⏹️ Stop", stop_search_func, ACCENT_ORANGE)
    stop_button.grid(row=0, column=1, padx=8)
    stop_button.config(state=tk.DISABLED)
    save_button = create_button(button_frame, "💾 Save As", save_results, ACCENT_GREEN)
    save_button.grid(row=0, column=2, padx=8)
    quick_save_button = create_button(button_frame, "💾 Quick Save", save_results_quick, ACCENT_GREEN, width=12)
    quick_save_button.grid(row=0, column=3, padx=8)
    copy_selected_button = create_button(button_frame, "📋 Copy Selected", copy_selected_result, ACCENT_YELLOW, width=12)
    copy_selected_button.grid(row=0, column=4, padx=8)
    copy_all_button = create_button(button_frame, "📋 Copy All", copy_all_results, ACCENT_YELLOW, width=10)
    copy_all_button.grid(row=0, column=5, padx=8)
    clear_button = create_button(button_frame, "🗑️ Clear", clear_results, ACCENT_RED, width=10)
    clear_button.grid(row=0, column=6, padx=8)
    progress_frame = tk.Frame(root, bg=DARK_BG)
    progress_frame.grid(row=3, column=0, columnspan=3, padx=15, pady=10, sticky="ew")
    progress_frame.grid_columnconfigure(0, weight=1)
    progress_frame.grid_columnconfigure(1, weight=1)
    progress_frame.grid_columnconfigure(2, weight=1)
    progress_var = tk.DoubleVar()
    progress_bar = ttk.Progressbar(progress_frame, variable=progress_var, maximum=100, length=700, style="Dark.Horizontal.TProgressbar")
    progress_bar.grid(row=0, column=0, columnspan=3, pady=5)
    labels_container = tk.Frame(progress_frame, bg=DARK_BG)
    labels_container.grid(row=1, column=0, columnspan=3)
    progress_label = tk.Label(labels_container, text="Ready", font=("Segoe UI", 11), fg=ACCENT_BLUE, bg=DARK_BG)
    progress_label.pack(side=tk.LEFT, padx=10)
    status_label = tk.Label(labels_container, text="Ready", font=("Segoe UI", 11), fg=ACCENT_GREEN, bg=DARK_BG)
    status_label.pack(side=tk.LEFT, padx=10)
    tree_frame = tk.Frame(root, bg=DARK_BG)
    tree_frame.grid(row=4, column=0, columnspan=3, padx=15, pady=10, sticky="nsew")
    tree = ttk.Treeview(tree_frame, columns=("Content",), show="headings", style="Dark.Treeview", selectmode="extended")
    tree.heading("Content", text="Content")
    tree.column("Content", width=1500, anchor="w", minwidth=300)
    tree.tag_configure("oddrow", background="#353535")
    tree.tag_configure("evenrow", background=DARK_ENTRY_BG)
    scrollbar_y = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
    scrollbar_y.pack(side=tk.RIGHT, fill=tk.Y)
    tree.configure(yscrollcommand=scrollbar_y.set)
    scrollbar_x = ttk.Scrollbar(tree_frame, orient=tk.HORIZONTAL, command=tree.xview)
    scrollbar_x.pack(side=tk.BOTTOM, fill=tk.X)
    tree.configure(xscrollcommand=scrollbar_x.set)
    tree.pack(fill=tk.BOTH, expand=True)
    tree.bind("<Double-1>", lambda event: copy_selected_result())
    summary_frame = tk.Frame(root, bg=DARK_BG)
    summary_frame.grid(row=5, column=0, columnspan=3, pady=10, sticky="ew")
    total_label = tk.Label(summary_frame, text="Total Results: 0", font=("Segoe UI", 12, "bold"), fg=ACCENT_BLUE, bg=DARK_BG)
    total_label.pack(side=tk.LEFT, padx=15)
    live_indicator = tk.Label(summary_frame, text="⚪ Ready", font=("Segoe UI", 10, "bold"), fg="#888", bg=DARK_BG)
    live_indicator.pack(side=tk.RIGHT, padx=15)
    def update_live_indicator():
        if searching:
            current = live_indicator.cget("text")
            if "🔴" in current:
                live_indicator.config(text="⚪ SEARCH", fg=ACCENT_RED)
            else:
                live_indicator.config(text="🔴 SEARCH", fg=ACCENT_RED)
            root.after(500, update_live_indicator)
        else:
            live_indicator.config(text="⚪ Ready", fg="#888")
    root.grid_rowconfigure(4, weight=1)
    root.grid_columnconfigure(1, weight=1)
    update_file_count_display()
    update_tree_columns()
    root.after(1000, update_live_indicator)
    def on_ctrl_c(event):
        w = root.focus_get()
        if isinstance(w, tk.Entry) or isinstance(w, tk.Text):
            return None
        copy_selected_result()
        return "break"
    root.bind("<Control-f>", lambda e: keyword_entry.focus())
    root.bind("<Control-r>", lambda e: refine_lines())
    root.bind("<Control-c>", on_ctrl_c)
    root.bind("<Control-s>", lambda e: save_results())
    root.bind("<Control-Shift-S>", lambda e: save_results_quick())
    root.bind("<Control-h>", lambda e: show_replace_dialog())
    root.bind("<Control-d>", lambda e: remove_duplicates())
    root.bind("<Escape>", lambda e: clear_results())
    root.bind("<F1>", lambda e: show_query_help())
    root.mainloop()
