#!/usr/bin/env python3
"""网络重试：处理 SSL UNEXPECTED_EOF_WHILE_READING / 短暂代理抖动。"""
import time, urllib.request, urllib.error

RETRYABLE = (
    "UNEXPECTED_EOF_WHILE_READING", "EOF occurred in violation of protocol",
    "ConnectionResetError", "ConnectionAbortedError", "RemoteDisconnected",
    "timed out", "Temporary failure in name resolution", "Bad Gateway",
    "502", "503", "504",
)


def is_retryable(exc, status=0):
    s = f"{type(exc).__name__} {exc} {status}".lower()
    return any(k.lower() in s for k in RETRYABLE)


def request_with_retry(opener, request, timeout=30, retries=3, backoff=1.5):
    """urllib opener.open 带重试；返回 response（调用方负责关闭）。"""
    last = None
    for i in range(retries):
        try:
            return opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (502, 503, 504) and i < retries - 1:
                last = e
                time.sleep(backoff * (i + 1))
                continue
            raise
        except Exception as e:
            if is_retryable(e) and i < retries - 1:
                last = e
                time.sleep(backoff * (i + 1))
                continue
            raise
    raise last


def ws_connect_with_retry(fn, retries=3, backoff=1.5):
    """websocket.create_connection 带重试；token_revoked 不重试并给明确提示。"""
    last = None
    for i in range(retries):
        try:
            return fn()
        except Exception as e:
            msg = str(e)
            if "token_revoked" in msg or "401 Unauthorized" in msg:
                raise RuntimeError(
                    "accessToken 已被服务端撤销（token_revoked）。"
                    "请重新用 Fury 登录该账号以刷新会话。"
                ) from e
            if is_retryable(e) and i < retries - 1:
                last = e
                time.sleep(backoff * (i + 1))
                continue
            raise
    raise last
