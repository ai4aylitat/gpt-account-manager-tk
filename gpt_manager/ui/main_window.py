#!/usr/bin/env python3
"""主界面：左右分栏。左=账号树+对话列表，右=对话上下文。"""
import os, sys, json, threading, time, tkinter as tk
from tkinter import ttk, messagebox, simpledialog, scrolledtext

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from gpt_manager.core.account import AccountManager, Account
from gpt_manager.core.codex_client import CodexClient


class MainWindow:
    def __init__(self, root):
        self.root = root
        self.root.title("GPT Account Manager")
        self.root.geometry("1280x760")
        self.mgr = AccountManager()
        self.current_account = None
        self.current_thread = None
        self.busy = False
        self._client_cache = {}  # account_id -> CodexClient（复用，缓存模型）

        self._build_ui()
        self._refresh_tree()

    def _build_ui(self):
        # 顶部工具栏
        top = ttk.Frame(self.root, padding=(8, 6))
        top.pack(fill=tk.X)
        ttk.Button(top, text="新建账号登录", command=self.on_new_account).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="打开浏览器", command=self.on_open_browser).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="关闭浏览器", command=self.on_close_browser).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="刷新", command=self._refresh_tree).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="更新模型", command=self.on_refresh_models).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="刷新订阅/额度", command=self.on_refresh_info).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="删除对话", command=self.on_delete_chat).pack(side=tk.LEFT, padx=3)
        self.status = ttk.Label(top, text="就绪", foreground="green")
        self.status.pack(side=tk.RIGHT, padx=8)

        # 左右分栏
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        left = ttk.Frame(paned, width=320)
        paned.add(left, weight=1)
        right = ttk.Frame(paned)
        paned.add(right, weight=3)

        # 左：树
        ttk.Label(left, text="账号 / 对话", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W, pady=(4, 2))
        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.tree.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.tag_configure("account", font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("chat", font=("Segoe UI", 9))

        # 右：上下文
        hdr = ttk.Frame(right)
        hdr.pack(fill=tk.X)
        self.chat_title = ttk.Label(hdr, text="选择一个对话，或新建对话", font=("Segoe UI", 11, "bold"))
        self.chat_title.pack(side=tk.LEFT, pady=4)
        self.model_var = tk.StringVar()
        self.model_combo = ttk.Combobox(hdr, textvariable=self.model_var, state="readonly", width=22)
        self.model_combo.pack(side=tk.RIGHT, padx=3)
        ttk.Button(hdr, text="新对话", command=self.on_new_chat).pack(side=tk.RIGHT, padx=3)

        self.context = scrolledtext.ScrolledText(right, wrap=tk.WORD, font=("Segoe UI", 10))
        self.context.pack(fill=tk.BOTH, expand=True)
        self.context.tag_configure("user", foreground="#1a73e8")
        self.context.tag_configure("assistant", foreground="#202124")
        self.context.tag_configure("info", foreground="#888888")

        inp = ttk.Frame(right)
        inp.pack(fill=tk.X, pady=(4, 0))
        self.entry = ttk.Entry(inp)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)
        self.entry.bind("<Return>", lambda e: self.on_send())
        ttk.Button(inp, text="发送", command=self.on_send).pack(side=tk.RIGHT, padx=4)

    def _set_status(self, text, color="green"):
        self.status.config(text=text, foreground=color)
        self.root.update_idletasks()

    def _get_client(self, acc, refresh=True):
        """复用 CodexClient 实例，避免每次重新查 model/list。"""
        c = self._client_cache.get(acc.account_id)
        if c is None:
            c = acc.client()
            self._client_cache[acc.account_id] = c
        elif refresh:
            c.refresh_state()
        return c

    def _refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        accounts = self.mgr.list_accounts()
        if not accounts:
            self.tree.insert("", tk.END, text="（无账号，点新建账号登录）", values=("empty",), tags=("chat",))
            return
        for acc in accounts:
            tag = f" [{acc.plan_display()}]" if acc.plan_type else ""
            node = self.tree.insert("", tk.END, text=f"👤 {acc.display_name} ({acc.email}){tag}",
                                    values=("account", acc.account_id), tags=("account",), open=True)
            for chat in sorted(acc.list_chats(), key=lambda c: c.get("updated_at", ""), reverse=True):
                self.tree.insert(node, tk.END, text=f"💬 {chat['title'][:40]}",
                                 values=("chat", acc.account_id, chat["thread_id"]), tags=("chat",))

    def on_tree_select(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        if not vals:
            return
        if vals[0] == "account":
            self.current_account = self.mgr.get(vals[1])
            self.current_thread = None
            self.chat_title.config(text=f"账号：{self.current_account.email} — 选择对话或新建")
            self._update_model_combo(self.current_account)
            self._show_account_info(self.current_account)
        elif vals[0] == "chat":
            acc = self.mgr.get(vals[1])
            if self.current_account is None or acc.account_id != self.current_account.account_id:
                self.current_account = acc
                self._update_model_combo(acc)
            self.current_thread = vals[2]
            self._show_chat()

    def _show_account_info(self, acc):
        self.context.delete("1.0", tk.END)
        self.context.insert(tk.END, f"账号：{acc.email}\n", "info")
        self.context.insert(tk.END, f"档案目录：{acc.dir}\n", "info")
        self.context.insert(tk.END, f"登录态：{'已登录' if acc.logged_in else '未登录'}\n", "info")
        self.context.insert(tk.END, f"对话数：{len(acc.list_chats())}\n", "info")
        if acc.logged_in:
            info = acc.info() or {}
            if info.get("ok"):
                plan = info.get("plan", {})
                sub = plan.get("subscription_plan") or ""
                active = plan.get("has_active_subscription")
                self.context.insert(tk.END,
                    f"订阅等级：{acc.plan_display()} ({acc.plan_type})"
                    f"{' | ' + sub if sub else ''}"
                    f" | 有效订阅: {active}\n", "info")
                self.context.insert(tk.END, f"额度：{acc.quota_summary()}\n", "info")
                self.context.insert(tk.END, f"信息更新于：{info.get('fetched_at','')}\n", "info")
            else:
                self.context.insert(tk.END, "订阅/额度：未缓存，点「刷新订阅/额度」抓取\n", "info")
            models = acc.list_models()
            if models:
                names = ', '.join(m['model'] for m in models)
                self.context.insert(tk.END, f"可用模型（{len(models)}，点「更新模型」刷新）：{names}\n", "info")
            else:
                self.context.insert(tk.END, "可用模型：未缓存，点「更新模型」抓取\n", "info")

    def _append_info(self, text):
        self.context.insert(tk.END, text, "info")

    def _update_model_combo(self, acc):
        """用持久化模型列表更新下拉框。"""
        models = acc.list_models()
        names = [m["model"] for m in models]
        self.model_combo["values"] = names
        if names:
            default = acc.default_model()
            self.model_var.set(default if default in names else names[0])
        else:
            self.model_var.set("")

    def on_refresh_models(self):
        """手动从服务端抓取模型列表并持久化。"""
        if not self.current_account:
            messagebox.showinfo("提示", "先选一个已登录账号")
            return
        acc = self.current_account
        self._set_status("更新模型中...", "orange")
        def worker():
            try:
                models = acc.refresh_models()
                self.root.after(0, lambda: self._after_models(acc, models))
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("更新失败", err))
        threading.Thread(target=worker, daemon=True).start()

    def _after_models(self, acc, models):
        self._set_status(f"已更新 {len(models)} 个模型", "green")
        self._update_model_combo(acc)
        if self.current_account and self.current_account.account_id == acc.account_id:
            self._show_account_info(acc)

    def on_refresh_info(self):
        """协议获取订阅等级 + 额度（wham/usage + accounts/check）。"""
        if not self.current_account or not self.current_account.logged_in:
            messagebox.showinfo("提示", "先选一个已登录账号")
            return
        acc = self.current_account
        self._set_status("获取订阅/额度...", "orange")
        def worker():
            try:
                info = acc.refresh_info()
                self.root.after(0, lambda: self._after_info(acc, info))
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("获取失败", err))
        threading.Thread(target=worker, daemon=True).start()

    def _after_info(self, acc, info):
        if info.get("ok"):
            self._set_status(f"订阅={acc.plan_display()} 额度={acc.quota_summary()}", "green")
        else:
            self._set_status(f"获取失败：{info.get('error','')}", "red")
        if self.current_account and self.current_account.account_id == acc.account_id:
            self._show_account_info(acc)

    def _show_chat(self):
        if not self.current_account or not self.current_thread:
            return
        chat = self.current_account.get_chat(self.current_thread)
        if not chat:
            return
        self.chat_title.config(text=chat["title"])
        self.context.delete("1.0", tk.END)
        for m in chat["messages"]:
            tag = "user" if m["role"] == "user" else "assistant"
            self.context.insert(tk.END, f"{'你' if tag=='user' else 'ChatGPT'}：{m['content']}\n\n", tag)
        self.context.see(tk.END)

    def on_new_account(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("新建账号登录")
        dlg.geometry("480x260")
        ttk.Label(dlg, text="邮箱：").pack(anchor=tk.W, padx=10, pady=(10, 2))
        e_email = ttk.Entry(dlg, width=55); e_email.pack(padx=10)
        ttk.Label(dlg, text="密码：").pack(anchor=tk.W, padx=10, pady=(6, 2))
        e_pw = ttk.Entry(dlg, width=55, show="*"); e_pw.pack(padx=10)
        ttk.Label(dlg, text="2FA 密钥（Base32）：").pack(anchor=tk.W, padx=10, pady=(6, 2))
        e_totp = ttk.Entry(dlg, width=55); e_totp.pack(padx=10)
        mode = tk.StringVar(value="fury")
        f = ttk.Frame(dlg); f.pack(pady=8)
        ttk.Radiobutton(f, text="Fury 登录（有界面，稳定）", variable=mode, value="fury").pack(side=tk.LEFT, padx=8)
        ttk.Radiobutton(f, text="纯脚本登录（实验）", variable=mode, value="pure").pack(side=tk.LEFT, padx=8)

        def do_login():
            email, pw, totp = e_email.get().strip(), e_pw.get(), e_totp.get().strip()
            if not all([email, pw, totp]):
                messagebox.showwarning("缺字段", "邮箱、密码、2FA 密钥都要填")
                return
            dlg.destroy()
            aid = AccountManager.make_account_id(email)
            acc = self.mgr.get(aid)
            self._set_status("登录中...", "orange")
            def worker():
                try:
                    if mode.get() == "fury":
                        ok = self.mgr.login_fury(acc, email, pw, totp, log=lambda s: self.root.after(0, lambda: self._set_status(s, "orange")))
                    else:
                        ok = self.mgr.login_pure(acc, email, pw, totp, log=lambda s: self.root.after(0, lambda: self._set_status(s, "orange")))
                    self.root.after(0, lambda: self._after_login(acc, ok))
                except Exception as e:
                    self.root.after(0, lambda err=str(e): messagebox.showerror("登录失败", err))
            threading.Thread(target=worker, daemon=True).start()

        ttk.Button(dlg, text="登录", command=do_login).pack(pady=8)

    def _after_login(self, acc, ok):
        if ok:
            self._set_status("登录成功，档案已保存，浏览器已关闭", "green")
            self._refresh_tree()
            self.current_account = acc
            self._update_model_combo(acc)
            self._show_account_info(acc)
        else:
            self._set_status("登录未完成", "red")

    def on_open_browser(self):
        if not self.current_account:
            messagebox.showinfo("提示", "先从左侧选一个账号")
            return
        url = "https://chatgpt.com"
        if self.current_thread:
            url = f"https://chatgpt.com/local/{self.current_thread}"
        self._set_status("打开浏览器...", "orange")
        def worker():
            port, proc = self.mgr.launch_browser(self.current_account, url)
            self.root.after(0, lambda: self._set_status(f"浏览器已打开 CDP {port}", "green"))
        threading.Thread(target=worker, daemon=True).start()

    def on_close_browser(self):
        self.mgr.close_browsers()
        self._set_status("浏览器已关闭", "green")

    def on_new_chat(self):
        if not self.current_account or not self.current_account.logged_in:
            messagebox.showinfo("提示", "先选一个已登录账号")
            return
        msg = simpledialog.askstring("新对话", "输入第一条消息：", parent=self.root)
        if not msg:
            return
        self._send_message(msg, new_thread=True)

    def on_send(self):
        msg = self.entry.get().strip()
        if not msg:
            return
        if not self.current_account or not self.current_thread:
            messagebox.showinfo("提示", "先选一个对话，或点新对话")
            return
        self.entry.delete(0, tk.END)
        self._send_message(msg, new_thread=False)

    def _send_message(self, msg, new_thread):
        if self.busy:
            return
        self.busy = True
        self._set_status("发送中...", "orange")
        acc = self.current_account
        tid = None if new_thread else self.current_thread

        model = self.model_var.get().strip() or None
        def worker():
            try:
                c = self._get_client(acc)
                result = c.chat(msg, thread_id=tid, model=model, on_delta=lambda d: None)
                new_tid = result["thread_id"]
                acc.append_message(new_tid, "user", msg)
                acc.append_message(new_tid, "assistant", result["reply"] or f"[状态: {result['status']}]")
                acc.save_chat(new_tid, acc.get_chat(new_tid)["messages"],
                              title=msg[:30] if new_thread else None)
                self.root.after(0, lambda: self._after_send(new_tid, result))
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("发送失败", err))
            finally:
                self.root.after(0, lambda: setattr(self, "busy", False))

        threading.Thread(target=worker, daemon=True).start()

    def _after_send(self, tid, result):
        self.current_thread = tid
        self._set_status(f"完成：{result['status']}", "green")
        self._refresh_tree()
        self._show_chat()
        # 选中新对话节点
        def select():
            for item in self.tree.get_children():
                for child in self.tree.get_children(item):
                    if self.tree.item(child, "values")[-1] == tid:
                        self.tree.selection_set(child)
                        return
        self.root.after(100, select)

    def on_delete_chat(self):
        if not self.current_account or not self.current_thread:
            return
        if messagebox.askyesno("确认", "删除这个对话档案？"):
            self.current_account.delete_chat(self.current_thread)
            self.current_thread = None
            self.context.delete("1.0", tk.END)
            self._refresh_tree()
            self._set_status("对话已删除", "green")
