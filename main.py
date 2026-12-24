#!/usr/bin/env python3
"""GPT Account Manager (Tkinter) 入口。

运行: python main.py
建议用 Python 3.12（依赖 websocket-client / playwright / pyotp）。
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REQUIRED = [
    ("websocket", "websocket-client"),
    ("playwright", "playwright"),
    ("pyotp", "pyotp"),
]


def check_deps():
    """启动前检查依赖；缺依赖时打印可执行指引并退出。"""
    import importlib.util
    missing = [pip for mod, pip in REQUIRED if importlib.util.find_spec(mod) is None]
    if not missing:
        return True
    print(f"当前解释器: {sys.executable}")
    print(f"缺少依赖: {', '.join(missing)}")
    print()
    print("修复方式（任选其一）:")
    print(f"  1) 用 Python 3.12 运行: "
          r"C:\Users\kkos-leo\AppData\Local\Programs\Python\Python312\python.exe main.py")
    print(f"  2) 为当前解释器安装: {sys.executable} -m pip install -r requirements.txt")
    return False


if __name__ == "__main__":
    if not check_deps():
        sys.exit(1)
    import tkinter as tk
    from gpt_manager.ui.main_window import MainWindow
    root = tk.Tk()
    app = MainWindow(root)
    root.mainloop()
