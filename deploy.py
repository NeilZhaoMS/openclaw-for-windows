#!/usr/bin/env python3
"""
MicroClaw Deployer — Wizard-style installer
=============================================
Multi-page wizard: Welcome → Config → Install → Complete.
Progress bar + file-level status display during installation.
"""

import concurrent.futures
import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox, filedialog
from pathlib import Path

from deployer.config import DeployerConfig
from deployer.logger import DeployerLogger
from deployer.skill_catalog import get_windows_skills, get_windows_managed_skills
from deployer.skill_manager_ui import SkillManagerDialog
from deployer.windows_setup import WindowsSetup, DEFAULT_NODE_DIR

# ═══════════════════════════════════════════════════════════════
# Wizard palette
# ═══════════════════════════════════════════════════════════════
WINDOW_BG        = "#f3f3f3"
PAGE_BG          = "#f6f6f6"
HEADER_BG        = "#ffffff"
TEXT_COLOR       = "#000000"
MUTED_TEXT       = "#5f5f5f"
FIELD_BG         = "#ffffff"
PROGRESS_BG      = "#ebebeb"
PROGRESS_FILL    = "#0a64d8"
BORDER           = "#e2e2e2"
SECTION_BORDER   = "#cfcfcf"
SUCCESS          = "#008000"
ERROR            = "#c00000"

WIN_WIDTH  = 660
WIN_HEIGHT = 610

EULA_TEXT = """MICROCLAW 最终用户许可协议

本《最终用户许可协议》（以下简称“协议”）由您与 MicroClaw Inc. 就本软件产品的安装与使用订立。

1. 许可授予
在您遵守本协议条款的前提下，MicroClaw Inc. 授予您在一台合法授权的计算机上安装和使用本软件副本的权利。

2. 限制条款
除非相关法律明确允许，您不得对本软件进行反向工程、反编译或反汇编，也不得以其他方式尝试获取其源代码。

3. 知识产权
本软件及其相关资料的所有权利、所有权和知识产权均归 MicroClaw Inc. 所有。

4. 免责声明
本软件按“原样”提供，MicroClaw Inc. 不提供任何明示或暗示的担保，包括但不限于适销性、特定用途适用性和不侵权担保。

5. 责任限制
在适用法律允许的最大范围内，MicroClaw Inc. 不对因使用或无法使用本软件而导致的任何直接、间接、附带或后果性损失承担责任。

如果您接受本协议，请选择“我接受协议”，然后点击“下一步”继续安装。"""


