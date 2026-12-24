#!/usr/bin/env python3
"""Account & Profile Studio (Modular) 入口。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REQUIRED = [
    ("websocket", "websocket-client"),
    ("playwright", "playwright"),
    ("pyotp", "pyotp"),
]


def check_deps():
    import importlib.util
    missing = [pip for mod, pip in REQUIRED if importlib.util.find_spec(mod) is None]
    if not missing:
        return True
    print(f"当前解释器: {sys.executable}")
    print(f"缺少依赖: {', '.join(missing)}")
    print("修复方式（任选其一）:")
    print("  1) 用 Python 3.12 运行: "
          r"C:\Users\kkos-leo\AppData\Local\Programs\Python\Python312\python.exe main.py")
    print(f"  2) 安装: {sys.executable} -m pip install -r requirements.txt")
    return False


if __name__ == "__main__":
    if not check_deps():
        sys.exit(1)
    # 启动检测 Fury；缺失时自动安装到项目同目录 fury/
    from core.fury_profile import ensure_fury
    if not ensure_fury():
        print("[Fury] 安装失败，浏览器功能不可用；协议功能仍可使用")
    import tkinter as tk
    from ui.main_window import MainWindow
    root = tk.Tk()
    app = MainWindow(root)
    root.mainloop()
