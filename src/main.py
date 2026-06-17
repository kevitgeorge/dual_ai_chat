"""
Dual AI Chat
============

一个运行在 Intel Mac (x86_64) 上的桌面 GUI 程序，可同时接入两个 AI 大模型
（默认：DeepSeek 与 MiniMax，均为 OpenAI 兼容协议）。

功能：
  1. 并行模式：同一问题同时发给两个 AI，回复并排显示
  2. 接力模式：先让 AI A 回答，再把 A 的回答丢给 AI B 去评/改/补充

启动：  python3 src/main.py
打包：  pyinstaller --windowed --name "DualAIChat" src/main.py
"""

import sys

# macOS 上必须先设置 Tk 的外观，再 import tkinter
try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    print("错误：本机未安装 Tkinter。\n"
          "macOS 请安装 python.org 的官方 Python（自带 Tkinter）。",
          file=sys.stderr)
    sys.exit(1)


def main() -> int:
    from dual_ai_chat.gui import DualAIApp
    app = DualAIApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
