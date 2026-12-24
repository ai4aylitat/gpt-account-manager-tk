#!/usr/bin/env python3
"""安装 Fury 反检测浏览器（0.10.3，AGPL）到 FURY_HOME。

用法:
  python scripts/install_fury.py
  python scripts/install_fury.py --check

环境变量 FURY_HOME 可指定安装根目录（默认 Downloads/fury）。
Fury 是外部依赖，不含在本项目源码仓库中；本脚本从官方 GitHub Release 下载。
"""
import os, sys, json, subprocess, zipfile, tarfile, shutil, urllib.request

VERSION = "0.10.3"
RELEASE = f"https://github.com/furyteamtop/fury-antidetect-browser/releases/download/v{VERSION}"
FURY_HOME = os.environ.get("FURY_HOME", r"C:\Users\kkos-leo\Downloads\fury")
PERSONA_URL = "https://raw.githubusercontent.com/furyteamtop/fury-antidetect-browser/main/shared/personas/windows-11-rtx4060-1920x1080.json"

SETUP = f"fury-{VERSION}-windows-x64-setup.exe"
CORE = f"fury-core-{VERSION}-windows-x64.tar.xz"


def download(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 1000:
        print(f"[skip] {dest} exists"); return dest
    print(f"[download] {url} -> {dest}", flush=True)
    tmp = dest + ".part"
    for i in range(3):
        try:
            subprocess.run(["curl.exe", "-sL", "--retry", "5", "--retry-delay", "2",
                            "-o", tmp, url], check=True)
            shutil.move(tmp, dest)
            return dest
        except Exception as e:
            print(f"  attempt {i+1} failed: {e}")
            if os.path.exists(tmp): os.remove(tmp)
    raise RuntimeError(f"下载失败: {url}")


def main():
    os.makedirs(FURY_HOME, exist_ok=True)
    if "--check" in sys.argv:
        from core.fury_profile import fury_status
        ok, msg = fury_status()
        print(msg)
        sys.exit(0 if ok else 1)

    setup = download(f"{RELEASE}/{SETUP}", os.path.join(FURY_HOME, SETUP))
    core = download(f"{RELEASE}/{CORE}", os.path.join(FURY_HOME, CORE))
    persona = download(PERSONA_URL, os.path.join(FURY_HOME, "persona.json"))

    print("[install] setup.exe /S ...", flush=True)
    inst_dir = os.path.join(FURY_HOME, "install")
    subprocess.run([setup, "/S", f"/D={inst_dir}"], check=True)

    print("[install] core ...", flush=True)
    subprocess.run([sys.executable, "-c",
                    "import lzma,tarfile,os; "
                    f"tarfile.open(r'{core}','r:xz').extractall(r'{os.path.join(FURY_HOME,'core')}')"], check=True)
    agent = os.path.join(inst_dir, "fury-agent.exe")
    subprocess.run([agent, "install-core", core], check=True)

    print(f"[OK] Fury {VERSION} installed at {FURY_HOME}")
    print(f"  agent: {agent}")
    print(f"  persona: {persona}")
    print(f"  设置环境变量 FURY_HOME={FURY_HOME} 可跨机使用")


if __name__ == "__main__":
    main()
