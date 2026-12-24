#!/usr/bin/env python3
"""Fury 指纹浏览器档案核心。

一个档案 = 一个自包含目录，可直接复制到另一台电脑使用，不破坏指纹环境：
  <profiles_root>/<profile_id>/
    ├── config.json          # seed / geo / persona_rel / cdp_port / proxy
    ├── persona.json         # 设备画像副本（跨机不依赖宿主机文件）
    ├── profile/             # Fury --user-data-dir（cookie/localStorage/历史）
    ├── state.json           # storage_state() 导出（含 HttpOnly cookie）
    └── fingerprint.json     # 实测指纹基线

关键约束：
  - account_id -> seed 确定性，档案创建后 seed 永不改变
  - persona.json 随档案打包，跨机复制后指纹完全一致
  - 固化在浏览器关闭前通过 CDP 完成（进程退出后 CDP 已断）
"""
import os, sys, json, time, hashlib, shutil, subprocess, urllib.request

DEFAULT_AGENT = r"C:\Users\kkos-leo\Downloads\fury\install\fury-agent.exe"
DEFAULT_PERSONA = r"C:\Users\kkos-leo\Downloads\fury\persona.json"
DEFAULT_PROXY = "http://127.0.0.1:7897"
DEFAULT_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profiles")
DEFAULT_URL = "https://chatgpt.com/"

LANG_MAP = {"US": "en-US", "GB": "en-GB", "CA": "en-CA", "AU": "en-AU", "CN": "zh-CN",
            "HK": "zh-HK", "TW": "zh-TW", "JP": "ja-JP", "KR": "ko-KR", "DE": "de-DE",
            "FR": "fr-FR", "SG": "en-SG", "RU": "ru-RU", "IN": "en-IN", "BR": "pt-BR"}


