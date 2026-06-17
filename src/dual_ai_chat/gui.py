"""
Tkinter GUI（v2）
=================

布局：
  ┌──────────────────────────────────────────────────────┐
  │  顶栏：[模式] [设置] [历史] [清空] [导出] [测试] [状态]│
  ├──────────────────────┬───────────────────────────────┤
  │   AI A   (DeepSeek)  │   AI B   (MiniMax)            │
  │   [聊天显示区]       │   [聊天显示区]                │
  ├──────────────────────┴───────────────────────────────┤
  │  [输入框]                              [发送] [停止]  │
  └──────────────────────────────────────────────────────┘

新增能力（v2）：
  - 多轮对话上下文：每个 AI 各自维护历史（[system, user, assistant, ...]）
  - 历史持久化：SQLite，存到 ~/Library/Application Support/DualAIChat/
  - 导出 Markdown：把当前会话另存为 .md
  - 历史窗口：浏览/查看/重新加载/删除历史会话
"""
from __future__ import annotations

import datetime
import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog
from typing import List, Optional

from .api_client import APIError, ChatMessage, stream_chat
from .config import (
    AppConfig,
    ProviderConfig,
    load_config,
    save_config,
)
from .api_client import test_connection as _test_connection
from . import history as hist


# 主题配色
COLOR_BG = "#1e1e1e"
COLOR_PANEL = "#252526"
COLOR_TEXT = "#d4d4d4"
COLOR_USER = "#9cdcfe"
COLOR_AI_A = "#4ec9b0"
COLOR_AI_B = "#ce9178"
COLOR_ACCENT = "#007acc"
COLOR_ERR = "#f48771"
COLOR_META = "#888888"


