#!/usr/bin/env python3
"""Fury 指纹浏览器档案底层（模块化平台基座）。

一个 profile = 自包含目录，可复制到另一台电脑：
  data/profiles/<profile_id>/
    ├── config.json        # seed / cdp_port / persona_rel / geo
    ├── node.json          # 节点记录（IP/国家/城市/时区/代理）+ 使用历史
    ├── persona.json       # 设备画像副本
    ├── profile/           # Fury --user-data-dir
    ├── state.json         # storage_state() 导出
    └── fingerprint.json   # 实测指纹基线
"""
import os, sys, json, time, hashlib, shutil, subprocess, urllib.request

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FURY_HOME = os.environ.get("FURY_HOME", os.path.join(PROJECT_ROOT, "fury"))
DEFAULT_AGENT = os.environ.get("FURY_AGENT", os.path.join(FURY_HOME, "install", "fury-agent.exe"))
DEFAULT_PERSONA = os.environ.get("FURY_PERSONA", os.path.join(FURY_HOME, "persona.json"))
DEFAULT_PROXY = "http://127.0.0.1:7897"
DEFAULT_URL = "https://chatgpt.com/"

from .node_info import current_node, migration_hint, format_node


def fury_status():
    """检测 Fury 是否就绪，返回 (ok, message)。"""
    missing = []
    if not os.path.exists(DEFAULT_AGENT):
        missing.append(f"fury-agent.exe ({DEFAULT_AGENT})")
    if not os.path.exists(DEFAULT_PERSONA):
        missing.append(f"persona.json ({DEFAULT_PERSONA})")
    if not os.path.exists(os.path.join(FURY_HOME, "core", "Fury", "chrome.exe")):
        missing.append("core/Fury/chrome.exe (Fury Chromium 核心)")
    if missing:
        return False, ("缺少 Fury 组件: " + ", ".join(missing))
    return True, f"Fury 就绪 ({FURY_HOME})"


def ensure_fury(log=print):
    """启动时检测 Fury，缺失则自动安装到项目同目录 fury/。"""
    ok, msg = fury_status()
    if ok:
        log(f"[Fury] {msg}")
        return True
    log(f"[Fury] {msg}")
    log(f"[Fury] 自动安装到 {FURY_HOME} ...")
    from scripts.install_fury import install
    return install(log=log)


def load_json(path, default=None):
    if not os.path.exists(path):
        return default if default is not None else {}
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def close_browsers():
    subprocess.run(["powershell", "-Command",
        "Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*Fury*' } | Stop-Process -Force; "
        "Get-Process fury-agent -ErrorAction SilentlyContinue | Stop-Process -Force"],
        capture_output=True)