# ═══════════════════════════════════════════════════════════════
# Windows taskbar setup
# ═══════════════════════════════════════════════════════════════
def _setup_windows_taskbar():
    import ctypes
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "ai.openclaw.microclaw.installer"
        )
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════
# Main Application — Wizard
# ═══════════════════════════════════════════════════════════════
class DeployerApp(tk.Tk):

    PAGES = [
        "许可协议",
        "选择目标位置",
        "正在安装",
        "完成",
    ]

    def __init__(self):
        super().__init__()
        self.title("安装 - MicroClaw")
        self.configure(bg=WINDOW_BG)
        self.geometry(f"{WIN_WIDTH}x{WIN_HEIGHT}")
        self.resizable(False, False)

        self._set_icon()

        self.config = DeployerConfig()
        self.logger = DeployerLogger()
        self._running = False
        self._failed = False
        self._selected_skills: list[str] | None = None
        self._selected_managed_skills: list[str] | None = None
        self._current_page = 0
        self._completion_header_title = "完成 MicroClaw 安装向导"
        self._completion_header_desc = "安装程序已在您的电脑上完成 MicroClaw 的安装。"

        # Install path variables
        self._install_dir_var = tk.StringVar(value=str(DEFAULT_NODE_DIR))
        self._license_var = tk.BooleanVar(value=False)

        self._init_fonts()
        self._init_styles()

        self._build_chrome()
        self._build_pages()
        self._show_page(0)

    # ─────────────────────────────────────────────────────
    # Chrome: classic header + content + footer
    # ─────────────────────────────────────────────────────

    def _init_fonts(self):
        self._font_title = tkfont.nametofont("TkHeadingFont").copy()
        self._font_title.configure(size=12, weight="bold")
        self._font_body = tkfont.nametofont("TkDefaultFont").copy()
        self._font_body.configure(size=9)
        self._font_small = tkfont.nametofont("TkDefaultFont").copy()
        self._font_small.configure(size=8)
        self._font_bold = tkfont.nametofont("TkDefaultFont").copy()
        self._font_bold.configure(size=9, weight="bold")

    def _init_styles(self):
        style = ttk.Style(self)
        available = set(style.theme_names())
        for theme in ("vista", "xpnative", "default"):
            if theme in available:
                style.theme_use(theme)
                break

        style.configure("Wizard.TButton", font=self._font_body, padding=(12, 6))
        style.configure("Wizard.TRadiobutton", font=self._font_body)
        style.configure("Wizard.TCheckbutton", font=self._font_body)
        style.configure("Wizard.TCombobox", font=self._font_body)
        style.configure(
            "Wizard.Horizontal.TProgressbar",
            troughcolor=PROGRESS_BG,
            background=PROGRESS_FILL,
            thickness=11,
            borderwidth=0,
            lightcolor=PROGRESS_FILL,
            darkcolor=PROGRESS_FILL,
        )

    def _build_chrome(self):
        self._header = tk.Frame(self, bg=HEADER_BG, height=90)
        self._header.pack(fill="x", side="top")
        self._header.pack_propagate(False)

        self._header_text = tk.Frame(self._header, bg=HEADER_BG)
        self._header_text.pack(side="left", fill="both", expand=True, padx=(18, 12), pady=12)

        self._header_title = tk.Label(
            self._header_text,
            text="",
            bg=HEADER_BG,
            fg=TEXT_COLOR,
            font=self._font_title,
            anchor="w",
        )
        self._header_title.pack(fill="x")

        self._header_desc = tk.Label(
            self._header_text,
            text="",
            bg=HEADER_BG,
            fg=MUTED_TEXT,
            font=self._font_body,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self._header_desc.pack(fill="x", pady=(4, 0))

        self._header_logo = tk.Label(self._header, bg=HEADER_BG)
        self._header_logo.pack(side="right", padx=(0, 18), pady=16)

        self._header_separator = tk.Frame(self, bg=BORDER, height=1)
        self._header_separator.pack(fill="x", side="top")

        self._page_area = tk.Frame(self, bg=PAGE_BG)
        self._page_area.pack(fill="both", expand=True)

        self._footer_separator = tk.Frame(self, bg=BORDER, height=1)
        self._footer_separator.pack(fill="x", side="bottom")

        self._nav = tk.Frame(self, bg=WINDOW_BG, height=76)
        self._nav.pack(fill="x", side="bottom")
        self._nav.pack_propagate(False)

        self._nav_inner = tk.Frame(self._nav, bg=WINDOW_BG)
        self._nav_inner.pack(fill="both", expand=True, padx=12, pady=14)
        self._nav_inner.grid_columnconfigure(0, weight=0)
        self._nav_inner.grid_columnconfigure(1, weight=1)
        self._nav_inner.grid_columnconfigure(2, weight=0)
        self._nav_inner.grid_columnconfigure(3, weight=0)
        self._nav_inner.grid_columnconfigure(4, weight=0)

        self._uninstall_btn = ttk.Button(
            self._nav_inner,
            text="卸载...",
            command=self._on_uninstall,
            width=11,
            style="Wizard.TButton",
        )
        self._uninstall_btn.grid(row=0, column=0, sticky="w")

        self._btn_cancel = ttk.Button(self._nav_inner, text="取消", command=self._on_cancel, width=10, style="Wizard.TButton")
        self._btn_cancel.grid(row=0, column=4, sticky="e")

        self._btn_next = ttk.Button(self._nav_inner, text="下一步 >", command=self._on_next, width=10, style="Wizard.TButton")
        self._btn_next.grid(row=0, column=3, sticky="e", padx=(6, 0))

        self._btn_back = ttk.Button(self._nav_inner, text="< 上一步", command=self._on_back, width=10, style="Wizard.TButton")
        self._btn_back.grid(row=0, column=2, sticky="e")

        self._logo_image = self._load_logo(max_height=40)
        if self._logo_image:
            self._header_logo.config(image=self._logo_image)
        else:
            self._header_logo.config(text="", font=self._font_title, fg=MUTED_TEXT)

    def _set_header(self, title: str, description: str):
        self._header_title.config(text=title)
        self._header_desc.config(text=description)

    # ─────────────────────────────────────────────────────
    # Page builders
    # ─────────────────────────────────────────────────────

    def _build_pages(self):
        self._pages: list[tk.Frame] = []

        # --- Page 0: License Agreement ---
        p0 = tk.Frame(self._page_area, bg=PAGE_BG)

        tk.Label(
            p0,
            text="请阅读以下许可协议。您必须接受协议条款，才能继续安装。",
            bg=PAGE_BG,
            fg=TEXT_COLOR,
            font=self._font_body,
            anchor="w",
            justify="left",
            wraplength=585,
        ).pack(fill="x", padx=20, pady=(18, 12))

        accept_frame = tk.Frame(p0, bg=PAGE_BG)
        accept_frame.pack(side="bottom", fill="x", padx=20, pady=(10, 14))

        ttk.Radiobutton(
            accept_frame,
            text="我接受协议",
            variable=self._license_var,
            value=True,
            command=self._update_navigation,
            style="Wizard.TRadiobutton",
        ).pack(fill="x", pady=(0, 4))
        ttk.Radiobutton(
            accept_frame,
            text="我不接受协议",
            variable=self._license_var,
            value=False,
            command=self._update_navigation,
            style="Wizard.TRadiobutton",
        ).pack(fill="x")

        license_box = tk.Frame(p0, bg=FIELD_BG, bd=1, relief="sunken")
        license_box.pack(fill="both", expand=True, padx=20, pady=(0, 0))

        license_scroll = tk.Scrollbar(license_box)
        license_scroll.pack(side="right", fill="y")

        self._license_text = tk.Text(
            license_box,
            wrap="word",
            bg=FIELD_BG,
            fg=TEXT_COLOR,
            font=self._font_body,
            bd=0,
            padx=10,
            pady=10,
            yscrollcommand=license_scroll.set,
        )
        self._license_text.pack(fill="both", expand=True)
        self._license_text.insert("1.0", EULA_TEXT)
        self._license_text.config(state="disabled")
        license_scroll.config(command=self._license_text.yview)

        self._pages.append(p0)

        # --- Page 1: Destination Location ---
        p1 = tk.Frame(self._page_area, bg=PAGE_BG)

        tk.Label(
            p1,
            text="安装程序将把 MicroClaw 安装到以下文件夹。",
            bg=PAGE_BG,
            fg=TEXT_COLOR,
            font=self._font_body,
            anchor="w",
            justify="left",
        ).pack(fill="x", padx=20, pady=(18, 6))

        tk.Label(
            p1,
            text="点击“安装”继续。如果您想选择其他文件夹，请点击“浏览”。",
            bg=PAGE_BG,
            fg=TEXT_COLOR,
            font=self._font_body,
            anchor="w",
            justify="left",
            wraplength=585,
        ).pack(fill="x", padx=20, pady=(0, 14))

        loc_frame = tk.Frame(p1, bg=PAGE_BG)
        loc_frame.pack(fill="x", padx=20)

        loc_row = tk.Frame(loc_frame, bg=PAGE_BG)
        loc_row.pack(fill="x")

        self._install_dir_entry = tk.Entry(
            loc_row, textvariable=self._install_dir_var,
            font=self._font_body, bg=FIELD_BG, fg=TEXT_COLOR, bd=1, relief="sunken")
        self._install_dir_entry.pack(side="left", fill="x", expand=True, ipady=4)

        self._browse_btn = ttk.Button(loc_row, text="浏览...", command=self._browse_install_dir, width=10, style="Wizard.TButton")
        self._browse_btn.pack(side="left", padx=(8, 0))

        tk.Label(
            p1,
            text="至少需要 128.5 MB 可用磁盘空间。",
            bg=PAGE_BG,
            fg=MUTED_TEXT,
            font=self._font_small,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(12, 16))

        options_group = tk.LabelFrame(
            p1,
            text="其他选项",
            bg=PAGE_BG,
            fg=TEXT_COLOR,
            bd=1,
            relief="groove",
            font=self._font_body,
            labelanchor="nw",
        )
        options_group.pack(fill="x", padx=20, pady=(0, 10))

        mirror_row = tk.Frame(options_group, bg=PAGE_BG)
        mirror_row.pack(fill="x", padx=12, pady=(10, 6))

        tk.Label(mirror_row, text="npm 镜像：", bg=PAGE_BG, fg=TEXT_COLOR, font=self._font_body, width=14, anchor="w").pack(side="left")

        self._mirror_var = tk.StringVar(value="npmmirror (淘宝)")
        ttk.Combobox(
            mirror_row, textvariable=self._mirror_var,
            values=["npmmirror (淘宝)", "tencent (腾讯)"],
            state="readonly", width=26, font=self._font_body, style="Wizard.TCombobox"
        ).pack(side="left", anchor="w")

        skill_row = tk.Frame(options_group, bg=PAGE_BG)
        skill_row.pack(fill="x", padx=12, pady=6)

        tk.Label(skill_row, text="技能：", bg=PAGE_BG, fg=TEXT_COLOR, font=self._font_body, width=14, anchor="w").pack(side="left")

        self._skill_btn = ttk.Button(skill_row, text="选择技能...", command=self._on_skill_manager, width=14, style="Wizard.TButton")
        self._skill_btn.pack(side="left")

        self._skill_status = tk.Label(
            options_group,
            text="当前使用默认 Windows 适配技能。",
            font=self._font_small,
            bg=PAGE_BG,
            fg=MUTED_TEXT,
            anchor="w",
            justify="left",
            wraplength=500,
        )
        self._skill_status.pack(fill="x", padx=(126, 12), pady=(0, 4))

        self._sandboxie_var = tk.BooleanVar(value=True)
        sandbox_row = tk.Frame(options_group, bg=PAGE_BG)
        sandbox_row.pack(fill="x", padx=12, pady=(6, 2))

        tk.Label(sandbox_row, text="Sandboxie：", bg=PAGE_BG, fg=TEXT_COLOR, font=self._font_body, width=14, anchor="w").pack(side="left")

        self._sandboxie_check = ttk.Checkbutton(
            sandbox_row,
            text="安装 Sandboxie-Plus 并配置隔离环境",
            variable=self._sandboxie_var,
            style="Wizard.TCheckbutton",
        )
        self._sandboxie_check.pack(side="left")

        self._sandboxie_status = tk.Label(
            options_group,
            text="安装过程中会自动配置安全启动方式和沙箱规则。",
            font=self._font_small,
            bg=PAGE_BG,
            fg=MUTED_TEXT,
            anchor="w",
            justify="left",
            wraplength=470,
        )
        self._sandboxie_status.pack(fill="x", padx=(126, 12), pady=(0, 8))

        from deployer.windows_setup import WindowsSetup
        if WindowsSetup.is_sandboxie_installed():
            self._sandboxie_var.set(True)
            self._sandboxie_status.config(
                text="已检测到 Sandboxie，将复用现有环境并更新配置。",
                fg=SUCCESS,
            )

        # ── Weixin plugin option ──
        self._weixin_plugin_var = tk.BooleanVar(value=True)
        weixin_row = tk.Frame(options_group, bg=PAGE_BG)
        weixin_row.pack(fill="x", padx=12, pady=(6, 2))

        tk.Label(weixin_row, text="消息插件：", bg=PAGE_BG, fg=TEXT_COLOR, font=self._font_body, width=14, anchor="w").pack(side="left")

        self._weixin_plugin_check = ttk.Checkbutton(
            weixin_row,
            text="安装消息通道插件",
            variable=self._weixin_plugin_var,
            style="Wizard.TCheckbutton",
        )
        self._weixin_plugin_check.pack(side="left")

        self._weixin_plugin_status = tk.Label(
            options_group,
            text="安装后可通过消息通道接收和发送 OpenClaw 消息。",
            font=self._font_small,
            bg=PAGE_BG,
            fg=MUTED_TEXT,
            anchor="w",
            justify="left",
            wraplength=470,
        )
        self._weixin_plugin_status.pack(fill="x", padx=(126, 12), pady=(0, 8))

        self._pages.append(p1)

        # --- Page 2: Installing / Uninstalling ---
        p2 = tk.Frame(self._page_area, bg=PAGE_BG)

        self._page2_title = tk.Label(p2, text="正在安装", font=self._font_title,
                 bg=PAGE_BG, fg=TEXT_COLOR, anchor="w")
        self._page2_title.pack(fill="x", padx=20, pady=(18, 8))

        self._install_step_label = tk.Label(
            p2, text="正在准备安装...", font=self._font_body, bg=PAGE_BG, fg=MUTED_TEXT, anchor="w")
        self._install_step_label.pack(fill="x", padx=20)

        self._progress = ttk.Progressbar(
            p2, length=400, mode="determinate", maximum=100,
            style="Wizard.Horizontal.TProgressbar")
        self._progress.pack(fill="x", padx=20, pady=(10, 4))

        self._progress_pct = tk.Label(
            p2, text="0%", font=self._font_small, bg=PAGE_BG, fg=MUTED_TEXT, anchor="w")
        self._progress_pct.pack(fill="x", padx=20)

        self._log_label = tk.Label(p2, text="状态详情", font=self._font_body,
                             bg=PAGE_BG, fg=TEXT_COLOR, anchor="w")
        self._log_label.pack(fill="x", padx=20, pady=(12, 4))

        self._log_text = tk.Text(
            p2, height=11, bg=FIELD_BG, fg=TEXT_COLOR,
            insertbackground=TEXT_COLOR, font=self._font_small,
            bd=1, relief="sunken", state="disabled", wrap="word", padx=8, pady=6)
        self._log_text.pack(fill="both", expand=True, padx=20, pady=(0, 14))

        self.logger.add_listener(self._append_log_line)

        self._pages.append(p2)

        # --- Page 3: Complete ---
        p3 = tk.Frame(self._page_area, bg=PAGE_BG)
        self._complete_inner = tk.Frame(p3, bg=PAGE_BG)
        self._complete_inner.pack(fill="both", expand=True, padx=20, pady=24)

        self._complete_icon = tk.Label(self._complete_inner, text="", font=self._font_title, bg=PAGE_BG, fg=SUCCESS)
        self._complete_icon.pack(anchor="w")

        self._complete_title = tk.Label(self._complete_inner, text="完成 MicroClaw 安装向导",
                                         font=self._font_title, bg=PAGE_BG, fg=TEXT_COLOR, anchor="w", justify="left")
        self._complete_title.pack(fill="x", pady=(0, 10))

        self._complete_msg = tk.Label(
            self._complete_inner,
            text="安装程序已在您的电脑上完成 MicroClaw 的安装。点击“完成”退出安装程序。",
            font=self._font_body,
            bg=PAGE_BG,
            fg=TEXT_COLOR,
            justify="left",
            anchor="w",
            wraplength=560,
        )
        self._complete_msg.pack(fill="x")

        self._pages.append(p3)

    # ─────────────────────────────────────────────────────
    # Page navigation
    # ─────────────────────────────────────────────────────

    def _show_page(self, idx: int):
        for p in self._pages:
            p.place_forget()

        self._current_page = idx
        self._pages[idx].place(x=0, y=0, relwidth=1, relheight=1)
        self._update_header_for_page(idx)
        self._update_navigation()

    def _update_header_for_page(self, idx: int):
        if idx == 0:
            self._set_header(
                "许可协议",
                "请先阅读许可协议，然后再继续安装 MicroClaw。",
            )
        elif idx == 1:
            self._set_header(
                "选择目标位置",
                "请选择用于安装 MicroClaw 的目标文件夹。",
            )
        elif idx == 2:
            description = "请稍候，安装程序正在您的电脑上安装 MicroClaw。"
            if self._page2_title.cget("text") == "正在卸载":
                description = "请稍候，安装程序正在从您的电脑中移除 MicroClaw。"
            self._set_header(
                self._page2_title.cget("text"),
                description,
            )
        else:
            self._set_header(
                self._completion_header_title,
                self._completion_header_desc,
            )

    def _update_navigation(self):
        self._btn_back.config(state="normal" if self._current_page == 1 else "disabled")
        self._btn_cancel.grid()
        self._uninstall_btn.grid()

        if self._current_page == 0:
            self._btn_next.config(text="下一步 >", command=self._on_next, state="normal" if self._license_var.get() else "disabled")
            self._btn_cancel.config(text="取消", command=self._on_cancel, state="normal")
        elif self._current_page == 1:
            can_install = self._sandboxie_var.get() or self._sandboxie_already_installed
            self._btn_next.config(text="安装", command=self._on_start_install,
                                  state="normal" if can_install else "disabled")
            self._btn_cancel.config(text="取消", command=self._on_cancel, state="normal")
        elif self._current_page == 2:
            self._btn_back.config(state="disabled")
            self._btn_next.config(text="安装", command=self._on_start_install, state="disabled")
            self._btn_cancel.config(text="取消", command=self._on_cancel_install, state="normal")
            self._uninstall_btn.grid_remove()
        else:
            self._btn_back.config(state="disabled")
            self._btn_next.config(text="完成", command=self._on_finish, state="normal")
            self._btn_cancel.grid_remove()
            self._uninstall_btn.grid_remove()

    def _on_next(self):
        if self._current_page < len(self.PAGES) - 1:
            self._show_page(self._current_page + 1)

    def _on_back(self):
        if self._current_page > 0:
            self._show_page(self._current_page - 1)

    def _on_cancel(self):
        self.destroy()

    def _on_finish(self):
        """Handle '完成' button — close the installer."""
        self.destroy()

    def _on_cancel_install(self):
        if self._running:
            self._running = False
            self._btn_cancel.config(state="disabled", text="正在取消…")
            self._set_progress(self._progress["value"], "正在取消安装，请等待当前步骤完成…")

    # ─────────────────────────────────────────────────────
    # Config page actions
    # ─────────────────────────────────────────────────────

    def _browse_install_dir(self):
        d = filedialog.askdirectory(title="选择安装位置", initialdir=self._install_dir_var.get())
        if d:
            self._install_dir_var.set(d)

    def _on_sandboxie_toggled(self):
        """Update install button state when Sandboxie checkbox is toggled."""
        if self._current_page == 1:
            can_install = self._sandboxie_var.get() or self._sandboxie_already_installed
            self._btn_next.config(state="normal" if can_install else "disabled")

    def _on_skill_manager(self):
        preselected = self._selected_skills if self._selected_skills is not None else get_windows_skills()
        preselected_managed = (self._selected_managed_skills
                               if self._selected_managed_skills is not None
                               else get_windows_managed_skills())
        dialog = SkillManagerDialog(self, preselected=preselected,
                                    preselected_managed=preselected_managed)
        self.wait_window(dialog)
        if dialog.result is not None:
            self._selected_skills = dialog.result
            self._selected_managed_skills = dialog.managed_result
            nb = len(dialog.result)
            nm = len(dialog.managed_result) if dialog.managed_result else 0
            self._skill_status.config(text=f"已选择 {nb} 个内置技能，{nm} 个托管技能。")

    def _reset_progress_view(self, title: str, description: str, detail_title: str):
        self._page2_title.config(text=title)
        self._log_label.config(text=detail_title)
        self._install_step_label.config(text=description, fg=MUTED_TEXT)
        self._progress.config(mode="determinate")
        self._progress["value"] = 0
        self._progress_pct.config(text="0%")
        self._log_text.config(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.config(state="disabled")

    # ─────────────────────────────────────────────────────
    # Install
    # ─────────────────────────────────────────────────────

    def _on_start_install(self):
        if self._running:
            return
        self._running = True
        self._failed = False

        # Apply config from UI
        mirror_sel = self._mirror_var.get()
        if "tencent" in mirror_sel.lower():
            self.config.set("npm.registry", "http://mirrors.cloud.tencent.com/npm/")
        else:
            self.config.set("npm.registry", "https://registry.npmmirror.com")

        skills = self._selected_skills if self._selected_skills is not None else get_windows_skills()
        managed_skills = (self._selected_managed_skills
                          if self._selected_managed_skills is not None
                          else get_windows_managed_skills())
        self.config.set("skills.enable", True)
        self.config.set("skills.allowBundled", skills)
        self.config.set("skills.allowManaged", managed_skills)

        # Apply custom install directory
        install_dir = self._install_dir_var.get().strip()
        if install_dir:
            os.environ["OPENCLAW_NODE_DIR"] = install_dir

        # Reset page 2 to install mode
        self._reset_progress_view("正在安装", "正在准备安装...", "状态详情")

        # Switch to install page
        self._show_page(2)

        threading.Thread(target=self._install_thread, daemon=True).start()

    def _set_progress(self, pct: int, text: str):
        def _do():
            self._progress["value"] = pct
            self._progress_pct.config(text=f"{pct}%")
            self._install_step_label.config(text=text, fg=MUTED_TEXT)
        self.after(0, _do)

    def _append_log_line(self, line: str):
        def _do():
            self._log_text.config(state="normal")
            self._log_text.insert("end", line + "\n")
            self._log_text.see("end")
            self._log_text.config(state="disabled")
        self.after(0, _do)

    def _install_thread(self):
        log = self.logger

        # Re-read install dir (may have been changed)
        install_dir = self._install_dir_var.get().strip()
        if install_dir:
            os.environ["OPENCLAW_NODE_DIR"] = install_dir

        ws = WindowsSetup(self.config, log)

        # Tell WindowsSetup whether Sandboxie mode is enabled
        install_sandboxie = self._sandboxie_var.get()
        ws.sandboxie_enabled = install_sandboxie

        # Tell WindowsSetup whether to install weixin plugin
        install_weixin_plugin = self._weixin_plugin_var.get()
        ws.weixin_plugin_enabled = install_weixin_plugin

        steps = [
            (5,  "正在检查 Git...",              ws.ensure_git),
            (15, "正在检查 Node.js...",          ws.check_node_windows),
            (30, "正在安装 Node.js...",          ws.install_node_windows),
            (40, "正在配置 npm 镜像...",         ws.setup_npm_mirror),
            (50, "正在添加 Defender 排除项...",  ws.ensure_defender_exclusions),
        ]

        # ── Parallel group: openclaw + desktop + permissions + sandboxie ──
        # These have no dependencies on each other and can run concurrently.
        parallel_tasks: list[tuple[str, callable]] = []
        parallel_tasks.append(("安装 MicroClaw", ws.install_openclaw_windows))
        parallel_tasks.append(("安装桌面客户端", ws.install_desktop_client))
        if install_sandboxie:
            parallel_tasks.append(("安装 Sandboxie-Plus", ws.install_sandboxie))

        # ── After openclaw: warmup, PATH, config, plugin ──
        post_openclaw_steps = [
            (70, "正在优化启动缓存...",          ws.warmup_compile_cache),
            (75, "正在更新系统 PATH...",         ws.add_to_path),
            (80, "正在写入配置...",              ws.write_config),
        ]
        if install_weixin_plugin:
            post_openclaw_steps.append(
                (85, "正在安装插件...",           ws.install_weixin_plugin))

        # ── Final steps (after everything) ──
        final_steps = []
        if install_sandboxie:
            final_steps.append((88, "正在配置沙箱环境...", ws.configure_sandboxie_for_microclaw))
        final_steps.append((90, "正在安装权限管理工具...", ws.install_permissions_manager))
        final_steps.extend([
            (92, "正在创建桌面快捷方式...",      ws.create_desktop_shortcut),
            (94, "正在创建权限管理快捷方式...",  ws.create_permissions_shortcut),
            (97, "正在验证安装结果...",          self._verify),
        ])

        # Pre-flight
        try:
            ws.ensure_execution_policy()
        except Exception:
            pass
        try:
            ws._configure_git_https()
        except Exception:
            pass
        # Clean stale gateway lock files left by previous installs
        try:
            ws._clean_gateway_lock_files(log)
        except Exception:
            pass

        node_ok = False
        openclaw_skipped = False
        for pct, label, fn in steps:
            if not self._running:
                self._set_progress(pct, "安装已取消。")
                self.after(0, lambda: self._finish_fail("安装已取消。"))
                self._running = False
                return

            self._set_progress(pct, label)

            # Skip node install if already present
            if fn == ws.install_node_windows and node_ok:
                continue

            try:
                result = fn()
                if fn == ws.check_node_windows:
                    node_ok = bool(result)
                    continue

                if not result and fn not in (ws.check_node_windows, ws.run_onboard,
                                              ws.ensure_defender_exclusions):
                    self._finish_fail(label.replace("...", "") + "失败。")
                    self._running = False
                    return
            except Exception as e:
                log.error(f"{label} exception: {e}")
                if fn not in (ws.check_node_windows, ws.run_onboard,
                              ws.ensure_defender_exclusions):
                    self._finish_fail(label.replace("...", "") + "失败。")
                    self._running = False
                    return

        # ── Run parallel tasks: openclaw + desktop + permissions + sandboxie ──
        if not self._running:
            self._set_progress(55, "安装已取消。")
            self.after(0, lambda: self._finish_fail("安装已取消。"))
            self._running = False
            return

        # Check if openclaw already installed — if so, skip it in parallel
        try:
            openclaw_skipped = ws.check_openclaw_windows()
        except Exception:
            openclaw_skipped = False
        actual_parallel = [(n, f) for n, f in parallel_tasks
                           if not (openclaw_skipped and f == ws.install_openclaw_windows)]

        if actual_parallel:
            task_names = "、".join(name for name, _ in actual_parallel)
            self._set_progress(55, f"正在并行安装: {task_names}…")

            def _run_task(name_fn):
                name, fn = name_fn
                try:
                    return name, fn(), None
                except Exception as exc:
                    return name, False, exc

            openclaw_ok = openclaw_skipped
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(actual_parallel)) as pool:
                futures = {pool.submit(_run_task, t): t for t in actual_parallel}
                for future in concurrent.futures.as_completed(futures):
                    name, ok, exc = future.result()
                    if exc:
                        log.error(f"  {name} exception: {exc}")
                    elif not ok:
                        log.warn(f"  {name} 返回失败（非致命）")
                    if name == "安装 MicroClaw" and ok and not exc:
                        openclaw_ok = True

            # If openclaw failed, abort — downstream steps depend on it
            if not openclaw_ok:
                self._finish_fail("MicroClaw 安装失败。")
                self._running = False
                return

        # ── Post-openclaw sequential steps: warmup, PATH, config, plugin ──
        for pct, label, fn in post_openclaw_steps:
            if not self._running:
                self._set_progress(pct, "安装已取消。")
                self.after(0, lambda: self._finish_fail("安装已取消。"))
                self._running = False
                return

            self._set_progress(pct, label)
            try:
                result = fn()
                if not result and fn not in (ws.warmup_compile_cache,
                                              ws.ensure_defender_exclusions,
                                              ws.install_weixin_plugin):
                    self._finish_fail(label.replace("...", "") + "失败。")
                    self._running = False
                    return
            except Exception as e:
                log.error(f"{label} exception: {e}")

        # ── Final sequential steps ──
        for pct, label, fn in final_steps:
            if not self._running:
                self._set_progress(pct, "安装已取消。")
                self.after(0, lambda: self._finish_fail("安装已取消。"))
                self._running = False
                return

            self._set_progress(pct, label)
            try:
                fn()
            except Exception as e:
                log.error(f"{label} exception: {e}")

        self._running = False
        self._finish_ok()

    def _finish_ok(self):
        def _do():
            self._completion_header_title = "完成 MicroClaw 安装向导"
            self._completion_header_desc = "安装程序已在您的电脑上完成 MicroClaw 的安装。"
            self._set_progress(100, "安装完成。")
            self._complete_icon.config(text="", fg=SUCCESS)
            self._complete_title.config(text="完成 MicroClaw 安装向导", fg=TEXT_COLOR)
            msg = "安装程序已在您的电脑上完成 MicroClaw 的安装。点击“完成”退出安装程序。"
            if self._sandboxie_var.get() and WindowsSetup.is_sandboxie_installed():
                msg += "\n\n桌面快捷方式也已配置为可使用沙箱安全启动。"
            self._complete_msg.config(text=msg)
            self._show_page(3)
        self.after(0, _do)

    def _finish_fail(self, msg: str):
        def _do():
            self._failed = True
            self._completion_header_title = "安装失败"
            self._completion_header_desc = "安装程序未能成功完成安装。"
            self._complete_icon.config(text="", fg=ERROR)
            self._complete_title.config(text="MicroClaw 安装向导未能正常完成", fg=ERROR)
            self._complete_msg.config(text=f"{msg}\n\n请查看前面的状态详情后重试。")
            self._show_page(3)
            self._btn_next.config(text="重试", command=self._on_retry, state="normal")
            self._btn_cancel.grid()
            self._btn_cancel.config(text="关闭", command=self.destroy, state="normal")
        self.after(0, _do)

    def _on_retry(self):
        self._show_page(1)

    # ─────────────────────────────────────────────────────
    # Uninstall
    # ─────────────────────────────────────────────────────

    def _on_uninstall(self):
        if self._running:
            return
        if not messagebox.askyesno(
            "确认卸载",
            "确定要卸载 MicroClaw 及桌面客户端吗？\n\n此操作将停止所有服务并删除相关文件。",
            icon="warning",
        ):
            return
        self._running = True

        # Switch page 2 to uninstall mode
        self.title("卸载 - MicroClaw")
        self._reset_progress_view("正在卸载", "正在准备卸载...", "状态详情")

        self._show_page(2)
        self._btn_cancel.config(state="disabled")
        self._btn_next.config(text="卸载", state="disabled")

        threading.Thread(target=self._uninstall_thread, daemon=True).start()

    def _uninstall_thread(self):
        log = self.logger
        ws = WindowsSetup(self.config, log)

        steps = [
            (5,  "正在停止守护进程...",          ws._uninstall_stop_daemon),
            (12, "正在停止网关服务...",          ws._uninstall_stop_gateway),
            (20, "正在关闭桌面客户端...",        ws._uninstall_kill_desktop),
            (35, "正在执行 openclaw 卸载...",    ws._uninstall_openclaw),
            (50, "正在移除 npm 包...",          ws._uninstall_npm),
            (65, "正在清理 Node 环境...",       ws._uninstall_clean_node),
            (75, "正在清理官方客户端...",        ws._uninstall_clean_official),
            (82, "正在移除桌面客户端...",        ws._uninstall_clean_desktop),
            (87, "正在删除权限管理工具...",      ws._uninstall_clean_permissions),
            (90, "正在卸载 Sandboxie-Plus...",  ws._uninstall_sandboxie),
            (94, "正在清理配置文件...",          ws._uninstall_clean_config),
            (97, "正在删除快捷方式...",          ws._uninstall_clean_shortcuts),
        ]

        try:
            for pct, label, fn in steps:
                self._set_progress(pct, label)
                try:
                    fn()
                except Exception as e:
                    log.warn(f"{label} 异常: {e}")

            self._running = False
            log.success("卸载完成")
            self._finish_uninstall_ok()
        except Exception as e:
            log.error(f"卸载异常: {e}")
            self._running = False
            self._finish_uninstall_fail(str(e))

    def _finish_uninstall_ok(self):
        def _do():
            self._completion_header_title = "完成 MicroClaw 卸载向导"
            self._completion_header_desc = "安装程序已从您的电脑中移除 MicroClaw。"
            self._set_progress(100, "卸载完成。")
            self._complete_icon.config(text="", fg=SUCCESS)
            self._complete_title.config(text="MicroClaw 已成功移除", fg=TEXT_COLOR)
            self._complete_msg.config(text="安装程序已从您的电脑中移除 MicroClaw。点击“完成”退出安装程序。")
            self._show_page(3)
        self.after(0, _do)

    def _finish_uninstall_fail(self, msg: str):
        def _do():
            self._completion_header_title = "卸载失败"
            self._completion_header_desc = "安装程序未能完整移除 MicroClaw。"
            self._complete_icon.config(text="", fg=ERROR)
            self._complete_title.config(text="卸载过程未能正常完成", fg=ERROR)
            self._complete_msg.config(text=f"{msg}")
            self._show_page(3)
            self._btn_next.config(text="重试", command=self._on_uninstall, state="normal")
            self._btn_cancel.grid()
            self._btn_cancel.config(text="关闭", command=self.destroy, state="normal")
        self.after(0, _do)

    # ─────────────────────────────────────────────────────
    # Verify
    # ─────────────────────────────────────────────────────

    def _verify(self) -> bool:
        cmd = self._find_openclaw_cmd()
        if not cmd:
            return False
        install_dir = Path(self._install_dir_var.get().strip()) if self._install_dir_var.get().strip() else DEFAULT_NODE_DIR
        env = os.environ.copy()
        env["PATH"] = str(install_dir) + os.pathsep + env.get("PATH", "")
        api_key = self.config.get("model.api_key", "")
        if api_key:
            env["OPENCLAW_MODEL_API_KEY"] = api_key
        try:
            r = subprocess.run(
                cmd + ["--version"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=15, env=env, creationflags=0x08000000,
            )
            return r.returncode == 0 and bool(r.stdout.strip())
        except Exception:
            return False

    def _find_openclaw_cmd(self) -> list[str] | None:
        install_dir = Path(self._install_dir_var.get().strip()) if self._install_dir_var.get().strip() else DEFAULT_NODE_DIR
        for name in ("openclaw.cmd", "openclaw"):
            p = install_dir / name
            if p.exists():
                return [str(p)]
        found = shutil.which("openclaw")
        if found:
            return [found]
        npm_prefix = Path.home() / "AppData" / "Roaming" / "npm"
        for name in ("openclaw.cmd", "openclaw"):
            p = npm_prefix / name
            if p.exists():
                return [str(p)]
        return None

    # ─────────────────────────────────────────────────────
    # Resource loading
    # ─────────────────────────────────────────────────────

    def _load_logo(self, max_height: int = 128):
        import sys
        candidates = []
        if getattr(sys, 'frozen', False):
            candidates.append(Path(sys._MEIPASS) / "microclaw.png")
            candidates.append(Path(sys.executable).parent / "microclaw.png")
        candidates.append(Path(__file__).parent / "microclaw.png")
        for png in candidates:
            if png.exists():
                try:
                    img = tk.PhotoImage(file=str(png))
                    h = img.height()
                    if h > max_height:
                        factor = max(1, h // max_height)
                        img = img.subsample(factor, factor)
                    return img
                except Exception:
                    pass
        return None

    def _set_icon(self):
        import sys
        candidates = []
        if getattr(sys, 'frozen', False):
            candidates.append(Path(sys._MEIPASS) / "microclaw.ico")
            candidates.append(Path(sys.executable).parent / "microclaw.ico")
        candidates.append(Path(__file__).parent / "microclaw.ico")
        for ico in candidates:
            if ico.exists():
                try:
                    self.iconbitmap(str(ico))
                    return
                except Exception:
                    pass


# ═══════════════════════════════════════════════════════════════
# Entry point
# ═══════════════════════════════════════════════════════════════
def _ensure_admin():
    import ctypes, sys, os
    try:
        is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        is_admin = False
    if is_admin:
        return
    exe = sys.executable
    script = os.path.abspath(sys.argv[0])
    cwd = os.path.dirname(script)
    params = f'"{script}"'
    if sys.argv[1:]:
        params += " " + " ".join(f'"{a}"' for a in sys.argv[1:])
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, cwd, 1)
    if ret > 32:
        sys.exit(0)


if __name__ == "__main__":
    _setup_windows_taskbar()
    app = DeployerApp()
    if "--uninstall" in sys.argv:
        app.after(100, app._on_uninstall)
    app.mainloop()