def load_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def geo_from_proxy(proxy=DEFAULT_PROXY):
    """从代理出口 IP 推导 country/timezone/city/lang。失败时回退默认值。"""
    old = {k: os.environ.get(k) for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
    os.environ["HTTP_PROXY"] = proxy
    os.environ["HTTPS_PROXY"] = proxy
    try:
        with urllib.request.urlopen("https://ipinfo.io/json", timeout=15) as r:
            geo = json.load(r)
        geo["lang"] = LANG_MAP.get(geo.get("country", ""), "en-US")
        return geo
    except Exception:
        return {"ip": "", "country": "US", "timezone": "America/Los_Angeles",
                "city": "", "lang": "en-US", "geo_error": "ipinfo unreachable"}
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def close_browsers():
    subprocess.run(["powershell", "-Command",
        "Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*Fury*' } | Stop-Process -Force; "
        "Get-Process fury-agent -ErrorAction SilentlyContinue | Stop-Process -Force"],
        capture_output=True)


class FuryProfile:
    """单个自包含指纹浏览器档案。"""

    def __init__(self, profile_id, root=DEFAULT_ROOT):
        self.profile_id = profile_id
        self.root = root
        self.dir = os.path.join(root, profile_id)
        self.config_path = os.path.join(self.dir, "config.json")
        self.persona_path = os.path.join(self.dir, "persona.json")
        self.profile_dir = os.path.join(self.dir, "profile")
        self.state_path = os.path.join(self.dir, "state.json")
        self.fp_path = os.path.join(self.dir, "fingerprint.json")
        self.config = load_json(self.config_path) if os.path.exists(self.config_path) else {}

    @property
    def exists(self):
        return os.path.exists(self.config_path)

    @property
    def seed(self):
        return self.config.get("seed")

    @property
    def geo(self):
        c = self.config
        return f"{c.get('geo_city','?')}, {c.get('country','?')} ({c.get('geo_ip','?')})"

    def create(self, persona_source=DEFAULT_PERSONA, proxy=DEFAULT_PROXY,
               geo=None, label=None):
        """创建档案：固定 seed、复制 persona、初始化目录。"""
        if self.exists:
            return self.config
        os.makedirs(self.profile_dir, exist_ok=True)
        seed = int(hashlib.md5(self.profile_id.encode()).hexdigest()[:8], 16) % 100000
        cdp = 9500 + int(hashlib.md5(self.profile_id.encode()).hexdigest()[:2], 16) % 500
        geo = geo or geo_from_proxy(proxy)
        shutil.copy2(persona_source, self.persona_path)
        self.config = {
            "profile_id": self.profile_id,
            "label": label or self.profile_id,
            "seed": seed,
            "cdp_port": cdp,
            "proxy": proxy,
            "persona_rel": "persona.json",
            "persona_name": os.path.basename(persona_source),
            "country": geo.get("country", "US"),
            "timezone": geo.get("timezone", "America/Los_Angeles"),
            "lang": geo.get("lang", "en-US"),
            "geo_ip": geo.get("ip"),
            "geo_city": geo.get("city", ""),
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_json(self.config_path, self.config)
        return self.config

    def _effective_persona(self, agent_path):
        """优先用档案内 persona 副本；跨机时按 agent 路径重定位。"""
        if os.path.exists(self.persona_path):
            return self.persona_path
        # 兼容旧档案：persona 在 Downloads/fury/persona.json
        legacy = os.path.join(os.path.dirname(os.path.dirname(agent_path)), "persona.json")
        if os.path.exists(legacy):
            shutil.copy2(legacy, self.persona_path)
            return self.persona_path
        raise FileNotFoundError("档案缺少 persona.json，无法保证指纹一致")

    def launch(self, url=DEFAULT_URL, agent_path=DEFAULT_AGENT, check_ip=True,
               log=print):
        """启动有界面浏览器，返回 (cdp_port, proc, monitor_thread)。"""
        if not self.exists:
            self.create()
        c = self.config
        persona = self._effective_persona(agent_path)
        port = c["cdp_port"]

        # 启动前 IP/地区检测（异常时询问）
        if check_ip:
            cur = geo_from_proxy(c.get("proxy", DEFAULT_PROXY))
            diffs = []
            if c.get("geo_ip") and c["geo_ip"] != cur.get("ip"):
                diffs.append(f"IP: {c['geo_ip']} -> {cur.get('ip')}")
            if c.get("country") and c["country"] != cur.get("country"):
                diffs.append(f"country: {c['country']} -> {cur.get('country')}")
            if diffs:
                log(f"[!] IP/地区异常: {'; '.join(diffs)}")
                try:
                    ans = input("  继续？(y=更新地理 / s=保持原地理 / n=取消) [y/n/s]: ").strip().lower()
                except EOFError:
                    ans = "n"
                if ans == "n":
                    return None, None, None
                if ans == "y":
                    c.update({"country": cur.get("country"), "timezone": cur.get("timezone"),
                              "lang": cur.get("lang"), "geo_ip": cur.get("ip"),
                              "geo_city": cur.get("city", "")})
                    save_json(self.config_path, c)

        cmd = [agent_path, "launch", persona,
               "--seed", str(c["seed"]),
               "--proxy", c.get("proxy", DEFAULT_PROXY),
               "--country", c["country"],
               "--timezone", c["timezone"],
               "--lang", c["lang"],
               "--profile-dir", self.profile_dir,
               "--debug-port", str(port),
               "--profile-name", f"Fury-{self.profile_id}",
               "--url", url]
        log(f"[launch] {self.profile_id} seed={c['seed']} cdp={port} geo={self.geo}")
        proc = subprocess.Popen(cmd)

        # 后台监控：CDP 活着时定期固化；进程退出前再固化一次
        import threading
        mon = threading.Thread(target=self._monitor, args=(proc, port), daemon=True)
        mon.start()
        return port, proc, mon

    def _monitor(self, proc, port):
        """每 10 秒固化一次；进程退出时停止。"""
        while proc.poll() is None:
            time.sleep(10)
            if proc.poll() is None:
                self.solidify(port)

    def solidify(self, port):
        """通过 CDP 导出 state + 指纹（必须在浏览器还开着时调用）。"""
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                  "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
            os.environ.pop(k, None)
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                ctx = browser.contexts[0]
                state = ctx.storage_state()
                save_json(self.state_path, state)
                fp = {}
                if ctx.pages:
                    fp = ctx.pages[0].evaluate("""() => ({
                      webdriver: navigator.webdriver, ua: navigator.userAgent,
                      platform: navigator.platform, lang: navigator.language,
                      tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
                      hw: navigator.hardwareConcurrency, mem: navigator.deviceMemory,
                      screen: [screen.width, screen.height, devicePixelRatio],
                      chUa: navigator.userAgentData?.brands?.map(b=>b.brand+':'+b.version).join(','),
                      chrome: typeof window.chrome
                    })""")
                    save_json(self.fp_path, fp)
                browser.close()
            return True
        except Exception:
            return False

    def export_bundle(self, dest_zip):
        """打包档案为 zip，可直接复制到另一台电脑。"""
        import zipfile
        with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as z:
            for name in ("config.json", "persona.json", "state.json", "fingerprint.json"):
                p = os.path.join(self.dir, name)
                if os.path.exists(p):
                    z.write(p, arcname=f"{self.profile_id}/{name}")
            for root, _, files in os.walk(self.profile_dir):
                for f in files:
                    p = os.path.join(root, f)
                    z.write(p, arcname=f"{self.profile_id}/profile/{os.path.relpath(p, self.profile_dir)}")
        return dest_zip

    def import_bundle(self, zip_path):
        """从 zip 恢复档案。"""
        import zipfile
        with zipfile.ZipFile(zip_path, "r") as z:
            z.extractall(self.root)
        return FuryProfile(self.profile_id, self.root)


class ProfileManager:
    """多档案管理。"""

    def __init__(self, root=DEFAULT_ROOT):
        self.root = root
        os.makedirs(root, exist_ok=True)

    def list(self):
        return [FuryProfile(d, self.root) for d in sorted(os.listdir(self.root))
                if os.path.exists(os.path.join(self.root, d, "config.json"))]

    def get(self, profile_id):
        return FuryProfile(profile_id, self.root)

    def delete(self, profile_id):
        p = os.path.join(self.root, profile_id)
        if os.path.isdir(p):
            shutil.rmtree(p)