class DualAIApp(tk.Tk):
    """主窗口。"""

    def __init__(self) -> None:
        super().__init__()
        self.title("Dual AI Chat · DeepSeek × MiniMax")
        self.geometry("1280x800")
        self.minsize(960, 600)
        self.configure(bg=COLOR_BG)

        self.config_data: AppConfig = load_config()
        self._cancel_flag = threading.Event()
        self._active_threads = 0
        self._stream_lock = threading.Lock()

        # 多轮对话上下文：每个 AI 一份 [ChatMessage, ...]
        self.history_a: List[ChatMessage] = []
        self.history_b: List[ChatMessage] = []
        # 当前会话 ID（每次新建会话时分配）
        self._conversation_id: Optional[int] = None
        self._ensure_conversation()

        self._build_ui()
        self._refresh_status("就绪")

    # ───────────────────────────────────────────── 会话
    def _ensure_conversation(self) -> None:
        if self._conversation_id is None:
            try:
                self._conversation_id = hist.new_conversation()
            except Exception as e:  # noqa: BLE001
                print(f"[warn] 无法初始化历史数据库：{e}", flush=True)
                self._conversation_id = None

    def _log(self, slot: str, role: str, content: str,
             model: Optional[str] = None) -> None:
        if self._conversation_id is None:
            return
        try:
            hist.add_message(self._conversation_id, slot, role, content, model)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] 写历史失败：{e}", flush=True)

    # ───────────────────────────────────────────── UI 构建
    def _build_ui(self) -> None:
        self._build_topbar()
        self._build_chat_area()
        self._build_input_area()

    def _build_topbar(self) -> None:
        bar = tk.Frame(self, bg=COLOR_PANEL, height=48)
        bar.pack(fill=tk.X, side=tk.TOP)
        bar.pack_propagate(False)

        tk.Label(bar, text="模式:", bg=COLOR_PANEL, fg=COLOR_TEXT,
                 font=("Helvetica", 11)).pack(side=tk.LEFT, padx=(12, 4))
        self.mode_var = tk.StringVar(value=self.config_data.mode)
        mode_frame = tk.Frame(bar, bg=COLOR_PANEL)
        mode_frame.pack(side=tk.LEFT, padx=4)
        tk.Radiobutton(mode_frame, text="并行",
                       variable=self.mode_var, value="parallel",
                       command=self._on_mode_change,
                       bg=COLOR_PANEL, fg=COLOR_TEXT, selectcolor=COLOR_BG,
                       activebackground=COLOR_PANEL,
                       activeforeground=COLOR_TEXT).pack(side=tk.LEFT)
        tk.Radiobutton(mode_frame, text="接力 A→B",
                       variable=self.mode_var, value="relay",
                       command=self._on_mode_change,
                       bg=COLOR_PANEL, fg=COLOR_TEXT, selectcolor=COLOR_BG,
                       activebackground=COLOR_PANEL,
                       activeforeground=COLOR_TEXT).pack(side=tk.LEFT)

        for text, cmd in (
            ("设置", self._open_settings),
            ("历史", self._open_history),
            ("新会话", self._new_conversation),
            ("清空面板", self._clear_chat),
            ("导出 MD", self._export_markdown),
            ("测试连接", self._test_both),
        ):
            tk.Button(bar, text=text, command=cmd,
                      bg=COLOR_PANEL, fg=COLOR_TEXT,
                      activebackground=COLOR_ACCENT,
                      relief=tk.FLAT, padx=10, pady=4
                      ).pack(side=tk.LEFT, padx=2, pady=8)

        self.status_var = tk.StringVar(value="就绪")
        tk.Label(bar, textvariable=self.status_var,
                 bg=COLOR_PANEL, fg=COLOR_ACCENT,
                 font=("Helvetica", 11, "bold")
                 ).pack(side=tk.RIGHT, padx=12)

    def _build_chat_area(self) -> None:
        wrap = tk.Frame(self, bg=COLOR_BG)
        wrap.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.panel_a = self._build_ai_panel(wrap, "A",
                                            self.config_data.providers["A"].name,
                                            COLOR_AI_A, side=tk.LEFT)
        tk.Frame(wrap, bg=COLOR_BG, width=8).pack(side=tk.LEFT, fill=tk.Y)
        self.panel_b = self._build_ai_panel(wrap, "B",
                                            self.config_data.providers["B"].name,
                                            COLOR_AI_B, side=tk.LEFT)

    def _build_ai_panel(self, parent, slot, name, color, side) -> tk.Frame:
        frame = tk.Frame(parent, bg=COLOR_PANEL)
        frame.pack(side=side, fill=tk.BOTH, expand=True)

        header = tk.Frame(frame, bg=COLOR_PANEL, height=32)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text=f"AI {slot}  ·  {name}",
                 bg=COLOR_PANEL, fg=color,
                 font=("Helvetica", 12, "bold"),
                 anchor=tk.W, padx=10
                 ).pack(side=tk.LEFT, fill=tk.Y)
        meta_var = tk.StringVar(value=self._meta_text(slot))
        setattr(self, f"_meta_{slot}", meta_var)
        tk.Label(header, textvariable=meta_var,
                 bg=COLOR_PANEL, fg=COLOR_META, font=("Helvetica", 9),
                 anchor=tk.E, padx=10
                 ).pack(side=tk.RIGHT, fill=tk.Y)

        text = scrolledtext.ScrolledText(
            frame, wrap=tk.WORD, bg=COLOR_BG, fg=COLOR_TEXT,
            insertbackground=COLOR_TEXT,
            font=("Menlo", 12), relief=tk.FLAT, bd=0,
            state=tk.DISABLED, padx=10, pady=10,
        )
        text.pack(fill=tk.BOTH, expand=True)
        text.tag_config("user", foreground=COLOR_USER)
        text.tag_config("ai", foreground=color)
        text.tag_config("relay", foreground=COLOR_AI_B)
        text.tag_config("err", foreground=COLOR_ERR)
        text.tag_config("meta", foreground=COLOR_META)
        return frame

    def _build_input_area(self) -> None:
        wrap = tk.Frame(self, bg=COLOR_PANEL, height=140)
        wrap.pack(fill=tk.X, side=tk.BOTTOM)
        wrap.pack_propagate(False)

        self.input_text = tk.Text(
            wrap, height=4, bg=COLOR_BG, fg=COLOR_TEXT,
            insertbackground=COLOR_TEXT, font=("Menlo", 12),
            relief=tk.FLAT, bd=0, padx=10, pady=8,
        )
        self.input_text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.input_text.bind("<Return>", self._on_enter_key)

        btn_bar = tk.Frame(wrap, bg=COLOR_PANEL, height=40)
        btn_bar.pack(fill=tk.X, side=tk.BOTTOM)
        btn_bar.pack_propagate(False)

        self.send_btn = tk.Button(btn_bar, text="发送 (Enter)",
                                  command=self._on_send,
                                  bg=COLOR_ACCENT, fg="white",
                                  activebackground="#1188dd",
                                  relief=tk.FLAT, padx=18, pady=4)
        self.send_btn.pack(side=tk.RIGHT, padx=8, pady=4)
        self.stop_btn = tk.Button(btn_bar, text="停止",
                                  command=self._on_stop,
                                  bg="#a1260d", fg="white",
                                  activebackground="#c1361d",
                                  relief=tk.FLAT, padx=18, pady=4,
                                  state=tk.DISABLED)
        self.stop_btn.pack(side=tk.RIGHT, padx=4, pady=4)

    # ───────────────────────────────────────────── 工具
    def _meta_text(self, slot) -> str:
        p = self.config_data.providers[slot]
        n = len([m for m in (self.history_a if slot == "A" else self.history_b)
                 if m.role != "system"])
        return f"{p.model}  ·  上下文 {n} 条"

    def _refresh_meta(self) -> None:
        if hasattr(self, "_meta_A"):
            self._meta_A.set(self._meta_text("A"))
            self._meta_B.set(self._meta_text("B"))

    def _refresh_status(self, text: str) -> None:
        self.status_var.set(text)

    def _text_widget(self, panel: tk.Frame) -> scrolledtext.ScrolledText:
        return panel.winfo_children()[1]

    def _append(self, panel, content: str, tag="ai", nl_before=False) -> None:
        tw = self._text_widget(panel)
        tw.configure(state=tk.NORMAL)
        if nl_before and tw.index("end-1c") != "1.0":
            tw.insert(tk.END, "\n", "")
        tw.insert(tk.END, content, tag)
        tw.see(tk.END)
        tw.configure(state=tk.DISABLED)

    def _append_header(self, panel, label: str, tag="ai") -> None:
        tw = self._text_widget(panel)
        tw.configure(state=tk.NORMAL)
        if tw.index("end-1c") != "1.0":
            tw.insert(tk.END, "\n", "")
        tw.insert(tk.END, f"{label}\n", tag)
        tw.see(tk.END)
        tw.configure(state=tk.DISABLED)

    def _clear_panel(self, panel) -> None:
        tw = self._text_widget(panel)
        tw.configure(state=tk.NORMAL)
        tw.delete("1.0", tk.END)
        tw.configure(state=tk.DISABLED)

    # ───────────────────────────────────────────── 事件
    def _on_enter_key(self, event):
        if event.state & 0x0001:
            return None
        self._on_send()
        return "break"

    def _on_mode_change(self) -> None:
        self.config_data.mode = self.mode_var.get()
        save_config(self.config_data)

    def _on_send(self) -> None:
        user_text = self.input_text.get("1.0", tk.END).strip()
        if not user_text:
            return
        if self._active_threads > 0:
            messagebox.showinfo("提示", "上一次请求还在进行中，请先停止或等待完成。")
            return

        for panel in (self.panel_a, self.panel_b):
            self._append_header(panel, f"👤  你：\n{user_text}", "user")
        self._log("user", "user", user_text)

        self.input_text.delete("1.0", tk.END)
        self._cancel_flag.clear()
        self.send_btn.configure(state=tk.DISABLED)
        self.stop_btn.configure(state=tk.NORMAL)

        if self.config_data.mode == "parallel":
            self._run_parallel(user_text)
        else:
            self._run_relay(user_text)

    def _on_stop(self) -> None:
        self._cancel_flag.set()
        self._refresh_status("正在停止…")

    def _on_stream_progress(self, panel, delta, full) -> None:
        self.after(0, lambda: self._append(panel, delta, "ai", nl_before=False))

    def _on_stream_done(self, panel, full) -> None:
        def _do():
            with self._stream_lock:
                self._active_threads -= 1
                if self._active_threads <= 0:
                    self._active_threads = 0
                    self.send_btn.configure(state=tk.NORMAL)
                    self.stop_btn.configure(state=tk.DISABLED)
                    self._refresh_status("就绪")
        self.after(0, _do)

    def _on_stream_error(self, panel, err) -> None:
        self.after(0, lambda: self._append(panel, f"\n[错误] {err}", "err",
                                           nl_before=False))

    # ───────────────────────────────────────────── 模式：并行
    def _run_parallel(self, user_text: str) -> None:
        self._refresh_status("并行思考中…")
        # 推入两侧上下文
        for slot, hist_list in (("A", self.history_a), ("B", self.history_b)):
            hist_list.append(ChatMessage("user", user_text))
        self._refresh_meta()

        self._active_threads = 2
        for slot, panel in (("A", self.panel_a), ("B", self.panel_b)):
            provider = self.config_data.providers[slot]
            if not provider.enabled:
                self._append_header(panel,
                                    f"🤖  AI {slot} · {provider.name}（已禁用，跳过）",
                                    "meta")
                # 禁用方不参与本轮，把刚 append 的 user 也弹掉
                hist_list = self.history_a if slot == "A" else self.history_b
                if hist_list and hist_list[-1].role == "user":
                    hist_list.pop()
                with self._stream_lock:
                    self._active_threads -= 1
                continue
            self._append_header(panel, f"🤖  AI {slot} · {provider.name}：", "ai")
            self._start_stream(panel, provider, slot)

        if self._active_threads == 0:
            self.send_btn.configure(state=tk.NORMAL)
            self.stop_btn.configure(state=tk.DISABLED)
            self._refresh_status("就绪")

    def _start_stream(self, panel, provider: ProviderConfig,
                      slot: str, *, messages: Optional[List[ChatMessage]] = None,
                      system_prompt: Optional[str] = None) -> None:
        if messages is None:
            base = self.history_a if slot == "A" else self.history_b
            sys_p = system_prompt or self.config_data.system_prompt
            messages = [ChatMessage("system", sys_p)] + list(base)

        t = threading.Thread(
            target=self._stream_worker,
            args=(panel, provider, slot, messages),
            daemon=True,
        )
        t.start()

    def _stream_worker(self, panel, provider: ProviderConfig,
                       slot: str, messages: List[ChatMessage]) -> None:
        collected = {"full": ""}

        def on_progress(delta, full):
            collected["full"] = full
            self._on_stream_progress(panel, delta, full)

        def on_error(msg):
            self._on_stream_error(panel, msg)
            # 失败时回滚最后那条 user（避免污染下一轮上下文）
            hist_list = self.history_a if slot == "A" else self.history_b
            with self._stream_lock:
                if hist_list and hist_list[-1].role == "user":
                    hist_list.pop()
            with self._stream_lock:
                self._active_threads = max(0, self._active_threads - 1)
                if self._active_threads == 0:
                    self.after(0, lambda: (
                        self.send_btn.configure(state=tk.NORMAL),
                        self.stop_btn.configure(state=tk.DISABLED),
                        self._refresh_status("就绪"),
                    ))

        def on_done(full, usage):
            self._on_stream_done(panel, full)
            # 写入该 AI 自己的历史
            if slot == "A":
                self.history_a.append(ChatMessage("assistant", full))
            else:
                self.history_b.append(ChatMessage("assistant", full))
            self._log(slot, "assistant", full, provider.model)
            self.after(0, self._refresh_meta)

        try:
            stream_chat(
                provider, messages,
                temperature=self.config_data.temperature,
                max_tokens=self.config_data.max_tokens,
                on_progress=on_progress,
                on_error=on_error,
                on_done=on_done,
                cancel_check=self._cancel_flag.is_set,
            )
        except APIError:
            pass
        except Exception as e:  # noqa: BLE001
            on_error(f"未捕获异常：{type(e).__name__}: {e}")

    # ───────────────────────────────────────────── 模式：接力
    def _run_relay(self, user_text: str) -> None:
        """
        接力模式：
          1) 先问 AI A
          2) A 答完，把 [原问题, A 的回答] 包成一段评审指令，单独问 AI B
          3) B 的上下文不与并行模式共享（接力作为一次性任务）
        """
        self._refresh_status("接力 · AI A 思考中…")
        # AI A 用并行式历史
        self.history_a.append(ChatMessage("user", user_text))
        self._refresh_meta()
        self._active_threads = 1
        pa = self.config_data.providers["A"]
        pb = self.config_data.providers["B"]
        self._append_header(self.panel_a, f"🤖  AI A · {pa.name}：", "ai")

        def on_a_done(full: str, usage):
            self._on_stream_done(self.panel_a, full)
            self.history_a.append(ChatMessage("assistant", full))
            self._log("A", "assistant", full, pa.model)
            if self._cancel_flag.is_set():
                return
            # 接力第二轮：AI B（独立上下文）
            self._refresh_status("接力 · AI B 评审中…")
            self._active_threads = 1
            self._append_header(self.panel_b,
                                f"🤖  AI B · {pb.name}（评审 AI A 的回答）：",
                                "relay")
            relay_sys = ("你是一位严谨的评审专家。"
                         "对 AI A 的回答先简要评审，再给出你的最终回答。")
            relay_user = (
                f"## 用户问题\n{user_text}\n\n"
                f"## AI A 的回答\n{full}\n\n"
                f"请先简要评审，然后给出你的最终回答。"
            )
            self._log("relay", "user", relay_user, None)

            def on_b_done(b_full, b_usage):
                self._on_stream_done(self.panel_b, b_full)
                self._log("B", "assistant", b_full, pb.model)
                self._refresh_meta()

            def on_b_error(msg):
                self._on_stream_error(self.panel_b, msg)
                with self._stream_lock:
                    self._active_threads = 0
                self.after(0, lambda: (
                    self.send_btn.configure(state=tk.NORMAL),
                    self.stop_btn.configure(state=tk.DISABLED),
                    self._refresh_status("就绪"),
                ))

            def on_b_progress(delta, full):
                self._on_stream_progress(self.panel_b, delta, full)

            t = threading.Thread(
                target=self._relay_b_worker,
                args=(pb, relay_sys, relay_user, on_b_progress, on_b_error, on_b_done),
                daemon=True,
            )
            t.start()

        def on_a_error(msg):
            self._on_stream_error(self.panel_a, msg)
            # 失败时回滚最后那条 user
            if self.history_a and self.history_a[-1].role == "user":
                self.history_a.pop()
            with self._stream_lock:
                self._active_threads = 0
            self.after(0, lambda: (
                self.send_btn.configure(state=tk.NORMAL),
                self.stop_btn.configure(state=tk.DISABLED),
                self._refresh_status("就绪"),
            ))

        def on_a_progress(delta, full):
            self._on_stream_progress(self.panel_a, delta, full)

        t = threading.Thread(
            target=self._a_worker,
            args=(pa, on_a_progress, on_a_error, on_a_done),
            daemon=True,
        )
        t.start()

    def _a_worker(self, provider, on_progress, on_error, on_done):
        sys_p = self.config_data.system_prompt
        messages = [ChatMessage("system", sys_p)] + list(self.history_a)
        try:
            stream_chat(
                provider, messages,
                temperature=self.config_data.temperature,
                max_tokens=self.config_data.max_tokens,
                on_progress=on_progress,
                on_error=on_error,
                on_done=on_done,
                cancel_check=self._cancel_flag.is_set,
            )
        except APIError:
            pass
        except Exception as e:  # noqa: BLE001
            on_error(f"未捕获异常：{type(e).__name__}: {e}")

    def _relay_b_worker(self, provider, sys_p, user_text,
                        on_progress, on_error, on_done):
        messages = [ChatMessage("system", sys_p),
                    ChatMessage("user", user_text)]
        try:
            stream_chat(
                provider, messages,
                temperature=self.config_data.temperature,
                max_tokens=self.config_data.max_tokens,
                on_progress=on_progress,
                on_error=on_error,
                on_done=on_done,
                cancel_check=self._cancel_flag.is_set,
            )
        except APIError:
            pass
        except Exception as e:  # noqa: BLE001
            on_error(f"未捕获异常：{type(e).__name__}: {e}")

    # ───────────────────────────────────────────── 顶栏功能
    def _clear_chat(self) -> None:
        self._clear_panel(self.panel_a)
        self._clear_panel(self.panel_b)
        # 注意：清空面板不删除历史；用「新会话」才会重开 conversation_id

    def _new_conversation(self) -> None:
        if not messagebox.askyesno("新会话",
                                   "开始新会话？\n（当前面板会清空，"
                                   "旧对话已保存在「历史」里可随时查看）"):
            return
        self.history_a.clear()
        self.history_b.clear()
        self._clear_panel(self.panel_a)
        self._clear_panel(self.panel_b)
        self._conversation_id = None
        self._ensure_conversation()
        self._refresh_meta()
        self._refresh_status("新会话已开启")

    def _test_both(self) -> None:
        def work():
            for slot, panel in (("A", self.panel_a), ("B", self.panel_b)):
                p = self.config_data.providers[slot]
                if not p.api_key:
                    self._append_header(panel,
                                        f"[测试]  {p.name}：缺少 API Key",
                                        "err")
                    continue
                self._append_header(panel,
                                    f"[测试]  {p.name} ({p.model})…", "meta")
                result = _test_connection(p, timeout=15.0)
                tag = "meta" if result.startswith("OK") else "err"
                self._append(panel, f" → {result}\n", tag, nl_before=False)
        threading.Thread(target=work, daemon=True).start()

    def _export_markdown(self) -> None:
        if self._conversation_id is None:
            messagebox.showinfo("提示", "当前没有可导出的会话。")
            return
        try:
            content = hist.export_to_markdown(self._conversation_id)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("导出失败", str(e))
            return
        if not content:
            messagebox.showinfo("提示", "当前会话为空。")
            return
        default_name = f"dual_ai_chat_{datetime.datetime.now():%Y%m%d_%H%M%S}.md"
        path = filedialog.asksaveasfilename(
            title="导出为 Markdown",
            defaultextension=".md",
            initialfile=default_name,
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        except OSError as e:
            messagebox.showerror("保存失败", str(e))
            return
        messagebox.showinfo("已导出", f"已保存到：\n{path}")

    def _open_settings(self) -> None:
        SettingsDialog(self, self.config_data, on_save=self._on_settings_save)

    def _on_settings_save(self, new_cfg: AppConfig) -> None:
        self.config_data = new_cfg
        save_config(self.config_data)
        self.mode_var.set(self.config_data.mode)
        self._refresh_meta()
        messagebox.showinfo("已保存",
                            "配置已保存到 ~/.dual_ai_config.json（权限 0600）。")

    def _open_history(self) -> None:
        HistoryDialog(self)


# ───────────────────────────────────────────── 设置弹窗
class SettingsDialog(tk.Toplevel):

    def __init__(self, parent: DualAIApp, cfg: AppConfig, on_save):
        super().__init__(parent)
        self.title("设置")
        self.configure(bg=COLOR_BG)
        self.transient(parent)
        self.grab_set()
        self.geometry("780x720")
        self.cfg = cfg
        self.on_save = on_save

        notebook = ttk.Notebook(self)
        notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.entries_a, self.entries_b = {}, {}
        self._build_provider_tab(notebook, "AI A · DeepSeek", "A",
                                 self.entries_a, cfg.providers["A"])
        self._build_provider_tab(notebook, "AI B · MiniMax", "B",
                                 self.entries_b, cfg.providers["B"])
        self._build_global_tab(notebook)

        bar = tk.Frame(self, bg=COLOR_PANEL, height=48)
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        bar.pack_propagate(False)
        tk.Button(bar, text="取消", command=self.destroy,
                  bg=COLOR_PANEL, fg=COLOR_TEXT, relief=tk.FLAT,
                  padx=16, pady=6).pack(side=tk.RIGHT, padx=8, pady=8)
        tk.Button(bar, text="保存", command=self._save,
                  bg=COLOR_ACCENT, fg="white", relief=tk.FLAT,
                  padx=16, pady=6).pack(side=tk.RIGHT, padx=4, pady=8)

    def _labeled_entry(self, parent, label, default="", show=None,
                       width=50) -> tk.Entry:
        row = tk.Frame(parent, bg=COLOR_PANEL)
        row.pack(fill=tk.X, padx=10, pady=4)
        tk.Label(row, text=label, bg=COLOR_PANEL, fg=COLOR_TEXT,
                 width=14, anchor=tk.W).pack(side=tk.LEFT)
        e = tk.Entry(row, bg=COLOR_BG, fg=COLOR_TEXT,
                     insertbackground=COLOR_TEXT, relief=tk.FLAT,
                     width=width, show=show)
        e.insert(0, default)
        e.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        return e

    def _build_provider_tab(self, notebook, title, slot, entries, provider):
        frame = tk.Frame(notebook, bg=COLOR_PANEL)
        notebook.add(frame, text=title)
        entries["name"] = self._labeled_entry(frame, "显示名称", provider.name)
        entries["base_url"] = self._labeled_entry(frame, "Base URL", provider.base_url)
        entries["api_key"] = self._labeled_entry(frame, "API Key", provider.api_key, show="•")
        entries["model"] = self._labeled_entry(frame, "模型名", provider.model)
        var = tk.BooleanVar(value=provider.enabled)
        entries["enabled"] = var
        tk.Checkbutton(frame, text="启用此 AI",
                       variable=var, bg=COLOR_PANEL, fg=COLOR_TEXT,
                       selectcolor=COLOR_BG,
                       activebackground=COLOR_PANEL,
                       activeforeground=COLOR_TEXT
                       ).pack(anchor=tk.W, padx=10, pady=6)
        tk.Button(frame, text="测试连接",
                  command=lambda: self._test_one(slot),
                  bg=COLOR_ACCENT, fg="white", relief=tk.FLAT,
                  padx=12, pady=4).pack(anchor=tk.W, padx=10, pady=6)
        result_var = tk.StringVar(value="")
        result_label = tk.Label(frame, textvariable=result_var,
                                bg=COLOR_PANEL, fg=COLOR_META,
                                wraplength=700, justify=tk.LEFT, anchor=tk.W)
        result_label.pack(fill=tk.X, padx=10, pady=4)
        entries["_test_result_var"] = result_var

    def _test_one(self, slot):
        entries = self.entries_a if slot == "A" else self.entries_b
        result_var: tk.StringVar = entries["_test_result_var"]
        tmp = ProviderConfig(
            name=entries["name"].get().strip() or f"AI {slot}",
            base_url=entries["base_url"].get().strip(),
            api_key=entries["api_key"].get().strip(),
            model=entries["model"].get().strip(),
        )
        result_var.set("测试中…")

        def work():
            r = _test_connection(tmp, timeout=15.0)
            self.after(0, lambda: result_var.set(r))

        threading.Thread(target=work, daemon=True).start()

    def _build_global_tab(self, notebook):
        frame = tk.Frame(notebook, bg=COLOR_PANEL)
        notebook.add(frame, text="全局")
        tk.Label(frame, text="System Prompt:", bg=COLOR_PANEL, fg=COLOR_TEXT,
                 anchor=tk.W).pack(fill=tk.X, padx=10, pady=(10, 0))
        sp = tk.Text(frame, height=6, bg=COLOR_BG, fg=COLOR_TEXT,
                     insertbackground=COLOR_TEXT, relief=tk.FLAT,
                     font=("Menlo", 11), wrap=tk.WORD)
        sp.insert("1.0", self.cfg.system_prompt)
        sp.pack(fill=tk.X, padx=10, pady=4)
        self.global_sp = sp

        row = tk.Frame(frame, bg=COLOR_PANEL)
        row.pack(fill=tk.X, padx=10, pady=4)
        tk.Label(row, text="Temperature", bg=COLOR_PANEL, fg=COLOR_TEXT,
                 width=14, anchor=tk.W).pack(side=tk.LEFT)
        temp_var = tk.DoubleVar(value=self.cfg.temperature)
        tk.Scale(row, from_=0.0, to=2.0, resolution=0.1, orient=tk.HORIZONTAL,
                 variable=temp_var, bg=COLOR_PANEL, fg=COLOR_TEXT,
                 troughcolor=COLOR_BG, highlightthickness=0
                 ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        self.global_temp = temp_var

        row = tk.Frame(frame, bg=COLOR_PANEL)
        row.pack(fill=tk.X, padx=10, pady=4)
        tk.Label(row, text="Max Tokens", bg=COLOR_PANEL, fg=COLOR_TEXT,
                 width=14, anchor=tk.W).pack(side=tk.LEFT)
        max_var = tk.IntVar(value=self.cfg.max_tokens)
        tk.Spinbox(row, from_=64, to=32768, increment=64,
                   textvariable=max_var, bg=COLOR_BG, fg=COLOR_TEXT,
                   relief=tk.FLAT, buttonbackground=COLOR_PANEL
                   ).pack(side=tk.LEFT, padx=6)
        self.global_max = max_var

    def _save(self):
        new_cfg = AppConfig.default()
        for slot, entries, default in (
            ("A", self.entries_a, new_cfg.providers["A"]),
            ("B", self.entries_b, new_cfg.providers["B"]),
        ):
            new_cfg.providers[slot].name = entries["name"].get().strip() or default.name
            new_cfg.providers[slot].base_url = entries["base_url"].get().strip() or default.base_url
            new_cfg.providers[slot].api_key = entries["api_key"].get().strip()
            new_cfg.providers[slot].model = entries["model"].get().strip() or default.model
            new_cfg.providers[slot].enabled = bool(entries["enabled"].get())
        new_cfg.system_prompt = self.global_sp.get("1.0", tk.END).strip() or "你是一个有帮助的助手。"
        new_cfg.temperature = float(self.global_temp.get())
        new_cfg.max_tokens = int(self.global_max.get())
        new_cfg.mode = self.cfg.mode
        self.on_save(new_cfg)
        self.destroy()


# ───────────────────────────────────────────── 历史窗口
class HistoryDialog(tk.Toplevel):

    def __init__(self, parent: DualAIApp):
        super().__init__(parent)
        self.title("历史会话")
        self.configure(bg=COLOR_BG)
        self.transient(parent)
        self.grab_set()
        self.geometry("720x520")
        self.parent_app = parent

        tk.Label(self, text="历史会话（双击查看）",
                 bg=COLOR_PANEL, fg=COLOR_TEXT,
                 font=("Helvetica", 11, "bold"),
                 anchor=tk.W, padx=10, pady=6
                 ).pack(fill=tk.X)

        # 列表
        list_frame = tk.Frame(self, bg=COLOR_BG)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        self.tree = ttk.Treeview(list_frame,
                                 columns=("started", "n"),
                                 show="headings",
                                 selectmode="browse")
        self.tree.heading("started", text="开始时间")
        self.tree.heading("n", text="消息数")
        self.tree.column("started", width=320, anchor=tk.W)
        self.tree.column("n", width=80, anchor=tk.E)
        sb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<Double-1>", self._on_view)

        # 底部按钮
        bar = tk.Frame(self, bg=COLOR_PANEL, height=44)
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        bar.pack_propagate(False)
        tk.Button(bar, text="查看", command=lambda: self._on_view(None),
                  bg=COLOR_ACCENT, fg="white", relief=tk.FLAT,
                  padx=12, pady=4).pack(side=tk.LEFT, padx=8, pady=8)
        tk.Button(bar, text="导出 MD",
                  command=self._on_export,
                  bg=COLOR_PANEL, fg=COLOR_TEXT, relief=tk.FLAT,
                  padx=12, pady=4).pack(side=tk.LEFT, padx=4, pady=8)
        tk.Button(bar, text="删除", command=self._on_delete,
                  bg=COLOR_PANEL, fg=COLOR_ERR, relief=tk.FLAT,
                  padx=12, pady=4).pack(side=tk.LEFT, padx=4, pady=8)
        tk.Button(bar, text="清空全部", command=self._on_clear_all,
                  bg=COLOR_PANEL, fg=COLOR_ERR, relief=tk.FLAT,
                  padx=12, pady=4).pack(side=tk.LEFT, padx=4, pady=8)
        tk.Button(bar, text="关闭", command=self.destroy,
                  bg=COLOR_PANEL, fg=COLOR_TEXT, relief=tk.FLAT,
                  padx=12, pady=4).pack(side=tk.RIGHT, padx=8, pady=8)

        self._refresh()

    def _refresh(self):
        self.tree.delete(*self.tree.get_children())
        try:
            rows = hist.list_conversations()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("错误", f"无法读取历史：{e}", parent=self)
            return
        for r in rows:
            started = datetime.datetime.fromtimestamp(r["started_at"])
            self.tree.insert("", tk.END, iid=str(r["id"]),
                             values=(started.strftime("%Y-%m-%d %H:%M:%S"),
                                     r["n"]))

    def _selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            return None
        return int(sel[0])

    def _on_view(self, _event):
        cid = self._selected_id()
        if cid is None:
            return
        try:
            rows = hist.get_messages(cid)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("错误", str(e), parent=self)
            return
        if not rows:
            messagebox.showinfo("空会话", "该会话没有消息。", parent=self)
            return
        body = "\n\n".join(
            f"[{m['slot']} · {m['role']}"
            + (f" · {m['model']}" if m["model"] else "")
            + f"]\n{m['content']}"
            for m in rows
        )
        ViewTextDialog(self, "查看会话", body)

    def _on_export(self):
        cid = self._selected_id()
        if cid is None:
            return
        try:
            content = hist.export_to_markdown(cid)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("错误", str(e), parent=self)
            return
        if not content:
            messagebox.showinfo("提示", "会话为空。", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="导出为 Markdown",
            defaultextension=".md",
            initialfile=f"conversation_{cid}.md",
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        except OSError as e:
            messagebox.showerror("保存失败", str(e), parent=self)

    def _on_delete(self):
        cid = self._selected_id()
        if cid is None:
            return
        if not messagebox.askyesno("确认", f"删除会话 #{cid}？", parent=self):
            return
        try:
            hist.delete_conversation(cid)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("错误", str(e), parent=self)
            return
        self._refresh()

    def _on_clear_all(self):
        if not messagebox.askyesno("危险操作",
                                   "清空全部历史？此操作不可撤销。",
                                   parent=self):
            return
        try:
            hist.clear_all()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("错误", str(e), parent=self)
            return
        self._refresh()


class ViewTextDialog(tk.Toplevel):
    """只读弹窗，展示一段文本。"""
    def __init__(self, parent, title, body):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=COLOR_BG)
        self.transient(parent)
        self.geometry("720x520")
        tw = scrolledtext.ScrolledText(self, wrap=tk.WORD,
                                       bg=COLOR_BG, fg=COLOR_TEXT,
                                       font=("Menlo", 11), relief=tk.FLAT,
                                       padx=10, pady=10)
        tw.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        tw.insert("1.0", body)
        tw.configure(state=tk.DISABLED)
        tk.Button(self, text="关闭", command=self.destroy,
                  bg=COLOR_PANEL, fg=COLOR_TEXT, relief=tk.FLAT,
                  padx=12, pady=4).pack(side=tk.RIGHT, padx=8, pady=8)
