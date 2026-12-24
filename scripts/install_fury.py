#!/usr/bin/env python3
"""安装 Fury 反检测浏览器（0.10.3，AGPL）到项目同目录 fury/。

用法:
  python scripts/install_fury.py
  python scripts/install_fury.py --check

环境变量 FURY_HOME 可覆盖安装根目录（默认 <project>/fury）。
Fury 是外部依赖，不含在本项目源码仓库中；本脚本从官方 GitHub Release 下载。
"""
import os, sys, subprocess, shutil, tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FURY_HOME = os.environ.get("FURY_HOME", os.path.join(ROOT, "fury"))
VERSION = "0.10.3"
RELEASE = f"https://github.com/furyteamtop/fury-antidetect-browser/releases/download/v{VERSION}"
SETUP = f"fury-{VERSION}-windows-x64-setup.exe"
CORE = f"fury-core-{VERSION}-windows-x64.tar.xz"
PERSONA_URL = "https://raw.githubusercontent.com/furyteamtop/fury-antidetect-browser/main/shared/personas/windows-11-rtx4060-1920x1080.json"


def download(url, dest, log=print):
    if os.path.exists(dest) and os.path.getsize(dest) > 1000:
        log(f"[Fury] 已缓存 {os.path.basename(dest)}")
        return dest
    log(f"[Fury] 下载 {os.path.basename(dest)} ...")
    tmp = dest + ".part"
    for i in range(3):
        try:
            subprocess.run(["curl.exe", "-sL", "--retry", "5", "--retry-delay", "2",
                            "-o", tmp, url], check=True)
            shutil.move(tmp, dest)
            return dest
        except Exception as e:
            log(f"  重试 {i+1}: {e}")
            if os.path.exists(tmp):
                os.remove(tmp)
    raise RuntimeError(f"下载失败: {url}")


def install(log=print):
    """安装 Fury 到 FURY_HOME；返回是否就绪。"""
    os.makedirs(FURY_HOME, exist_ok=True)
    setup = download(f"{RELEASE}/{SETUP}", os.path.join(FURY_HOME, SETUP), log)
    core = download(f"{RELEASE}/{CORE}", os.path.join(FURY_HOME, CORE), log)
    download(PERSONA_URL, os.path.join(FURY_HOME, "persona.json"), log)

    inst_dir = os.path.join(FURY_HOME, "install")
    agent = os.path.join(inst_dir, "fury-agent.exe")
    if not os.path.exists(agent):
        log("[Fury] 安装 agent ...")
        subprocess.run([setup, "/S", f"/D={inst_dir}"], check=True)

    # 解压 core 到项目同目录，launch 时用 --core 指向，不写 %APPDATA%
    core_dir = os.path.join(FURY_HOME, "core")
    chrome = os.path.join(core_dir, "Fury", "chrome.exe")
    if not os.path.exists(chrome):
        log("[Fury] 解压 core 到项目目录 ...")
        with tarfile.open(core, "r:xz") as t:
            t.extractall(core_dir)
    log(f"[Fury] 安装完成: {FURY_HOME}")
    return True


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.path.insert(0, ROOT)
        from core.fury_profile import fury_status
        ok, msg = fury_status()
        print(msg)
        sys.exit(0 if ok else 1)
    install()