class FuryProfile:
    """单个自包含指纹浏览器档案。"""

    def __init__(self, profile_id, root=None):
        from .storage import PROFILES_DIR
        self.profile_id = profile_id
        self.root = root or PROFILES_DIR
        self.dir = os.path.join(self.root, profile_id)
        self.config_path = os.path.join(self.dir, "config.json")
        self.node_path = os.path.join(self.dir, "node.json")
        self.persona_path = os.path.join(self.dir, "persona.json")
        self.profile_dir = os.path.join(self.dir, "profile")
        self.state_path = os.path.join(self.dir, "state.json")
        self.fp_path = os.path.join(self.dir, "fingerprint.json")
        self.config = load_json(self.config_path)
        self.node = load_json(self.node_path)

    @property
    def exists(self):
        return os.path.exists(self.config_path)

    @property
    def seed(self):
        return self.config.get("seed")

    @property
    def node_summary(self):
        return format_node(self.node.get("current"))

    def create(self, persona_source=DEFAULT_PERSONA, proxy=DEFAULT_PROXY, label=None, node=None):
        if self.exists:
            return self.config
        os.makedirs(self.profile_dir, exist_ok=True)
        seed = int(hashlib.md5(self.profile_id.encode()).hexdigest()[:8], 16) % 100000
        cdp = 9500 + int(hashlib.md5(self.profile_id.encode()).hexdigest()[:2], 16) % 500
        node = node or current_node(proxy)
        shutil.copy2(persona_source, self.persona_path)
        self.config = {
            "profile_id": self.profile_id, "label": label or self.profile_id,
            "seed": seed, "cdp_port": cdp, "proxy": proxy,
            "persona_rel": "persona.json", "persona_name": os.path.basename(persona_source),
            "country": node.get("country", "US"),
            "timezone": node.get("timezone", "America/Los_Angeles"),
            "lang": node.get("lang", "en-US"),
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_json(self.config_path, self.config)
        self.node = {
            "created": node, "current": node, "history": [
                {"time": node.get("checked_at", ""), "ip": node.get("ip"),
                 "country": node.get("country"), "city": node.get("city"),
                 "proxy": node.get("proxy")}
            ],
        }
        save_json(self.node_path, self.node)
        return self.config

    def _effective_persona(self, agent_path):
        if os.path.exists(self.persona_path):
            return self.persona_path
        legacy = os.path.join(os.path.dirname(os.path.dirname(agent_path)), "persona.json")
        if os.path.exists(legacy):
            shutil.copy2(legacy, self.persona_path)
            return self.persona_path
        raise FileNotFoundError("档案缺少 persona.json，无法保证指纹一致")

    def hints_for_current_node(self, proxy=None):
        return migration_hint(self.node.get("current"), current_node(proxy or self.config.get("proxy", DEFAULT_PROXY)))

    def launch(self, url=DEFAULT_URL, agent_path=DEFAULT_AGENT, check_ip=True,
               on_hint=print, log=print):
        """启动浏览器。返回 (cdp_port, proc, monitor_thread)；取消返回 (None,None,None)。"""
        if not self.exists:
            self.create()
        c = self.config
        persona = self._effective_persona(agent_path)
        port = c["cdp_port"]
        cur = current_node(c.get("proxy", DEFAULT_PROXY))
        hints = migration_hint(self.node.get("current"), cur)
        if check_ip and hints:
            for h in hints:
                on_hint(f"[节点提示] {h}")
            try:
                ans = input("  继续？(y=继续并更新节点 / s=保持原节点 / n=取消) [y/n/s]: ").strip().lower()
            except EOFError:
                ans = "n"
            if ans == "n":
                return None, None, None
            if ans == "y":
                c.update({"country": cur.get("country"), "timezone": cur.get("timezone"),
                          "lang": cur.get("lang")})
                save_json(self.config_path, c)
                self.node["current"] = cur
                self.node.setdefault("history", []).append({
                    "time": cur.get("checked_at"), "ip": cur.get("ip"),
                    "country": cur.get("country"), "city": cur.get("city"),
                    "proxy": cur.get("proxy"), "reason": "launch-switch",
                })
                save_json(self.node_path, self.node)

        core = os.path.join(FURY_HOME, "core", "Fury", "chrome.exe")
        cmd = [agent_path, "launch", persona,
               "--seed", str(c["seed"]), "--proxy", c.get("proxy", DEFAULT_PROXY),
               "--country", c["country"], "--timezone", c["timezone"], "--lang", c["lang"],
               "--profile-dir", self.profile_dir, "--debug-port", str(port),
               "--profile-name", f"Fury-{self.profile_id}", "--url", url]
        if os.path.exists(core):
            cmd += ["--core", core]
        log(f"[launch] {self.profile_id} seed={c['seed']} cdp={port} node={self.node_summary}")
        proc = subprocess.Popen(cmd)
        import threading
        mon = threading.Thread(target=self._monitor, args=(proc, port), daemon=True)
        mon.start()
        return port, proc, mon

    def _monitor(self, proc, port):
        while proc.poll() is None:
            time.sleep(10)
            if proc.poll() is None:
                self.solidify(port)

    def solidify(self, port):
        """CDP 存活时导出 state + 指纹。"""
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                  "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
            os.environ.pop(k, None)
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                ctx = browser.contexts[0]
                save_json(self.state_path, ctx.storage_state())
                if ctx.pages:
                    fp = ctx.pages[0].evaluate("""() => ({
                      webdriver:navigator.webdriver, ua:navigator.userAgent,
                      platform:navigator.platform, lang:navigator.language,
                      tz:Intl.DateTimeFormat().resolvedOptions().timeZone,
                      hw:navigator.hardwareConcurrency, mem:navigator.deviceMemory,
                      screen:[screen.width,screen.height,devicePixelRatio],
                      chUa:navigator.userAgentData?.brands?.map(b=>b.brand+':'+b.version).join(','),
                      chrome:typeof window.chrome})""")
                    save_json(self.fp_path, fp)
                browser.close()
            return True
        except Exception:
            return False

    def export_bundle(self, dest_zip):
        import zipfile
        with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as z:
            for name in ("config.json", "node.json", "persona.json", "state.json", "fingerprint.json"):
                p = os.path.join(self.dir, name)
                if os.path.exists(p):
                    z.write(p, arcname=f"{self.profile_id}/{name}")
            for root, _, files in os.walk(self.profile_dir):
                for f in files:
                    p = os.path.join(root, f)
                    z.write(p, arcname=f"{self.profile_id}/profile/{os.path.relpath(p, self.profile_dir)}")
        return dest_zip

    def import_bundle(self, zip_path):
        import zipfile
        with zipfile.ZipFile(zip_path, "r") as z:
            z.extractall(self.root)
        return FuryProfile(self.profile_id, self.root)


class ProfileManager:
    def __init__(self, root=None):
        from .storage import PROFILES_DIR
        self.root = root or PROFILES_DIR
        os.makedirs(self.root, exist_ok=True)

    def list(self):
        return [FuryProfile(d, self.root) for d in sorted(os.listdir(self.root))
                if os.path.exists(os.path.join(self.root, d, "config.json"))]

    def get(self, profile_id):
        return FuryProfile(profile_id, self.root)

    def delete(self, profile_id):
        p = os.path.join(self.root, profile_id)
        if os.path.isdir(p):
            shutil.rmtree(p)
