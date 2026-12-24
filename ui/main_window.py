#!/usr/bin/env python3
"""模块化界面：左栏 Profile → Account → Chat 树，右栏上下文。"""
import os, sys, threading, tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog, scrolledtext

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import Manager
from core.node_info import current_node, migration_hint, format_node


class MainWindow:
    def __init__(self, root):
        self.root = root
        root.title("Account & Profile Studio (Modular)")
        root.geometry("1320x780")
        self.mgr = Manager()
        self.sel = None  # ("profile", pid) | ("account", type, aid) | ("chat", type, aid, tid)
        self.busy = False
        self._clients = {}
        self._build_ui()
        self._refresh_tree()

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=(8, 6))
        top.pack(fill=tk.X)
        buttons = [
            ("新建 Profile", self.on_new_profile),
            ("导出 Profile", self.on_export_profile),
            ("导入 Profile", self.on_import_profile),
            ("打开浏览器", self.on_open_browser),
            ("关闭浏览器", self.on_close_browser),
            ("新建账号", self.on_new_account),
            ("更新模型", self.on_refresh_models),
            ("刷新订阅/额度", self.on_refresh_info),
            ("新对话", self.on_new_chat),
            ("删除", self.on_delete),
        ]
        for text, cmd in buttons:
            ttk.Button(top, text=text, command=cmd).pack(side=tk.LEFT, padx=2)
        self.status = ttk.Label(top, text="就绪", foreground="green")
        self.status.pack(side=tk.RIGHT, padx=8)

        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        left = ttk.Frame(paned, width=420)
        paned.add(left, weight=1)
        right = ttk.Frame(paned)
        paned.add(right, weight=3)

        ttk.Label(left, text="Profile → 账号 → 对话", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W, pady=(4, 2))
        self.tree = ttk.Treeview(left, show="tree")
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.tree.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.tag_configure("profile", font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("account", font=("Segoe UI", 9))
        self.tree.tag_configure("chat", font=("Segoe UI", 9))

        hdr = ttk.Frame(right)
        hdr.pack(fill=tk.X)
        self.title = ttk.Label(hdr, text="选择节点", font=("Segoe UI", 11, "bold"))
        self.title.pack(side=tk.LEFT, pady=4)
        self.model_var = tk.StringVar()
        self.model_combo = ttk.Combobox(hdr, textvariable=self.model_var, state="readonly", width=22)
        self.model_combo.pack(side=tk.RIGHT, padx=3)
        self.context = scrolledtext.ScrolledText(right, wrap=tk.WORD, font=("Segoe UI", 10))
        self.context.pack(fill=tk.BOTH, expand=True)
        self.context.tag_configure("user", foreground="#1a73e8")
        self.context.tag_configure("assistant", foreground="#202124")
        self.context.tag_configure("info", foreground="#666666")
        self.context.tag_configure("warn", foreground="#c62828")

        inp = ttk.Frame(right)
        inp.pack(fill=tk.X, pady=(4, 0))
        self.entry = ttk.Entry(inp)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)
        self.entry.bind("<Return>", lambda e: self.on_send())
        ttk.Button(inp, text="发送", command=self.on_send).pack(side=tk.RIGHT, padx=4)

    def _set(self, s, color="green"):
        self.status.config(text=s, foreground=color)
        self.root.update_idletasks()

    def _refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        profiles = self.mgr.list_profiles()
        accounts = self.mgr.list_accounts()
        grouped = {}
        orphan = []
        for a in accounts:
            if a.profile_id and any(p.profile_id == a.profile_id for p in profiles):
                grouped.setdefault(a.profile_id, []).append(a)
            else:
                orphan.append(a)

        for p in profiles:
            hints = p.hints_for_current_node()
            mark = " ⚠" if hints else ""
            pid = self.tree.insert("", tk.END,
                text=f"🖥 {p.profile_id} (seed={p.seed}){mark}",
                values=("profile", p.profile_id), tags=("profile",), open=True)
            self.tree.insert(pid, tk.END, text=f"   节点: {p.node_summary}",
                             values=("node", p.profile_id), tags=("chat",))
            for a in grouped.get(p.profile_id, []):
                self._add_account(pid, a)
        if orphan:
            oid = self.tree.insert("", tk.END, text="📦 无 Profile 账号（协议/导入）",
                                   values=("group",), tags=("profile",), open=True)
            for a in orphan:
                self._add_account(oid, a)

    def _add_account(self, parent, a):
        plan = ""
        plugin = self.mgr.plugin(a.account_type)
        if plugin and plugin.supports_info_probe:
            info = plugin.info(a)
            pt = info.get("plan", {}).get("plan_type")
            if pt: plan = f" [{pt}]"
        aid = self.tree.insert(parent, tk.END,
            text=f"👤 [{a.account_type}] {a.display_name}{plan}",
            values=("account", a.account_type, a.account_id), tags=("account",), open=True)
        for c in sorted(a.list_chats(), key=lambda x: x.get("updated_at", ""), reverse=True):
            self.tree.insert(aid, tk.END, text=f"💬 {c['title'][:40]}",
                values=("chat", a.account_type, a.account_id, c["thread_id"]), tags=("chat",))

    def on_select(self, event=None):
        sel = self.tree.selection()
        if not sel: return
        self.sel = self.tree.item(sel[0], "values")
        if not self.sel: return
        kind = self.sel[0]
        self.context.delete("1.0", tk.END)
        self.model_combo["values"] = []
        self.model_var.set("")
        if kind == "profile":
            self._show_profile(self.sel[1])
        elif kind == "account":
            self._show_account(self.sel[1], self.sel[2])
        elif kind == "chat":
            self._update_model_combo(self.mgr.get_account(self.sel[1], self.sel[2]))
            self._show_chat(self.sel[1], self.sel[2], self.sel[3])
        else:
            self.title.config(text="Profile → 账号 → 对话")

    def _show_profile(self, pid):
        p = self.mgr.get_profile(pid)
        self.title.config(text=f"Profile: {pid}")
        self.context.insert(tk.END, f"Profile ID: {pid}\n", "info")
        self.context.insert(tk.END, f"标签: {p.config.get('label','')}\n", "info")
        self.context.insert(tk.END, f"seed: {p.seed}  (固定，迁移不变)\n", "info")
        self.context.insert(tk.END, f"persona: {p.config.get('persona_name','')}  (随档案打包)\n", "info")
        self.context.insert(tk.END, f"CDP: {p.config.get('cdp_port')}\n", "info")
        self.context.insert(tk.END, f"当前节点: {p.node_summary}\n", "info")
        hints = p.hints_for_current_node()
        if hints:
            self.context.insert(tk.END, "\n[节点迁移提示]\n", "warn")
            for h in hints:
                self.context.insert(tk.END, f"  • {h}\n", "warn")
            self.context.insert(tk.END, "  建议在指向原节点后再打开此 profile。\n", "warn")
        accts = self.mgr.accounts_for_profile(pid)
        self.context.insert(tk.END, f"\n绑定账号 ({len(accts)}): "
                            + ", ".join(f"[{a.account_type}]{a.email}" for a in accts) + "\n", "info")
        self.context.insert(tk.END, "\n导出 zip 可在另一台电脑导入，指纹与节点记录一并保留。\n", "info")

    def _show_account(self, t, aid):
        a = self.mgr.get_account(t, aid)
        plugin = self.mgr.plugin(t)
        self.title.config(text=f"账号: {a.email}  [{plugin.display_name}]")
        self.context.insert(tk.END, f"类型: {a.account_type} ({plugin.display_name})\n", "info")
        self.context.insert(tk.END, f"账号 ID: {aid}\n", "info")
        self.context.insert(tk.END, f"邮箱: {a.email}\n", "info")
        self.context.insert(tk.END, f"登录态: {'已登录' if a.logged_in else '未登录'}\n", "info")
        self.context.insert(tk.END, f"绑定 Profile: {a.profile_id or '无（纯协议/导入）'}\n", "info")
        self.context.insert(tk.END, f"对话数: {len(a.list_chats())}\n", "info")
        if plugin.supports_info_probe and a.logged_in:
            info = plugin.info(a)
            if info.get("ok"):
                self.context.insert(tk.END, f"订阅等级: {plugin.plan_display(a)} | "
                                    f"额度: {plugin.quota_summary(a)}\n", "info")
                self.context.insert(tk.END, f"信息更新于: {info.get('fetched_at','')}\n", "info")
            else:
                self.context.insert(tk.END, "订阅/额度: 点「刷新订阅/额度」抓取\n", "info")
        models = plugin.list_models(a)
        self.context.insert(tk.END, "可用模型: " + (", ".join(m["model"] for m in models) if models else "未缓存") + "\n", "info")

    def _update_model_combo(self, a):
        plugin = self.mgr.plugin(a.account_type)
        names = [m["model"] for m in plugin.list_models(a)]
        self.model_combo["values"] = names
        self.model_var.set(plugin.default_model(a) or (names[0] if names else ""))

    def _show_chat(self, t, aid, tid):
        a = self.mgr.get_account(t, aid)
        chat = a.get_chat(tid)
        if not chat: return
        self.title.config(text=chat["title"])
        for m in chat["messages"]:
            tag = "user" if m["role"] == "user" else "assistant"
            self.context.insert(tk.END, f"{'你' if tag=='user' else '助手'}：{m['content']}\n\n", tag)
        self.context.see(tk.END)

    # ---- Profile 操作 ----
    def on_new_profile(self):
        pid = simpledialog.askstring("新建 Profile", "Profile ID：", parent=self.root)
        if not pid: return
        label = simpledialog.askstring("标签", "备注（可留空）：", parent=self.root)
        p = self.mgr.create_profile(pid, label=label)
        self._refresh_tree()
        self._set(f"已创建 {pid} seed={p.seed} 节点={p.node_summary}")

    def on_export_profile(self):
        pid = self._selected_profile_id()
        if not pid: return
        dest = filedialog.asksaveasfilename(defaultextension=".zip", initialfile=f"{pid}_profile.zip")
        if dest:
            self.mgr.export_profile(pid, dest)
            self._set(f"已导出 {dest}")

    def on_import_profile(self):
        src = filedialog.askopenfilename(filetypes=[("Zip", "*.zip")])
        if not src: return
        p = self.mgr.import_profile(src)
        self._refresh_tree()
        self._set(f"已导入 {p.profile_id}，节点={p.node_summary}")

    def _selected_profile_id(self):
        if self.sel and self.sel[0] in ("profile", "node"):
            return self.sel[1]
        return None

    def _selected_account(self):
        if self.sel and self.sel[0] == "account":
            return self.mgr.get_account(self.sel[1], self.sel[2])
        if self.sel and self.sel[0] == "chat":
            return self.mgr.get_account(self.sel[1], self.sel[2])
        return None

    def on_open_browser(self):
        acc = self._selected_account()
        pid = self._selected_profile_id()
        if not acc and not pid:
            messagebox.showinfo("提示", "选一个 Profile 或已绑定 Profile 的账号")
            return
        target = acc or pid
        hints = self.mgr.node_hints(pid if pid else acc.profile_id)
        if hints:
            msg = "节点与档案记录不一致：\n" + "\n".join("• " + h for h in hints) + "\n\n仍要打开吗？"
            if not messagebox.askyesno("节点提示", msg):
                return
        self._set("打开浏览器...", "orange")
        def worker():
            try:
                port, _ = self.mgr.launch_browser(target, check_ip=False)
                self.root.after(0, lambda: self._set(f"浏览器已打开 CDP {port}", "green"))
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("打开失败", err))
        threading.Thread(target=worker, daemon=True).start()

    def on_close_browser(self):
        close_browsers()
        self._set("浏览器已关闭")

    # ---- 账号操作 ----
    def on_new_account(self):
        types = list(self.mgr.plugins().keys())
        dlg = tk.Toplevel(self.root)
        dlg.title("新建账号登录")
        dlg.geometry("480x320")
        ttk.Label(dlg, text="账号类型：").pack(anchor=tk.W, padx=10, pady=(10, 2))
        tv = tk.StringVar(value=types[0] if types else "gpt")
        ttk.Combobox(dlg, textvariable=tv, values=types, state="readonly").pack(padx=10, fill=tk.X)
        ttk.Label(dlg, text="邮箱：").pack(anchor=tk.W, padx=10, pady=(6, 2))
        e_email = ttk.Entry(dlg, width=55); e_email.pack(padx=10)
        ttk.Label(dlg, text="密码：").pack(anchor=tk.W, padx=10, pady=(6, 2))
        e_pw = ttk.Entry(dlg, width=55, show="*"); e_pw.pack(padx=10)
        ttk.Label(dlg, text="2FA 密钥（Base32）：").pack(anchor=tk.W, padx=10, pady=(6, 2))
        e_totp = ttk.Entry(dlg, width=55); e_totp.pack(padx=10)
        ttk.Label(dlg, text="绑定 Profile ID（留空=按邮箱自动创建）：").pack(anchor=tk.W, padx=10, pady=(6, 2))
        e_pid = ttk.Entry(dlg, width=55); e_pid.pack(padx=10)

        def go():
            t, email, pw, totp, pid = tv.get(), e_email.get().strip(), e_pw.get(), e_totp.get().strip(), e_pid.get().strip()
            if not all([t, email, pw, totp]):
                messagebox.showwarning("缺字段", "类型/邮箱/密码/2FA 都要填"); return
            dlg.destroy()
            self._set("登录中...", "orange")
            def worker():
                try:
                    acc, ok = self.mgr.create_account(t, {"email": email, "password": pw, "totp_secret": totp},
                                                      profile_id=pid or None,
                                                      log=lambda s: self.root.after(0, lambda: self._set(s, "orange")))
                    self.root.after(0, lambda: self._after_login(acc, ok))
                except Exception as e:
                    self.root.after(0, lambda err=str(e): messagebox.showerror("登录失败", err))
            threading.Thread(target=worker, daemon=True).start()
        ttk.Button(dlg, text="登录", command=go).pack(pady=8)

    def _after_login(self, acc, ok):
        self._refresh_tree()
        self._set("登录成功，档案已保存，浏览器已关闭" if ok else "登录未完成", "green" if ok else "red")

    def on_refresh_models(self):
        acc = self._selected_account()
        if not acc: return
        plugin = self.mgr.plugin(acc.account_type)
        self._set("更新模型...", "orange")
        def worker():
            try:
                models = plugin.refresh_models(acc)
                self.root.after(0, lambda: self._set(f"已更新 {len(models)} 个模型"))
                self.root.after(0, self._refresh_tree)
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("更新失败", err))
        threading.Thread(target=worker, daemon=True).start()

    def on_refresh_info(self):
        acc = self._selected_account()
        if not acc: return
        plugin = self.mgr.plugin(acc.account_type)
        self._set("获取订阅/额度...", "orange")
        def worker():
            try:
                info = plugin.refresh_info(acc)
                self.root.after(0, lambda: self._set(
                    f"订阅={plugin.plan_display(acc)} 额度={plugin.quota_summary(acc)}", "green" if info.get("ok") else "red"))
                self.root.after(0, self._refresh_tree)
                self.root.after(0, lambda: self._show_account(acc.account_type, acc.account_id))
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("获取失败", err))
        threading.Thread(target=worker, daemon=True).start()

    # ---- 对话 ----
    def on_new_chat(self):
        acc = self._selected_account()
        if not acc or not acc.logged_in:
            messagebox.showinfo("提示", "先选一个已登录账号"); return
        msg = simpledialog.askstring("新对话", "输入第一条消息：", parent=self.root)
        if msg: self._send_message(msg, new_thread=True)

    def on_send(self):
        msg = self.entry.get().strip()
        if not msg: return
        acc = self._selected_account()
        if not acc or not (self.sel and self.sel[0] == "chat"):
            messagebox.showinfo("提示", "先选一个对话，或点「新对话」"); return
        self.entry.delete(0, tk.END)
        self._send_message(msg, new_thread=False)

    def _send_message(self, msg, new_thread):
        if self.busy: return
        acc = self._selected_account()
        tid = None if new_thread else self.sel[3]
        model = self.model_var.get().strip() or None
        self.busy = True
        self._set("发送中...", "orange")
        def worker():
            try:
                result = self.mgr.chat(acc.account_type, acc.account_id, msg, thread_id=tid, model=model)
                self.root.after(0, lambda: self._after_send(acc, result))
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("发送失败", err))
            finally:
                self.root.after(0, lambda: setattr(self, "busy", False))
        threading.Thread(target=worker, daemon=True).start()

    def _after_send(self, acc, result):
        tid = result["thread_id"]
        self._set(f"完成：{result['status']}", "green")
        self._refresh_tree()
        self.sel = ("chat", acc.account_type, acc.account_id, tid)
        self._show_chat(acc.account_type, acc.account_id, tid)
        def select():
            for item in self.tree.get_children():
                for child in self.tree.get_children(item):
                    for leaf in self.tree.get_children(child):
                        if self.tree.item(leaf, "values")[-1] == tid:
                            self.tree.selection_set(leaf); return
        self.root.after(100, select)

    def on_delete(self):
        if not self.sel: return
        kind = self.sel[0]
        if kind in ("profile", "node"):
            pid = self.sel[1]
            if messagebox.askyesno("确认", f"删除 Profile {pid}？"):
                self.mgr.delete_profile(pid)
                self._refresh_tree()
        elif kind == "account":
            if messagebox.askyesno("确认", "删除账号及其对话？"):
                self.mgr.delete_account(self.sel[1], self.sel[2])
                self._refresh_tree()
        elif kind == "chat":
            acc = self.mgr.get_account(self.sel[1], self.sel[2])
            if messagebox.askyesno("确认", "删除对话？"):
                acc.delete_chat(self.sel[3])
                self._refresh_tree()
