"""tushare HTTP 客户端（沿用 _jobs/20261214-01-p2-fetch/p2_fetch.py 的做法）。

- 只连 https://api.tushare.pro；不用 tushare 包。
- token：先看环境变量 TUSHARE_TOKEN，没有再从 --token-file 读（文件里恰好一个 ≥32 位字母数字串）。只放内存，不写盘、不打印；repr 不带 token。
- 每次调用追加一行到 <日志目录>/calls.jsonl：UTC 时间、接口、参数、返回码、原文信息、行数、has_more、耗时（不含 token）。
- 限频：「每分钟 / 频率超限」等 61 秒重试；「每小时 / 每天 / 总量」或无权限就停用该接口并记下原文。网络错误退避重试。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
from pathlib import Path

import pandas as pd

URL = "https://api.tushare.pro"
ROUND_CAPS = {1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000, 10000}   # 行数恰好是这些整数时可能被截断，要翻页确认


def utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_token(token_file: str | os.PathLike | None) -> str:
    t = os.environ.get("TUSHARE_TOKEN", "").strip()
    if t:
        return t
    if not token_file:
        raise SystemExit("没有 tushare token：设环境变量 TUSHARE_TOKEN，或用 --token-file 指向放 token 的文件")
    txt = Path(token_file).read_text("utf-8-sig", errors="ignore")
    c = sorted(set(re.findall(r"(?<![0-9A-Za-z])[0-9A-Za-z]{32,}(?![0-9A-Za-z])", txt)))
    if len(c) != 1:
        raise SystemExit(f"token 文件里应恰好有 1 个 token 样的字符串，找到 {len(c)} 个")
    return c[0]


class TS:
    def __init__(self, token: str, calls_log: Path, gap: float = 0.25):
        self._token = token
        self.gap = gap
        self.last = 0.0
        self.calls_log = calls_log
        self.dead: dict[str, str] = {}
        self.n = 0
        import requests
        self.s = requests.Session()

    def __repr__(self):
        return "TS(<token hidden>)"

    def _log(self, rec: dict):
        with self.calls_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    def call(self, api: str, params: dict, fields: str = ""):
        """返回 (code, msg, df, has_more, utc)。code = -1 网络失败，-2 接口已停用；不抛异常。"""
        if api in self.dead:
            return -2, f"skipped: {self.dead[api]}", pd.DataFrame(), None, utc()
        last = ""
        for k in range(8):
            w = self.gap - (time.time() - self.last)
            if w > 0:
                time.sleep(w)
            self.last = time.time()
            t0, tu = time.time(), utc()
            try:
                r = self.s.post(URL, json={"api_name": api, "token": self._token, "params": params, "fields": fields}, timeout=90)
                j = json.loads(r.content)
            except Exception as e:  # noqa: BLE001
                last = type(e).__name__
                self._log({"utc": tu, "api": api, "params": params, "code": -1, "msg": last, "rows": 0, "sec": round(time.time() - t0, 2)})
                time.sleep(5 * (k + 1))
                continue
            code, msg = j.get("code"), str(j.get("msg") or "")
            self.n += 1
            if code == 0:
                d = j.get("data") or {}
                df = pd.DataFrame(d.get("items") or [], columns=d.get("fields") or [])
                hm = d.get("has_more")
                self._log({"utc": tu, "api": api, "params": params, "code": 0, "msg": msg[:200], "rows": len(df), "has_more": hm,
                           "sec": round(time.time() - t0, 2)})
                return 0, msg, df, hm, tu
            self._log({"utc": tu, "api": api, "params": params, "code": code, "msg": msg[:300], "rows": 0, "sec": round(time.time() - t0, 2)})
            if any(x in msg for x in ("小时", "每天", "/天", "每日", "/日", "总量")):
                self.dead[api] = "额度用完或按小时/天限频：" + msg[:150]
            elif "分钟" in msg or "频率超限" in msg:
                if k < 7:
                    time.sleep(61)
                    continue
            elif "权限" in msg:
                self.dead[api] = "无权限：" + msg[:150]
            elif "接口名" in msg or "不存在" in msg or code == 40101:
                self.dead[api] = "接口不存在：" + msg[:150]
            return code, msg[:300], pd.DataFrame(), None, tu
        return -1, f"connect failed: {last}", pd.DataFrame(), None, utc()

    def fetch(self, api: str, params: dict, fields: str = "", max_pages: int = 400):
        """取一组参数的全部行（必要时用 offset 翻页）。返回 (df | None, 信息)。df 每行带 _src、_fetched_utc。
        翻页条件：has_more 为真，或本页行数恰好是整数上限（ROUND_CAPS）；下一页首行与上一页相同（offset 不生效）就停。"""
        parts, off, prev, pages, note = [], 0, None, 0, ""
        while True:
            p = dict(params)
            if off:
                p["offset"] = off
            code, msg, df, hm, t = self.call(api, p, fields)
            pages += 1
            if code != 0:
                return None, {"code": code, "msg": msg, "pages": pages}
            if len(df) == 0:
                break
            sig = tuple(df.iloc[0].astype(str))
            if off and sig == prev:
                note = "offset_ignored"
                break
            prev = sig
            df = df.copy()
            df["_src"] = f"tushare/{api}"
            df["_fetched_utc"] = t
            parts.append(df)
            if not (bool(hm) or len(df) in ROUND_CAPS):
                break
            off += len(df)
            if pages >= max_pages:
                note = "too_many_pages"
                break
        out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
        return out, {"code": 0, "pages": pages, "rows": len(out), "note": note}
