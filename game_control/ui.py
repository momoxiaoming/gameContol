from __future__ import annotations

import os
import queue
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any

from .config_store import ConfigStore
from .faker_input_backend import FakerInputBackend
from .keys import capture_key_expression, capture_modifier_name, parse_key_combination
from .models import KeyAction, RunOptions
from .runner import Progress, SequenceRunner
from .win32_backend import Win32Backend, WindowInfo, is_process_elevated


class GameControlApp:
    BG = "#F3F5F7"
    SURFACE = "#FFFFFF"
    TEXT = "#17212B"
    MUTED = "#66727F"
    BORDER = "#D9DEE4"
    ACCENT = "#147D64"
    ACCENT_ACTIVE = "#0F6551"
    DANGER = "#C13C3C"
    INPUT_MODES = {
        "窗口消息（启动时聚焦）": "background",
        "前台兼容（激活目标窗口）": "foreground",
        "虚拟 HID（需 FakerInput 驱动）": "fakerinput",
    }

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.backend = Win32Backend()
        self.faker_input = FakerInputBackend()
        self.store = ConfigStore()
        self.runner = SequenceRunner(self.backend.post_combination, self.backend.is_window)
        self.events: queue.SimpleQueue[tuple[str, Any]] = queue.SimpleQueue()
        self.actions: list[KeyAction] = []
        self.windows_by_label: dict[str, WindowInfo] = {}
        self.target: WindowInfo | None = None
        self.capture_seconds = 0
        self.capturing_key = False
        self.held_capture_modifiers: set[str] = set()
        self.previous_key_text = ""
        self.pending_action_values: tuple[int, int] | None = None
        self.key_press_binding: str | None = None
        self.key_release_binding: str | None = None
        self.drag_item: str | None = None
        self.drag_from: int | None = None
        self.stop_requested = False
        self.run_is_finite = False
        self.running_mode: str | None = None
        self.mutable_widgets: list[tk.Widget] = []

        self._configure_root()
        self._configure_styles()
        self._build_ui()
        self._load_config()
        self._refresh_windows()
        self.root.after(80, self._poll_events)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_root(self) -> None:
        self.root.title("定向按键控制器")
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        window_width = min(1120, max(980, screen_width - 80))
        window_height = min(880, max(760, screen_height - 100))
        window_height = min(window_height, screen_height - 40)
        self.root.geometry(f"{window_width}x{window_height}")
        self.root.minsize(min(980, screen_width - 40), min(760, screen_height - 40))
        self.root.update_idletasks()
        x = max(0, (screen_width - window_width) // 2)
        y = max(0, (screen_height - window_height) // 2)
        self.root.geometry(f"{window_width}x{window_height}+{x}+{y}")
        self.root.configure(bg=self.BG)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("App.TFrame", background=self.BG)
        style.configure("Surface.TFrame", background=self.SURFACE)
        style.configure("Title.TLabel", background=self.BG, foreground=self.TEXT, font=("Microsoft YaHei UI", 18, "bold"))
        style.configure("Subtitle.TLabel", background=self.BG, foreground=self.MUTED, font=("Microsoft YaHei UI", 9))
        style.configure("Section.TLabel", background=self.SURFACE, foreground=self.TEXT, font=("Microsoft YaHei UI", 11, "bold"))
        style.configure("Body.TLabel", background=self.SURFACE, foreground=self.TEXT, font=("Microsoft YaHei UI", 9))
        style.configure("Muted.TLabel", background=self.SURFACE, foreground=self.MUTED, font=("Microsoft YaHei UI", 8))
        style.configure("Status.TLabel", background=self.BG, foreground=self.MUTED, font=("Microsoft YaHei UI", 9))
        style.configure("TButton", font=("Microsoft YaHei UI", 9), padding=(12, 7), borderwidth=1)
        style.configure("Accent.TButton", background=self.ACCENT, foreground="#FFFFFF", bordercolor=self.ACCENT, font=("Microsoft YaHei UI", 9, "bold"))
        style.map("Accent.TButton", background=[("active", self.ACCENT_ACTIVE), ("disabled", "#9BBEB5")])
        style.configure("Danger.TButton", foreground=self.DANGER)
        style.configure("Treeview", rowheight=34, font=("Microsoft YaHei UI", 9), background=self.SURFACE, fieldbackground=self.SURFACE, bordercolor=self.BORDER)
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"), padding=(8, 8), background="#E9EDF0", foreground=self.TEXT)
        style.map("Treeview", background=[("selected", "#DCEFE9")], foreground=[("selected", self.TEXT)])
        style.configure("TEntry", padding=7, fieldbackground="#FFFFFF")
        style.configure("TCombobox", padding=6)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, style="App.TFrame", padding=(24, 20, 24, 16))
        outer.pack(fill="both", expand=True)

        heading = ttk.Frame(outer, style="App.TFrame")
        heading.pack(fill="x", pady=(0, 14))
        ttk.Label(heading, text="定向按键控制器", style="Title.TLabel").pack(anchor="w")
        ttk.Label(heading, text="按顺序向指定 Windows 窗口发送按键消息", style="Subtitle.TLabel").pack(anchor="w", pady=(3, 0))

        self._build_target_panel(outer)
        self._build_sequence_panel(outer)
        self._build_run_panel(outer)

        status = ttk.Frame(outer, style="App.TFrame")
        status.pack(fill="x", pady=(10, 0))
        self.status_var = tk.StringVar(value="就绪")
        self.counter_var = tk.StringVar(value="已发送 0 次")
        ttk.Label(status, textvariable=self.status_var, style="Status.TLabel").pack(side="left")
        ttk.Label(status, textvariable=self.counter_var, style="Status.TLabel").pack(side="right")

    def _surface(self, parent: tk.Widget, padding: tuple[int, int, int, int] = (16, 14, 16, 14)) -> ttk.Frame:
        return ttk.Frame(parent, style="Surface.TFrame", padding=padding, relief="solid", borderwidth=1)

    def _build_target_panel(self, parent: ttk.Frame) -> None:
        panel = self._surface(parent)
        panel.pack(fill="x", pady=(0, 12))
        ttk.Label(panel, text="1  选择目标窗口", style="Section.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 10))

        self.window_var = tk.StringVar()
        self.window_combo = ttk.Combobox(panel, textvariable=self.window_var, state="readonly", font=("Microsoft YaHei UI", 9))
        self.window_combo.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.window_combo.bind("<<ComboboxSelected>>", self._on_window_selected)
        refresh_button = ttk.Button(panel, text="刷新列表", command=self._refresh_windows)
        refresh_button.grid(row=1, column=1, padx=(0, 8))
        self.capture_button = ttk.Button(panel, text="3 秒后捕获鼠标下窗口", command=self._begin_capture)
        self.capture_button.grid(row=1, column=2)
        panel.columnconfigure(0, weight=1)

        self.target_detail_var = tk.StringVar(value="尚未选择目标窗口")
        ttk.Label(panel, textvariable=self.target_detail_var, style="Muted.TLabel").grid(row=2, column=0, columnspan=4, sticky="w", pady=(9, 0))
        self.mutable_widgets.extend([self.window_combo, refresh_button, self.capture_button])

    def _build_sequence_panel(self, parent: ttk.Frame) -> None:
        panel = self._surface(parent, (16, 14, 16, 16))
        panel.pack(fill="both", expand=True, pady=(0, 12))
        title_row = ttk.Frame(panel, style="Surface.TFrame")
        title_row.pack(fill="x", pady=(0, 10))
        ttk.Label(title_row, text="2  配置按键序列", style="Section.TLabel").pack(side="left")
        ttk.Label(title_row, text="支持 A、F5、CTRL+1、SHIFT+SPACE 等", style="Muted.TLabel").pack(side="right")

        table_row = ttk.Frame(panel, style="Surface.TFrame")
        table_row.pack(fill="both", expand=True)
        columns = ("order", "key", "interval", "count")
        self.tree = ttk.Treeview(table_row, columns=columns, show="headings", selectmode="browse", height=7)
        self.tree.heading("order", text="顺序")
        self.tree.heading("key", text="键位 / 组合键")
        self.tree.heading("interval", text="按键间隔")
        self.tree.heading("count", text="按键次数")
        self.tree.column("order", width=70, minwidth=60, anchor="center", stretch=False)
        self.tree.column("key", width=280, minwidth=150, anchor="w")
        self.tree.column("interval", width=170, minwidth=120, anchor="center")
        self.tree.column("count", width=140, minwidth=100, anchor="center")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._load_selected_action)
        self.tree.bind("<Double-1>", self._load_selected_action)
        self.tree.bind("<ButtonPress-1>", self._on_tree_drag_start)
        self.tree.bind("<B1-Motion>", self._on_tree_drag_motion)
        self.tree.bind("<ButtonRelease-1>", self._on_tree_drag_end)
        scrollbar = ttk.Scrollbar(table_row, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)

        editor = ttk.Frame(panel, style="Surface.TFrame")
        editor.pack(fill="x", pady=(12, 0))
        self.key_var = tk.StringVar()
        self.interval_var = tk.StringVar(value="500")
        self.count_var = tk.StringVar(value="1")
        self._labeled_entry(editor, "键位（点击添加后采集）", self.key_var, 0, 0, 20)
        self._labeled_entry(editor, "间隔（毫秒）", self.interval_var, 0, 1, 13)
        self._labeled_entry(editor, "次数（-1 = 无限）", self.count_var, 0, 2, 9)

        self.capture_mode_var = tk.StringVar(value="single")
        mode_frame = ttk.Frame(editor, style="Surface.TFrame")
        mode_frame.grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(mode_frame, text="采集类型", style="Muted.TLabel").pack(side="left", padx=(0, 10))
        single_radio = ttk.Radiobutton(mode_frame, text="单键", value="single", variable=self.capture_mode_var)
        single_radio.pack(side="left", padx=(0, 14))
        combo_radio = ttk.Radiobutton(mode_frame, text="组合键", value="combo", variable=self.capture_mode_var)
        combo_radio.pack(side="left")

        actions = ttk.Frame(editor, style="Surface.TFrame")
        actions.grid(row=0, column=3, rowspan=3, sticky="se", padx=(12, 0))
        self.add_button = ttk.Button(actions, text="添加", width=10, style="Accent.TButton", command=self._toggle_add_capture)
        self.add_button.pack(side="left", padx=(0, 6))
        self.update_button = ttk.Button(actions, text="更新", command=self._update_action)
        self.update_button.pack(side="left", padx=(0, 6))
        self.delete_button = ttk.Button(actions, text="删除", style="Danger.TButton", command=self._delete_action)
        self.delete_button.pack(side="left", padx=(0, 6))
        self.up_button = ttk.Button(actions, text="上移", command=lambda: self._move_action(-1))
        self.up_button.pack(side="left", padx=(0, 6))
        self.down_button = ttk.Button(actions, text="下移", command=lambda: self._move_action(1))
        self.down_button.pack(side="left")
        editor.columnconfigure(0, weight=1)
        editor.columnconfigure(1, weight=1)
        editor.columnconfigure(2, weight=1)
        self.mutable_widgets.extend([
            self.tree,
            single_radio,
            combo_radio,
            self.add_button,
            self.update_button,
            self.delete_button,
            self.up_button,
            self.down_button,
        ])

    def _labeled_entry(self, parent: ttk.Frame, label: str, variable: tk.StringVar, row: int, column: int, width: int) -> None:
        ttk.Label(parent, text=label, style="Muted.TLabel").grid(row=row, column=column, sticky="w", padx=(0, 8))
        entry = ttk.Entry(parent, textvariable=variable, width=width)
        entry.grid(row=row + 1, column=column, sticky="ew", padx=(0, 8), pady=(4, 0))
        self.mutable_widgets.append(entry)

    def _build_run_panel(self, parent: ttk.Frame) -> None:
        panel = self._surface(parent)
        panel.pack(fill="x")
        ttk.Label(panel, text="3  运行设置", style="Section.TLabel").grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 10))

        self.rounds_var = tk.StringVar(value="1")
        self.round_interval_var = tk.StringVar(value="1000")
        ttk.Label(panel, text="序列轮数（-1 = 持续）", style="Muted.TLabel").grid(row=1, column=0, sticky="w")
        rounds_entry = ttk.Entry(panel, textvariable=self.rounds_var, width=14)
        rounds_entry.grid(row=2, column=0, sticky="w", padx=(0, 14), pady=(4, 0))
        ttk.Label(panel, text="轮次间隔（毫秒）", style="Muted.TLabel").grid(row=1, column=1, sticky="w")
        round_interval_entry = ttk.Entry(panel, textvariable=self.round_interval_var, width=14)
        round_interval_entry.grid(row=2, column=1, sticky="w", pady=(4, 0))
        ttk.Label(panel, text="发送模式", style="Muted.TLabel").grid(row=1, column=2, sticky="w", padx=(14, 0))
        self.input_mode_var = tk.StringVar(value=next(iter(self.INPUT_MODES)))
        self.mode_combo = ttk.Combobox(
            panel,
            textvariable=self.input_mode_var,
            values=list(self.INPUT_MODES),
            state="readonly",
            width=25,
        )
        self.mode_combo.grid(row=2, column=2, sticky="w", padx=(14, 0), pady=(4, 0))
        self.hid_status_button = ttk.Button(panel, text="检测虚拟 HID", command=self._check_faker_input)
        self.hid_status_button.grid(row=2, column=3, sticky="w", padx=(10, 0), pady=(4, 0))

        controls = ttk.Frame(panel, style="Surface.TFrame")
        controls.grid(row=1, column=5, rowspan=2, sticky="e")
        self.start_button = ttk.Button(controls, text="开始执行", style="Accent.TButton", command=self._start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(controls, text="停止", style="Danger.TButton", command=self._stop, state="disabled")
        self.stop_button.pack(side="left")
        panel.columnconfigure(4, weight=1)
        self.mutable_widgets.extend([rounds_entry, round_interval_entry, self.mode_combo, self.hid_status_button])

    def _check_faker_input(self) -> None:
        try:
            self.faker_input.connect()
            messagebox.showinfo(
                "虚拟 HID 检测",
                "已检测到 FakerInput 虚拟键盘驱动，可以使用虚拟 HID 模式。",
                parent=self.root,
            )
        except RuntimeError as exc:
            messagebox.showwarning("虚拟 HID 不可用", str(exc), parent=self.root)
        finally:
            self.faker_input.disconnect()

    def _refresh_windows(self) -> None:
        try:
            windows = self.backend.list_windows()
        except Exception as exc:
            messagebox.showerror("读取窗口失败", str(exc), parent=self.root)
            return
        self.windows_by_label = {window.label: window for window in windows}
        self.window_combo.configure(values=list(self.windows_by_label))
        if self.target and self.backend.is_window(self.target.hwnd):
            current = self.backend.get_window_info(self.target.hwnd)
            self._select_target(current)
        self.status_var.set(f"已发现 {len(windows)} 个可见窗口")

    def _on_window_selected(self, _event: tk.Event[Any] | None = None) -> None:
        window = self.windows_by_label.get(self.window_var.get())
        if window:
            self._select_target(window)

    def _select_target(self, window: WindowInfo) -> None:
        self.target = window
        self.window_var.set(window.label)
        self.target_detail_var.set(f"句柄 0x{window.hwnd:08X}   |   PID {window.process_id}   |   类名 {window.class_name}")
        self.status_var.set(f"已绑定：{window.title}")

    def _begin_capture(self) -> None:
        self.capture_seconds = 3
        self.capture_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self._capture_tick()

    def _capture_tick(self) -> None:
        if self.capture_seconds > 0:
            self.status_var.set(f"请把鼠标移到目标窗口，{self.capture_seconds} 秒后捕获…")
            self.capture_seconds -= 1
            self.root.after(1000, self._capture_tick)
            return
        try:
            window = self.backend.window_under_cursor()
            self.windows_by_label[window.label] = window
            self.window_combo.configure(values=list(self.windows_by_label))
            self._select_target(window)
        except Exception as exc:
            messagebox.showerror("捕获窗口失败", str(exc), parent=self.root)
        finally:
            self.capture_button.configure(state="normal")
            if not self.runner.running:
                self.start_button.configure(state="normal")

    def _read_action_values(self) -> tuple[int, int]:
        try:
            interval = int(self.interval_var.get().strip())
            count = int(self.count_var.get().strip())
        except ValueError as exc:
            raise ValueError("间隔和次数必须是整数") from exc
        if interval < 0:
            raise ValueError("按键间隔不能小于 0")
        if count == 0 or count < -1:
            raise ValueError("按键次数必须为 -1 或大于 0")
        return interval, count

    def _read_action_form(self) -> KeyAction:
        key = self.key_var.get().strip()
        combination = parse_key_combination(key)
        interval, count = self._read_action_values()
        return KeyAction(combination.display, interval, count)

    def _selected_index(self) -> int | None:
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def _toggle_add_capture(self) -> None:
        if self.capturing_key:
            self._end_key_capture(cancelled=True)
            return
        try:
            self.pending_action_values = self._read_action_values()
        except ValueError as exc:
            messagebox.showwarning("配置无效", str(exc), parent=self.root)
            return

        self.capturing_key = True
        self.held_capture_modifiers.clear()
        self.previous_key_text = self.key_var.get()
        self.key_var.set("等待按键…")
        self.add_button.configure(text="取消采集")
        capture_label = "一个普通键" if self.capture_mode_var.get() == "single" else "一个组合键（先按修饰键，再按主键）"
        self.status_var.set(f"请按下{capture_label}")
        self.key_press_binding = self.root.bind("<KeyPress>", self._on_capture_key_press, add="+")
        self.key_release_binding = self.root.bind("<KeyRelease>", self._on_capture_key_release, add="+")
        self.root.focus_force()

    def _on_capture_key_press(self, event: tk.Event[Any]) -> str:
        modifier = capture_modifier_name(event.keysym)
        if modifier:
            if self.capture_mode_var.get() == "single":
                interval, count = self.pending_action_values or (500, 1)
                self.actions.append(KeyAction(modifier, interval, count))
                self._end_key_capture(cancelled=False, captured_key=modifier)
                self._render_actions(select=len(self.actions) - 1)
                self.status_var.set(f"已采集并添加单键：{modifier}")
                return "break"
            self.held_capture_modifiers.add(modifier)
            held = "+".join(name for name in ("CTRL", "SHIFT", "ALT", "WIN") if name in self.held_capture_modifiers)
            self.key_var.set(f"{held}+…")
            self.status_var.set(f"已按下 {held}，请继续按主键")
            return "break"

        try:
            held_modifiers = self.held_capture_modifiers if self.capture_mode_var.get() == "combo" else set()
            state = event.state if self.capture_mode_var.get() == "combo" else 0
            expression = capture_key_expression(event.keysym, state, held_modifiers)
            combination = parse_key_combination(expression)
        except ValueError as exc:
            self.status_var.set(str(exc))
            return "break"

        if self.capture_mode_var.get() == "combo" and not combination.modifiers:
            self.status_var.set("组合键模式需要至少一个 Ctrl/Shift/Alt/Win 修饰键")
            return "break"

        interval, count = self.pending_action_values or (500, 1)
        self.actions.append(KeyAction(combination.display, interval, count))
        self._end_key_capture(cancelled=False, captured_key=combination.display)
        self._render_actions(select=len(self.actions) - 1)
        self.status_var.set(f"已采集并添加：{combination.display}")
        return "break"

    def _on_capture_key_release(self, event: tk.Event[Any]) -> str:
        modifier = capture_modifier_name(event.keysym)
        if modifier:
            self.held_capture_modifiers.discard(modifier)
        return "break"

    def _end_key_capture(self, cancelled: bool, captured_key: str | None = None) -> None:
        if not self.capturing_key:
            return
        self.capturing_key = False
        if self.key_press_binding:
            self.root.unbind("<KeyPress>", self.key_press_binding)
        if self.key_release_binding:
            self.root.unbind("<KeyRelease>", self.key_release_binding)
        self.key_press_binding = None
        self.key_release_binding = None
        self.add_button.configure(text="添加")
        self.held_capture_modifiers.clear()
        self.pending_action_values = None
        if cancelled:
            self.key_var.set(self.previous_key_text)
            self.status_var.set("已取消键位采集")
        else:
            self.key_var.set(captured_key or "")

    def _on_tree_drag_start(self, event: tk.Event[Any]) -> None:
        item = self.tree.identify_row(event.y)
        if not item:
            self.drag_item = None
            self.drag_from = None
            return
        self.drag_item = item
        self.drag_from = self.tree.index(item)
        self.tree.selection_set(item)
        self.tree.focus(item)
        self.tree.configure(cursor="fleur")

    def _on_tree_drag_motion(self, event: tk.Event[Any]) -> None:
        if self.drag_item is None or not self.tree.exists(self.drag_item):
            return
        item = self.tree.identify_row(event.y)
        children = self.tree.get_children("")
        if not children:
            return
        if not item:
            item = children[0] if event.y < 0 else children[-1]
        if item == self.drag_item:
            return
        self.tree.move(self.drag_item, "", self.tree.index(item))
        self.tree.selection_set(self.drag_item)
        self.tree.see(self.drag_item)
        self.status_var.set(f"拖动排序：第 {self.tree.index(self.drag_item) + 1} 项")

    def _on_tree_drag_end(self, _event: tk.Event[Any]) -> None:
        try:
            if self.drag_item is None or self.drag_from is None or not self.tree.exists(self.drag_item):
                return
            target_index = self.tree.index(self.drag_item)
            if target_index != self.drag_from:
                action = self.actions.pop(self.drag_from)
                self.actions.insert(target_index, action)
                self._render_actions(select=target_index)
                self.status_var.set("已更新按键顺序")
        finally:
            self.drag_item = None
            self.drag_from = None
            self.tree.configure(cursor="")

    def _update_action(self) -> None:
        index = self._selected_index()
        if index is None:
            messagebox.showinfo("更新键位", "请先选择要更新的行", parent=self.root)
            return
        try:
            self.actions[index] = self._read_action_form()
        except ValueError as exc:
            messagebox.showwarning("配置无效", str(exc), parent=self.root)
            return
        self._render_actions(select=index)
        self.status_var.set("已更新键位")

    def _delete_action(self) -> None:
        index = self._selected_index()
        if index is None:
            return
        del self.actions[index]
        next_index = min(index, len(self.actions) - 1) if self.actions else None
        self._render_actions(select=next_index)
        self.status_var.set("已删除键位")

    def _move_action(self, offset: int) -> None:
        index = self._selected_index()
        if index is None:
            return
        target = index + offset
        if not 0 <= target < len(self.actions):
            return
        self.actions[index], self.actions[target] = self.actions[target], self.actions[index]
        self._render_actions(select=target)

    def _load_selected_action(self, _event: tk.Event[Any] | None = None) -> None:
        index = self._selected_index()
        if index is None or index >= len(self.actions):
            return
        action = self.actions[index]
        self.key_var.set(action.key)
        self.interval_var.set(str(action.interval_ms))
        self.count_var.set(str(action.count))
        self.capture_mode_var.set("combo" if "+" in action.key else "single")

    def _render_actions(self, select: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for index, action in enumerate(self.actions):
            count_text = "无限 (-1)" if action.count == -1 else action.count
            self.tree.insert("", "end", iid=str(index), values=(index + 1, action.key, f"{action.interval_ms} ms", count_text))
        if select is not None and 0 <= select < len(self.actions):
            self.tree.selection_set(str(select))
            self.tree.focus(str(select))
            self.tree.see(str(select))

    def _read_options(self) -> RunOptions:
        try:
            rounds = int(self.rounds_var.get().strip())
            interval = int(self.round_interval_var.get().strip())
        except ValueError as exc:
            raise ValueError("序列轮数和轮次间隔必须是整数") from exc
        return RunOptions(rounds, interval)

    def _start(self) -> None:
        if self.capturing_key:
            self._end_key_capture(cancelled=True)
        if not self.target:
            messagebox.showwarning("未选择窗口", "请先选择或捕获目标窗口", parent=self.root)
            return
        mode: str | None = None
        try:
            options = self._read_options()
            if not self.actions:
                raise ValueError("请至少添加一个键位")
            mode = self.INPUT_MODES[self.input_mode_var.get()]
            if mode == "fakerinput":
                for action in self.actions:
                    self.faker_input.validate_combination(parse_key_combination(action.key))
                self.faker_input.connect()
                sender = self.faker_input.send_combination
            elif mode == "foreground":
                sender = self.backend.send_input_combination
            else:
                sender = self.backend.post_combination
            self.backend.focus_window(self.target.hwnd)
            self.runner = SequenceRunner(sender, self.backend.is_window)
            self.runner.start(
                self.target.hwnd,
                tuple(self.actions),
                options,
                on_progress=lambda progress: self.events.put(("progress", progress)),
                on_finished=lambda error: self.events.put(("finished", error)),
            )
            self.run_is_finite = options.rounds != -1 and all(action.count != -1 for action in self.actions)
            self.running_mode = mode
        except (ValueError, RuntimeError) as exc:
            if mode == "fakerinput":
                self.faker_input.disconnect()
            messagebox.showwarning("无法开始", str(exc), parent=self.root)
            return
        self._set_running(True)
        self.stop_requested = False
        self.counter_var.set("已发送 0 次")
        mode_status = {
            "background": "窗口消息模式",
            "foreground": "前台兼容模式",
            "fakerinput": "虚拟 HID 模式",
        }[mode]
        self.status_var.set(f"正在以{mode_status}执行按键序列…")

    def _stop(self) -> None:
        self.stop_requested = True
        self.runner.stop()
        self.stop_button.configure(state="disabled")
        self.status_var.set("正在停止…")

    def _set_running(self, running: bool) -> None:
        for widget in self.mutable_widgets:
            try:
                readonly = widget is self.window_combo or widget is self.mode_combo
                widget.configure(state="disabled" if running else ("readonly" if readonly else "normal"))
            except tk.TclError:
                pass
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def _poll_events(self) -> None:
        try:
            while True:
                event_type, payload = self.events.get_nowait()
                if event_type == "progress":
                    self._show_progress(payload)
                elif event_type == "finished":
                    self._show_finished(payload)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def _show_progress(self, progress: Progress) -> None:
        self.status_var.set(
            f"第 {progress.round_number} 轮 · {progress.key} · "
            f"第 {progress.press_number} 次"
        )
        self.counter_var.set(f"已发送 {progress.total_sent} 次")
        iid = str(progress.action_index)
        if self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.see(iid)

    def _show_finished(self, error: str | None) -> None:
        if self.running_mode == "fakerinput":
            self.faker_input.disconnect()
        self.running_mode = None
        self._set_running(False)
        if error:
            self.status_var.set("任务因错误停止")
            messagebox.showerror("执行已停止", error, parent=self.root)
        elif self.stop_requested:
            self.status_var.set("已停止")
        else:
            self.status_var.set("任务已完成")
            if self.run_is_finite:
                messagebox.showinfo(
                    "执行完成",
                    f"所有序列轮数已执行完毕。\n{self.counter_var.get()}。",
                    parent=self.root,
                )

    def _load_config(self) -> None:
        value = self.store.load()
        try:
            self.actions = [KeyAction.from_dict(item) for item in value.get("actions", [])]
            saved_rounds = int(value.get("rounds", 1))
            # Older configs used 0 for infinite rounds; migrate that value.
            self.rounds_var.set(str(-1 if saved_rounds == 0 else saved_rounds))
            self.round_interval_var.set(str(int(value.get("round_interval_ms", 1000))))
            saved_mode = str(value.get("input_mode", "background"))
            mode_label = next(
                (label for label, mode in self.INPUT_MODES.items() if mode == saved_mode),
                next(iter(self.INPUT_MODES)),
            )
            self.input_mode_var.set(mode_label)
        except (KeyError, TypeError, ValueError):
            self.actions = []
        self._render_actions()

    def _save_config(self) -> None:
        try:
            options = self._read_options()
        except ValueError:
            options = RunOptions()
        self.store.save(
            {
                "actions": [action.to_dict() for action in self.actions],
                "rounds": options.rounds,
                "round_interval_ms": options.round_interval_ms,
                "input_mode": self.INPUT_MODES.get(self.input_mode_var.get(), "background"),
            }
        )

    def _on_close(self) -> None:
        if self.capturing_key:
            self._end_key_capture(cancelled=True)
        self.runner.stop()
        self.faker_input.disconnect()
        try:
            self._save_config()
        except OSError:
            pass
        self.root.destroy()


def main() -> None:
    if os.name != "nt":
        raise SystemExit("该程序仅支持 Windows")
    root = tk.Tk()
    GameControlApp(root)
    if not is_process_elevated():
        messagebox.showwarning(
            "管理员权限提示",
            "当前程序不是以管理员身份运行。\n\n"
            "如果目标程序以管理员身份运行，Windows 可能阻止按键消息或模拟输入。\n"
            "建议右键程序并选择“以管理员身份运行”。",
            parent=root,
        )
    root.mainloop()
