from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any

from .config_store import ConfigStore
from .driver_installer import DriverInstallResult, DriverInstaller
from .faker_input_backend import FakerInputBackend
from .interception_backend import InterceptionBackend, InterceptionKeyboard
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
        "普通模式": "normal",
        "虚拟 HID（需 FakerInput 驱动）": "fakerinput",
        "Interception（需外置驱动和 DLL）": "interception",
    }

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.backend = Win32Backend()
        self.faker_input = FakerInputBackend()
        self.interception = InterceptionBackend()
        self.driver_installer = DriverInstaller()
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
        self.pending_action_values: tuple[int, int, int] | None = None
        self.random_candidate_keys: list[str] = []
        self.key_press_binding: str | None = None
        self.key_release_binding: str | None = None
        self.drag_item: str | None = None
        self.drag_from: int | None = None
        self.stop_requested = False
        self.run_is_finite = False
        self.running_mode: str | None = None
        self.mutable_widgets: list[tk.Widget] = []
        self.interception_devices_by_label: dict[str, InterceptionKeyboard] = {}
        self.saved_interception_keyboard: InterceptionKeyboard | None = None
        self.driver_installing_mode: str | None = None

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

        window_behavior = ttk.Frame(panel, style="Surface.TFrame")
        window_behavior.grid(row=2, column=0, columnspan=4, sticky="w", pady=(9, 0))
        ttk.Label(window_behavior, text="窗口行为", style="Muted.TLabel").pack(side="left", padx=(0, 12))
        self.bring_to_front_var = tk.BooleanVar(value=True)
        self.inject_focus_var = tk.BooleanVar(value=True)
        self.bring_to_front_check = ttk.Checkbutton(
            window_behavior,
            text="开始时窗口前置",
            variable=self.bring_to_front_var,
        )
        self.bring_to_front_check.pack(side="left", padx=(0, 14))
        self.inject_focus_check = ttk.Checkbutton(
            window_behavior,
            text="开始时注入键盘焦点",
            variable=self.inject_focus_var,
        )
        self.inject_focus_check.pack(side="left")
        self.target_detail_var = tk.StringVar(value="尚未选择目标窗口")
        ttk.Label(panel, textvariable=self.target_detail_var, style="Muted.TLabel").grid(row=3, column=0, columnspan=4, sticky="w", pady=(7, 0))
        self.mutable_widgets.extend([
            self.window_combo,
            refresh_button,
            self.capture_button,
            self.bring_to_front_check,
            self.inject_focus_check,
        ])

    def _build_sequence_panel(self, parent: ttk.Frame) -> None:
        panel = self._surface(parent, (16, 14, 16, 16))
        panel.pack(fill="both", expand=True, pady=(0, 12))
        title_row = ttk.Frame(panel, style="Surface.TFrame")
        title_row.pack(fill="x", pady=(0, 10))
        ttk.Label(title_row, text="2  配置按键序列", style="Section.TLabel").pack(side="left")
        ttk.Label(title_row, text="支持 A、F5、CTRL+1、SHIFT+SPACE 等", style="Muted.TLabel").pack(side="right")

        table_row = ttk.Frame(panel, style="Surface.TFrame")
        table_row.pack(fill="both", expand=True)
        columns = ("order", "key", "interval", "count", "round_skip")
        self.tree = ttk.Treeview(table_row, columns=columns, show="headings", selectmode="browse", height=6)
        self.tree.heading("order", text="顺序")
        self.tree.heading("key", text="键位 / 组合键")
        self.tree.heading("interval", text="按键间隔")
        self.tree.heading("count", text="按键次数")
        self.tree.heading("round_skip", text="间隔轮数")
        self.tree.column("order", width=70, minwidth=60, anchor="center", stretch=False)
        self.tree.column("key", width=260, minwidth=150, anchor="w")
        self.tree.column("interval", width=150, minwidth=105, anchor="center")
        self.tree.column("count", width=130, minwidth=90, anchor="center")
        self.tree.column("round_skip", width=150, minwidth=110, anchor="center")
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
        self.every_n_rounds_var = tk.StringVar(value="0")
        self._labeled_entry(editor, "键位（点击添加后采集）", self.key_var, 0, 0, 20)
        self._labeled_entry(editor, "间隔（毫秒）", self.interval_var, 0, 1, 13)
        self._labeled_entry(editor, "次数（-1 = 无限）", self.count_var, 0, 2, 9)
        self._labeled_entry(editor, "间隔轮数（0 = 每轮）", self.every_n_rounds_var, 0, 3, 14)

        self.capture_mode_var = tk.StringVar(value="single")
        mode_frame = ttk.Frame(editor, style="Surface.TFrame")
        mode_frame.grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Label(mode_frame, text="采集类型", style="Muted.TLabel").pack(side="left", padx=(0, 10))
        single_radio = ttk.Radiobutton(mode_frame, text="单键", value="single", variable=self.capture_mode_var)
        single_radio.pack(side="left", padx=(0, 14))
        combo_radio = ttk.Radiobutton(mode_frame, text="组合键", value="combo", variable=self.capture_mode_var)
        combo_radio.pack(side="left", padx=(0, 14))
        random_radio = ttk.Radiobutton(mode_frame, text="随机按键组", value="random", variable=self.capture_mode_var)
        random_radio.pack(side="left")

        actions = ttk.Frame(editor, style="Surface.TFrame")
        actions.grid(row=0, column=4, rowspan=3, sticky="se", padx=(12, 0))
        self.add_button = ttk.Button(actions, text="添加", width=10, style="Accent.TButton", command=self._toggle_add_capture)
        self.add_button.pack(side="left", padx=(0, 6))
        self.cancel_capture_button = ttk.Button(actions, text="取消采集", command=lambda: self._end_key_capture(cancelled=True))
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
        editor.columnconfigure(3, weight=1)
        self.mutable_widgets.extend([
            self.tree,
            single_radio,
            combo_radio,
            random_radio,
            self.add_button,
            self.cancel_capture_button,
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
            width=23,
        )
        self.mode_combo.grid(row=2, column=2, sticky="w", padx=(14, 0), pady=(4, 0))
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_input_mode_changed)
        ttk.Label(panel, text="输入设备", style="Muted.TLabel").grid(row=1, column=3, sticky="w", padx=(10, 0))
        self.interception_device_var = tk.StringVar()
        self.interception_device_combo = ttk.Combobox(
            panel,
            textvariable=self.interception_device_var,
            state="readonly",
            width=22,
        )
        self.interception_device_combo.grid(row=2, column=3, sticky="w", padx=(10, 0), pady=(4, 0))
        self.interception_device_combo.bind("<<ComboboxSelected>>", self._on_interception_device_selected)
        self.input_device_status_button = ttk.Button(
            panel,
            command=self._check_selected_input_device,
        )
        self.input_device_status_button.grid(row=2, column=4, sticky="w", padx=(10, 0), pady=(4, 0))

        controls = ttk.Frame(panel, style="Surface.TFrame")
        controls.grid(row=1, column=5, rowspan=2, sticky="e")
        self.start_button = ttk.Button(controls, text="开始执行", style="Accent.TButton", command=self._start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(controls, text="停止", style="Danger.TButton", command=self._stop, state="disabled")
        self.stop_button.pack(side="left")
        panel.columnconfigure(4, weight=1)
        self.mutable_widgets.extend([
            rounds_entry,
            round_interval_entry,
            self.mode_combo,
            self.interception_device_combo,
            self.input_device_status_button,
        ])
        self._update_input_device_controls()

    def _on_input_mode_changed(self, _event: tk.Event[Any] | None = None) -> None:
        self._update_input_device_controls()
        mode = self.INPUT_MODES.get(self.input_mode_var.get(), "normal")
        if mode in ("fakerinput", "interception"):
            self.root.after_idle(lambda: self._offer_driver_installation(mode))

    def _update_input_device_controls(self) -> None:
        mode = self.INPUT_MODES.get(self.input_mode_var.get(), "normal")
        if mode == "fakerinput":
            self.input_device_status_button.configure(text="检测虚拟 HID", state="normal")
            self.interception_device_combo.configure(state="disabled")
        elif mode == "interception":
            self.input_device_status_button.configure(text="检测/刷新键盘", state="normal")
            self.interception_device_combo.configure(state="readonly")
        else:
            self.input_device_status_button.configure(text="无需检测", state="disabled")
            self.interception_device_combo.configure(state="disabled")

    def _check_selected_input_device(self) -> None:
        mode = self.INPUT_MODES.get(self.input_mode_var.get(), "normal")
        if mode == "fakerinput":
            self._check_faker_input()
        elif mode == "interception":
            self._check_interception_keyboards()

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

    def _is_driver_available(self, mode: str) -> bool:
        try:
            if mode == "fakerinput":
                self.faker_input.connect()
            elif mode == "interception":
                self.interception.connect()
            else:
                return True
            return True
        except (OSError, RuntimeError):
            return False
        finally:
            if mode == "fakerinput":
                self.faker_input.disconnect()
            elif mode == "interception":
                self.interception.disconnect()

    def _offer_driver_installation(self, mode: str) -> None:
        if self.driver_installing_mode is not None or self.INPUT_MODES.get(self.input_mode_var.get()) != mode:
            return
        if self._is_driver_available(mode):
            return
        if not is_process_elevated():
            messagebox.showwarning(
                "需要管理员权限",
                "驱动安装需要管理员权限。请关闭程序后以管理员身份重新启动，再选择该发送模式。",
                parent=self.root,
            )
            return

        names = {
            "fakerinput": "FakerInput 虚拟 HID 驱动",
            "interception": "Interception 驱动和 x64 DLL",
        }
        details = {
            "fakerinput": "将校验内置 FakerInput MSI 并启动厂商安装程序。",
            "interception": "将校验内置 Interception 发布包、安装驱动，并保存 x64 DLL。",
        }
        if not messagebox.askyesno(
            "需要安装驱动",
            f"未检测到{names[mode]}。\n\n{details[mode]}\n"
            "安装会修改 Windows 驱动环境，且可能要求重启。是否继续？",
            icon="warning",
            parent=self.root,
        ):
            self.status_var.set(f"未安装{names[mode]}")
            return

        self.driver_installing_mode = mode
        self.mode_combo.configure(state="disabled")
        self.input_device_status_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.status_var.set(f"正在安装{names[mode]}，请完成厂商安装界面中的操作…")
        threading.Thread(target=self._install_driver_worker, args=(mode,), name=f"install-{mode}", daemon=True).start()

    def _install_driver_worker(self, mode: str) -> None:
        try:
            result = self.driver_installer.install(mode)
            self.events.put(("driver_install_finished", result))
        except Exception as exc:
            self.events.put(("driver_install_finished", exc))

    def _on_driver_install_finished(self, payload: DriverInstallResult | Exception) -> None:
        mode = self.driver_installing_mode
        self.driver_installing_mode = None
        self._update_input_device_controls()
        self.start_button.configure(state="normal")
        if isinstance(payload, Exception):
            self.status_var.set("驱动安装失败")
            messagebox.showerror("驱动安装失败", str(payload), parent=self.root)
            return
        if payload.restart_required:
            self.status_var.set("驱动已安装，Windows 可能需要重启后才能使用")
            messagebox.showinfo(
                "安装完成",
                "驱动安装程序要求重启 Windows。重启后请重新打开本程序并点击“检测”。",
                parent=self.root,
            )
            return
        self.status_var.set("驱动安装完成，正在重新检测…")
        if mode == "fakerinput":
            self._check_faker_input()
        elif mode == "interception":
            self._check_interception_keyboards()

    def _check_interception_keyboards(self) -> None:
        """Enumerate available physical keyboards without sending any input."""
        try:
            self.interception.connect()
            keyboards = self.interception.list_keyboards()
            self._set_interception_keyboards(keyboards)
            if not keyboards:
                messagebox.showwarning(
                    "未检测到键盘",
                    "Interception 已连接，但未枚举到 1–10 号物理键盘。请确认驱动已安装并以管理员身份运行。",
                    parent=self.root,
                )
                return
            if self.saved_interception_keyboard is not None:
                try:
                    matched = self.interception.select_keyboard(self.saved_interception_keyboard)
                    self.interception_device_var.set(matched.label)
                    self.saved_interception_keyboard = matched
                except RuntimeError:
                    pass
            messagebox.showinfo(
                "Interception 键盘检测",
                f"已发现 {len(keyboards)} 个键盘。请选择用于发送按键的物理键盘。",
                parent=self.root,
            )
        except (OSError, RuntimeError) as exc:
            messagebox.showwarning("Interception 不可用", str(exc), parent=self.root)
        finally:
            self.interception.disconnect()

    def _set_interception_keyboards(self, keyboards: list[InterceptionKeyboard]) -> None:
        self.interception_devices_by_label = {keyboard.label: keyboard for keyboard in keyboards}
        self.interception_device_combo.configure(values=list(self.interception_devices_by_label))
        current = self.saved_interception_keyboard
        if current is not None:
            matching_label = next(
                (
                    keyboard.label
                    for keyboard in keyboards
                    if keyboard.device_id == current.device_id and keyboard.hardware_id == current.hardware_id
                ),
                "",
            )
            self.interception_device_var.set(matching_label)

    def _on_interception_device_selected(self, _event: tk.Event[Any] | None = None) -> None:
        selected = self.interception_devices_by_label.get(self.interception_device_var.get())
        if selected is not None:
            self.saved_interception_keyboard = selected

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

    def _read_action_values(self) -> tuple[int, int, int]:
        try:
            interval = int(self.interval_var.get().strip())
            count = int(self.count_var.get().strip())
            every_n_rounds = int(self.every_n_rounds_var.get().strip())
        except ValueError as exc:
            raise ValueError("按键间隔、次数和间隔轮数必须是整数") from exc
        if interval < 0:
            raise ValueError("按键间隔不能小于 0")
        if count == 0 or count < -1:
            raise ValueError("按键次数必须为 -1 或大于 0")
        if every_n_rounds < 0:
            raise ValueError("间隔轮数不能小于 0")
        return interval, count, every_n_rounds

    def _read_action_form(self) -> KeyAction:
        interval, count, every_n_rounds = self._read_action_values()
        index = self._selected_index()
        selected = self.actions[index] if index is not None and index < len(self.actions) else None
        if self.capture_mode_var.get() == "random" and selected and selected.keys:
            return KeyAction(
                selected.key,
                interval,
                count,
                every_n_rounds,
                selected.keys,
            )
        combination = parse_key_combination(self.key_var.get().strip())
        return KeyAction(combination.display, interval, count, every_n_rounds)

    def _selected_index(self) -> int | None:
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def _toggle_add_capture(self) -> None:
        if self.capturing_key:
            if self.capture_mode_var.get() == "random":
                self._finish_random_capture()
                return
            self._end_key_capture(cancelled=True)
            return
        try:
            self.pending_action_values = self._read_action_values()
        except ValueError as exc:
            messagebox.showwarning("配置无效", str(exc), parent=self.root)
            return

        self.capturing_key = True
        self.held_capture_modifiers.clear()
        self.random_candidate_keys.clear()
        self.previous_key_text = self.key_var.get()
        self.key_var.set("等待按键…")
        capture_mode = self.capture_mode_var.get()
        self.add_button.configure(text="完成随机组" if capture_mode == "random" else "取消采集")
        if capture_mode == "random":
            self.cancel_capture_button.pack(side="left", padx=(0, 6), before=self.update_button)
        capture_label = {
            "single": "一个普通键",
            "combo": "一个组合键（先按修饰键，再按主键）",
            "random": "随机组的候选键位；可连续采集多个单键或组合键",
        }[capture_mode]
        self.status_var.set(f"请按下{capture_label}")
        self.key_press_binding = self.root.bind("<KeyPress>", self._on_capture_key_press, add="+")
        self.key_release_binding = self.root.bind("<KeyRelease>", self._on_capture_key_release, add="+")
        self.root.focus_force()

    def _on_capture_key_press(self, event: tk.Event[Any]) -> str:
        capture_mode = self.capture_mode_var.get()
        modifier = capture_modifier_name(event.keysym)
        if modifier:
            if capture_mode == "single":
                interval, count, every_n_rounds = self.pending_action_values or (500, 1, 0)
                self.actions.append(KeyAction(modifier, interval, count, every_n_rounds))
                self._end_key_capture(cancelled=False, captured_key=modifier)
                self._render_actions(select=len(self.actions) - 1)
                self.status_var.set(f"已采集并添加单键：{modifier}")
                return "break"
            self.held_capture_modifiers.add(modifier)
            held = "+".join(name for name in ("CTRL", "SHIFT", "ALT", "WIN") if name in self.held_capture_modifiers)
            if capture_mode == "random":
                self.key_var.set(self._random_candidates_display(held))
                self.status_var.set(f"已按下 {held}；继续按主键以采集组合键，单独松开则采集修饰键")
            else:
                self.key_var.set(f"{held}+…")
                self.status_var.set(f"已按下 {held}，请继续按主键")
            return "break"

        try:
            uses_modifiers = capture_mode in ("combo", "random")
            held_modifiers = self.held_capture_modifiers if uses_modifiers else set()
            state = event.state if uses_modifiers else 0
            expression = capture_key_expression(event.keysym, state, held_modifiers)
            combination = parse_key_combination(expression)
        except ValueError as exc:
            self.status_var.set(str(exc))
            return "break"

        if capture_mode == "combo" and not combination.modifiers:
            self.status_var.set("组合键模式需要至少一个 Ctrl/Shift/Alt/Win 修饰键")
            return "break"

        if capture_mode == "random":
            self._add_random_candidate(combination.display)
            self.held_capture_modifiers.clear()
            return "break"

        interval, count, every_n_rounds = self.pending_action_values or (500, 1, 0)
        self.actions.append(KeyAction(combination.display, interval, count, every_n_rounds))
        self._end_key_capture(cancelled=False, captured_key=combination.display)
        self._render_actions(select=len(self.actions) - 1)
        self.status_var.set(f"已采集并添加：{combination.display}")
        return "break"

    def _on_capture_key_release(self, event: tk.Event[Any]) -> str:
        modifier = capture_modifier_name(event.keysym)
        if modifier:
            if self.capture_mode_var.get() == "random" and modifier in self.held_capture_modifiers:
                self.held_capture_modifiers.discard(modifier)
                self._add_random_candidate(modifier)
            else:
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
        self.cancel_capture_button.pack_forget()
        self.held_capture_modifiers.clear()
        self.pending_action_values = None
        self.random_candidate_keys.clear()
        if cancelled:
            self.key_var.set(self.previous_key_text)
            self.status_var.set("已取消键位采集")
        else:
            self.key_var.set(captured_key or "")

    def _random_candidates_display(self, active_modifier: str | None = None) -> str:
        candidates = list(self.random_candidate_keys)
        if active_modifier:
            candidates.append(f"{active_modifier}+…")
        return "随机候选：" + (" | ".join(candidates) if candidates else "等待按键…")

    def _add_random_candidate(self, key: str) -> None:
        if key in self.random_candidate_keys:
            self.status_var.set(f"候选键位 {key} 已存在；请继续采集或点击“完成随机组”")
            return
        self.random_candidate_keys.append(key)
        self.key_var.set(self._random_candidates_display())
        self.status_var.set(f"已添加随机候选：{key}；可继续采集，点击“完成随机组”结束")

    def _finish_random_capture(self) -> None:
        if len(self.random_candidate_keys) < 2:
            messagebox.showwarning("随机按键组", "请至少采集 2 个不同的候选键位", parent=self.root)
            return
        interval, count, every_n_rounds = self.pending_action_values or (500, 1, 0)
        candidates = tuple(self.random_candidate_keys)
        self.actions.append(KeyAction(candidates[0], interval, count, every_n_rounds, candidates))
        self._end_key_capture(cancelled=False, captured_key=f"随机组（{' | '.join(candidates)}）")
        self._render_actions(select=len(self.actions) - 1)
        self.status_var.set(f"已添加随机按键组：{len(candidates)} 个候选键位")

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
        self.key_var.set(self._action_display_key(action))
        self.interval_var.set(str(action.interval_ms))
        self.count_var.set(str(action.count))
        self.every_n_rounds_var.set(str(action.every_n_rounds))
        self.capture_mode_var.set("random" if action.keys else ("combo" if "+" in action.key else "single"))

    @staticmethod
    def _action_display_key(action: KeyAction) -> str:
        if action.keys:
            return f"随机组（{' | '.join(action.keys)}）"
        return action.key

    def _render_actions(self, select: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for index, action in enumerate(self.actions):
            count_text = "无限 (-1)" if action.count == -1 else action.count
            round_skip_text = "0（每轮）" if action.every_n_rounds == 0 else f"{action.every_n_rounds}（隔 {action.every_n_rounds} 轮）"
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(index + 1, self._action_display_key(action), f"{action.interval_ms} ms", count_text, round_skip_text),
            )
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
                    for key in action.keys or (action.key,):
                        self.faker_input.validate_combination(parse_key_combination(key))
                self.faker_input.connect()
                sender = self.faker_input.send_combination
            elif mode == "interception":
                if self.saved_interception_keyboard is None:
                    raise ValueError("请先点击“检测/刷新键盘”并选择 Interception 物理键盘")
                self.interception.connect()
                matched_keyboard = self.interception.select_keyboard(self.saved_interception_keyboard)
                for action in self.actions:
                    for key in action.keys or (action.key,):
                        self.interception.validate_combination(parse_key_combination(key))
                self.saved_interception_keyboard = matched_keyboard
                sender = self.interception.send_combination
            if self.bring_to_front_var.get():
                self.backend.bring_to_front(self.target.hwnd)
            if self.inject_focus_var.get():
                self.backend.inject_focus(self.target.hwnd)
            if mode == "normal":
                if self.backend.is_window_foreground(self.target.hwnd):
                    sender = self.backend.send_input_combination
                    requires_foreground = True
                    normal_transport = "前台输入"
                else:
                    sender = self.backend.post_combination
                    requires_foreground = False
                    normal_transport = "窗口消息"
            else:
                requires_foreground = True
                normal_transport = ""
            if requires_foreground and not self.backend.is_window_foreground(self.target.hwnd):
                raise ValueError("目标窗口不在前台。请启用“开始时窗口前置”，或手动切换后重试")
            self.runner = SequenceRunner(
                sender,
                self.backend.is_window_foreground if requires_foreground else self.backend.is_window,
            )
            self.runner.start(
                self.target.hwnd,
                tuple(self.actions),
                options,
                on_progress=lambda progress: self.events.put(("progress", progress)),
                on_finished=lambda error: self.events.put(("finished", error)),
            )
            self.run_is_finite = options.rounds != -1 and all(
                action.count != -1 or action.every_n_rounds + 1 > options.rounds
                for action in self.actions
            )
            self.running_mode = mode
        except (OSError, RuntimeError, ValueError) as exc:
            if mode == "fakerinput":
                self.faker_input.disconnect()
            elif mode == "interception":
                self.interception.disconnect()
            messagebox.showwarning("无法开始", str(exc), parent=self.root)
            return
        self._set_running(True)
        self.stop_requested = False
        self.counter_var.set("已发送 0 次")
        mode_status = {
            "normal": f"普通模式（{normal_transport}）",
            "fakerinput": "虚拟 HID 模式",
            "interception": "Interception 模式",
        }[mode]
        self.status_var.set(f"正在以{mode_status}执行按键序列…")

    def _stop(self) -> None:
        self.stop_requested = True
        self.runner.stop()
        if self.running_mode == "interception":
            self.interception.disconnect()
        self.stop_button.configure(state="disabled")
        self.status_var.set("正在停止…")

    def _set_running(self, running: bool) -> None:
        for widget in self.mutable_widgets:
            try:
                readonly = widget is self.window_combo or widget is self.mode_combo or widget is self.interception_device_combo
                widget.configure(state="disabled" if running else ("readonly" if readonly else "normal"))
            except tk.TclError:
                pass
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")
        if not running:
            self._update_input_device_controls()

    def _poll_events(self) -> None:
        try:
            while True:
                event_type, payload = self.events.get_nowait()
                if event_type == "progress":
                    self._show_progress(payload)
                elif event_type == "finished":
                    self._show_finished(payload)
                elif event_type == "driver_install_finished":
                    self._on_driver_install_finished(payload)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def _show_progress(self, progress: Progress) -> None:
        action = self.actions[progress.action_index]
        key_text = f"随机组 → {progress.key}" if action.keys else progress.key
        self.status_var.set(
            f"第 {progress.round_number} 轮 · {key_text} · "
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
        elif self.running_mode == "interception":
            self.interception.disconnect()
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
            saved_mode = str(value.get("input_mode", "normal"))
            if saved_mode in ("background", "foreground"):
                saved_mode = "normal"
            mode_label = next(
                (label for label, mode in self.INPUT_MODES.items() if mode == saved_mode),
                next(iter(self.INPUT_MODES)),
            )
            self.input_mode_var.set(mode_label)
            self.bring_to_front_var.set(bool(value.get("bring_to_front", True)))
            self.inject_focus_var.set(bool(value.get("inject_focus", True)))
            self.saved_interception_keyboard = InterceptionKeyboard.from_dict(value.get("interception_device"))
        except (KeyError, TypeError, ValueError):
            self.actions = []
        self._render_actions()
        self._update_input_device_controls()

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
                "input_mode": self.INPUT_MODES.get(self.input_mode_var.get(), "normal"),
                "bring_to_front": self.bring_to_front_var.get(),
                "inject_focus": self.inject_focus_var.get(),
                "interception_device": (
                    self.saved_interception_keyboard.to_dict()
                    if self.saved_interception_keyboard is not None
                    else None
                ),
            }
        )

    def _on_close(self) -> None:
        if self.capturing_key:
            self._end_key_capture(cancelled=True)
        self.runner.stop()
        self.faker_input.disconnect()
        self.interception.disconnect()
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
