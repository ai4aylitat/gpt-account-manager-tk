#!/usr/bin/env python3
"""GPT Account Manager (Tkinter) 入口。

运行: python main.py
"""
import os, sys, tkinter as tk
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gpt_manager.ui.main_window import MainWindow

if __name__ == "__main__":
    root = tk.Tk()
    app = MainWindow(root)
    root.mainloop()
