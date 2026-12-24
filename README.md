# GPT Account Manager (Tkinter)

独立的 GPT 账号管理 Tkinter 桌面版。基于 Fury Profile Manager（复用其独立 profile 打开能力），
增加 GPT 账号登录、协议对话、模型管理。

## 与 Fury Profile Manager 的关系

- **Fury Profile Manager** = 指纹浏览器档案基建：创建档案 → 打开 → 固化 → 跨机复制
- **GPT Account Manager (Tkinter)** = 在其基础上加料：登录 / 协议对话 / 模型列表
- 浏览器打开 = 复用 `fury_profile.FuryProfile.launch()`（独立 profile + seed + persona + GeoIP）

## 功能

- **多账号树**：左栏 账号 → 对话树；右栏对话上下文
- **Fury 登录**：有界面登录（邮箱 + 密码 + TOTP 2FA），完成后保存 cookie、抓模型、关浏览器
- **协议对话**：WebSocket JSON-RPC（`wss://codex-cloud-backend.chatgpt.com/`），
  新建对话 / 续接对话 / 流式回复 / 本地对话档案
- **模型管理**：`models.json` 持久化，登录时抓，可手动更新，聊天时下拉选
- **订阅等级 / 额度**：纯协议探测（`/api/auth/session` JWT + `/backend-api/accounts/check/v4-2023-04-27` + `/backend-api/wham/usage`），结果存 `info.json`，顶栏「刷新订阅/额度」手动刷新
- **打开浏览器**：复用 Fury Profile Manager 的独立 profile，cookie 注入保证登录态

## 目录

```
gpt-account-manager-tk/
├── main.py
├── gpt_manager/
│   ├── core/
│   │   ├── fury_profile.py    # 复用 Fury Profile Manager 的档案核心（同一份代码）
│   │   ├── codex_client.py    # Codex WS 协议客户端
│   │   ├── account_info.py    # 订阅等级 + 额度协议探测
│   │   └── account.py         # GPTAccount + AccountManager（登录 / 对话 / 模型）
│   └── ui/main_window.py      # Tkinter 左右分栏
├── data/<account_id>/          # state.json / meta.json / chats.json / models.json / info.json
└── fury_profiles/<account_id>/ # Fury 档案（config/persona/profile/state/fingerprint）
```

## 运行

依赖：`websocket-client`、`playwright`、`pyotp`（见 `requirements.txt`）。

```bash
pip install -r requirements.txt
python main.py
```

或直接双击 / 执行 `run.bat`（自动优先使用 Python 3.12 路径）。

注意：如果 `python` 指向的系统解释器缺少依赖（例如 IDA 自带的 Python 3.11），
`main.py` 会打印当前解释器路径和缺失依赖并退出，不会抛 traceback。
此时用 `run.bat`，或显式用 Python 3.12 运行：

```powershell
& "C:\Users\kkos-leo\AppData\Local\Programs\Python\Python312\python.exe" main.py
```

## 关键流程

1. 新建账号登录 → 填邮箱/密码/2FA → `AccountManager.login_fury()`
2. 登录成功 → `state.json` 保存 → `refresh_models()` → `FuryProfile.solidify()`
3. 发消息 → `CodexClient.chat(message, thread_id)` → 流式 reply → `chats.json`
4. 打开浏览器 → `AccountManager.launch_browser(account, url)` → `account.open_browser()` → FuryProfile.launch + cookie 注入
