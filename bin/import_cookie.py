#!/usr/bin/env python3
"""导入用户本人提供的盒马/淘宝登录态 cookie，供 search_products 带登录态重试。

用法：把 cookie 字符串（a=b; c=d）或 JSON {"cookies": {"a": "b"}} 从标准输入喂入：
    python3 import_cookie.py < cookie.txt
写入 ~/.hema-cn/cookies.json（0600），不回显任何 cookie 值。

注意：官网 www.freshippo.com 无消费者登录入口（2026-12-21 用户 Chrome 实测），
网页端 cookie 导出这条路不成立。cookie 只能来自小程序/App 抓包或淘宝登录态，
且导入后搜索是否可通未经真实账号验证。出现滑块/验证码时停下由用户本人处理，
本工具不实现登录、不绕验证码。
"""
import json
import os
import sys


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        print("标准输入为空，未导入。", file=sys.stderr)
        return 1
    cookies: dict[str, str] = {}
    if raw.startswith("{"):
        data = json.loads(raw)
        src = data.get("cookies", data)
        cookies = {str(k): str(v) for k, v in src.items() if v}
    else:
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip() and v.strip():
                    cookies[k.strip()] = v.strip()
    if not cookies:
        print("未解析出任何 cookie，未导入。", file=sys.stderr)
        return 1
    d = os.path.expanduser("~/.hema-cn")
    os.makedirs(d, mode=0o700, exist_ok=True)
    path = os.path.join(d, "cookies.json")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"cookies": cookies}, f)
    os.chmod(path, 0o600)
    print(f"已导入 {len(cookies)} 个 cookie 到 {path}（0600），值不回显。")
    print("提醒：导入后搜索是否可通未经真实账号验证；失效时重新导入。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
