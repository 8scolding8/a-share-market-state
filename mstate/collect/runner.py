"""按模块增量采集到原始层（p2-raw/tushare），最后做完整性校验，写 report.json。"""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

import pandas as pd

from .client import TS, read_token, utc
from .specs import F, MODULES, SPECS, Spec
from .store import RawStore

pd.set_option("compute.use_numexpr", False)


def _log(msg):
    print(time.strftime("%H:%M:%S", time.gmtime(time.time() + 8 * 3600)), msg, flush=True)     # 北京时间，不看机器的时区设置


class Collector:
    def __init__(self, raw: Path, logdir: Path, ts, refetch: int = 5, today: dt.date | None = None):
        self.raw = Path(raw)
        self.root = self.raw / "tushare"
        self.logdir = Path(logdir)
        self.logdir.mkdir(parents=True, exist_ok=True)
        self.store = RawStore(self.root, self.logdir)
        self.ts = ts
        self.refetch = refetch
        self.today = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()      # 北京时间的今天
        self.stats: list[dict] = []
        self.fails: list[dict] = []
        self.soft: list[dict] = []         # optional 的数据集没取到：不算失败，校验里记一条提醒
        self.cal: list[str] = []
        sp = self.raw / "_log" / "state.json"
        try:
            self.state: dict[str, str] = json.loads(sp.read_text("utf-8")) if sp.is_file() else {}
        except ValueError:                 # 写到一半断电留下的半截文件：当没有，按各文件里的最后一天重新接
            self.state = {}

    # ---------------------------------------------------------------- 日历
    def load_cal(self):
        c = self.store.read("trade_cal/trade_cal_SSE.parquet")
        self.cal = sorted(c.loc[c["is_open"].astype(int) == 1, "cal_date"].astype(str).unique())

    def prev_open(self, d: str, n: int) -> str:
        """d 之前（含）往前数第 n 个交易日（n=0 即 d 或 d 之前最近的交易日）。"""
        i = max(0, sum(1 for x in self.cal if x <= d) - 1 - n)
        return self.cal[i]

    def resolve_end(self, end: str | None) -> str:
        """--end 省略时：今天（或之前最近的交易日）个股日线已有 ≥ 3000 行就取它，否则取前一个交易日。"""
        if end:
            if end not in self.cal:
                raise SystemExit(f"--end {end} 不是交易日")
            return end
        d = self.prev_open(self.today.strftime("%Y%m%d"), 0)
        code, msg, df, hm, t = self.ts.call("daily", {"trade_date": d}, "ts_code")
        if code == 0 and len(df) >= 3000:
            return d
        return self.prev_open(d, 1)

    # ---------------------------------------------------------------- 各种取法
    def _rec(self, spec: Spec, st: dict, **kw):
        st = {"dataset": spec.name, "module": spec.module, **st, **kw}
        self.stats.append(st)

    def _fail(self, spec: Spec, info: dict, **kw):
        (self.soft if spec.optional else self.fails).append({"dataset": spec.name, "module": spec.module, **info, **kw})
        _log(f"  失败 {spec.name} {json.dumps({**info, **kw}, ensure_ascii=False)[:200]}")

    def _last_in_files(self, folder: Path, pattern: str, dkey: str) -> str | None:
        fs = sorted(folder.glob(pattern))
        for f in reversed(fs):
            s = pd.read_parquet(f, columns=[dkey])[dkey].dropna().astype(str)
            if len(s):
                return s.max()
        return None

    def by_day(self, spec: Spec, end: str):
        folder = self.root / spec.api
        stem = f"{spec.api}_{spec.variant}" if spec.variant else spec.api
        last = self._last_in_files(folder, f"{stem}_[0-9][0-9][0-9][0-9].parquet", spec.dkey)
        if last is None:
            self._fail(spec, {"msg": "原始层里没有这个数据集，先做全量（p2_fetch.py）"})
            return
        # 不定期的数据（停牌、分红）文件里最后一天不代表取到哪天：另记「取到哪天」的水位（_log/state.json）
        mark = max(last, self.state.get(spec.name, ""))
        start = self.prev_open(min(mark, end), self.refetch)
        days = [d for d in self.cal if start <= d <= end]
        got, years = [], {}
        for d in days:
            df, info = self.ts.fetch(spec.api, {**spec.base, spec.dkey: d}, F.get(spec.api, ""))
            if df is None:
                self._fail(spec, info, day=d)
                return
            if len(df):
                got.append(df)
        new = pd.concat(got, ignore_index=True) if got else pd.DataFrame()
        tot = {"fetched": len(new), "added": 0, "revised_rows": 0, "revised_cells": 0, "same": 0, "removed_in_window": 0}
        if len(new):
            new[spec.dkey] = new[spec.dkey].astype(str)
            for y, part in new.groupby(new[spec.dkey].str[:4]):
                rel = f"{spec.api}/{stem}_{y}.parquet"
                old = self.store.read(rel, columns=[spec.dkey])
                win = (old[spec.dkey].astype(str).between(start, end)) if old is not None else None
                st = self.store.upsert(rel, part, spec.key, spec.name, window=win)
                for k in tot:
                    if k != "fetched":
                        tot[k] += st[k]
                years[y] = len(part)
        self.state[spec.name] = end
        self._rec(spec, tot, start=start, end=end, days=len(days), last_before=last)

    def _range(self, spec: Spec, rel: str, params: dict, start: str, end: str):
        df, info = self.ts.fetch(spec.api, {**params, "start_date": start, "end_date": end}, F.get(spec.api, ""))
        if df is None:
            self._fail(spec, info, file=rel)
            return None
        old = self.store.read(rel, columns=[spec.dkey])
        win = old[spec.dkey].astype(str).between(start, end) if old is not None else None
        return self.store.upsert(rel, df, spec.key, spec.name, window=win)

    def by_code(self, spec: Spec, end: str):
        folder = self.root / spec.api
        files = sorted(p for p in folder.glob("*.parquet"))
        tot = {"files": 0, "fetched": 0, "added": 0, "revised_rows": 0, "revised_cells": 0, "same": 0, "removed_in_window": 0}
        stale = []
        for f in files:
            stem = f.stem
            code = stem.rsplit("_", 1)[0] + "." + stem.rsplit("_", 1)[1]
            last = pd.read_parquet(f, columns=[spec.dkey])[spec.dkey].dropna().astype(str).max()
            if last is None or last != last:
                continue
            if last < self.prev_open(end, 250):   # 一年没数（退市、停发）：不再每天去取
                stale.append(code)
                continue
            start = self.prev_open(min(last, end), self.refetch)
            st = self._range(spec, f"{spec.api}/{f.name}", {"ts_code": code}, start, end)
            if st is None:
                return
            tot["files"] += 1
            for k in st:
                if k in tot:
                    tot[k] += st[k]
        self._rec(spec, tot, end=end, stale=len(stale))

    def by_code_day(self, spec: Spec, end: str):
        """一个代码一个文件，但按交易日取（一天一次取全部代码，再分到各代码文件）：ETF 日线、份额、申万行业。
        只更新原始层里已有文件的代码；一年没数的代码（退市、停发）不算进回取起点。"""
        folder = self.root / spec.api
        files = {}
        for f in sorted(folder.glob("*.parquet")):
            stem = f.stem
            files[stem.rsplit("_", 1)[0] + "." + stem.rsplit("_", 1)[1]] = f
        lasts = {c: pd.read_parquet(f, columns=[spec.dkey])[spec.dkey].dropna().astype(str).max() for c, f in files.items()}
        cut = self.prev_open(end, 250)
        active = [v for v in lasts.values() if v and v == v and v >= cut]
        if not active:
            self._fail(spec, {"msg": "原始层里没有近一年有数的代码，先做全量"})
            return
        mark = max(min(active), self.prev_open(end, 30))   # 个别代码落后太多不拖整体回取起点（下面校验会列出来）
        start = self.prev_open(min(mark, end), self.refetch)
        days = [d for d in self.cal if start <= d <= end]
        got = []
        for d in days:
            df, info = self.ts.fetch(spec.api, {**spec.base, spec.dkey: d}, F.get(spec.api, ""))
            if df is None:
                self._fail(spec, info, day=d)
                return
            got.append(df)
        new = pd.concat(got, ignore_index=True) if got else pd.DataFrame()
        tot = {"files": 0, "fetched": len(new), "added": 0, "revised_rows": 0, "revised_cells": 0, "same": 0, "removed_in_window": 0}
        if len(new):
            new = new[new["ts_code"].isin(files)]
            for c, part in new.groupby("ts_code"):
                rel = f"{spec.api}/{files[c].name}"
                old = self.store.read(rel, columns=[spec.dkey])
                win = old[spec.dkey].astype(str).between(start, end) if old is not None else None
                st = self.store.upsert(rel, part, spec.key, spec.name, window=win)
                tot["files"] += 1
                for k in st:
                    if k in tot and k != "fetched":
                        tot[k] += st[k]
        self._rec(spec, tot, start=start, end=end, days=len(days), used_rows=int(len(new)))

    def by_range(self, spec: Spec, end: str):
        for name in spec.files:
            rel = f"{spec.api}/{name}.parquet"
            old = self.store.read(rel, columns=[spec.dkey])
            if old is None:
                self._fail(spec, {"msg": f"没有 {rel}，先做全量"})
                continue
            last = old[spec.dkey].dropna().astype(str).max()
            back = 40 if spec.api == "index_weight" else ((spec.back or 60) if not spec.daily else 0)   # 月度权重、不定期公告多回看一段
            start = self.prev_open(min(last, end), self.refetch)
            if back:
                start = min(start, (dt.datetime.strptime(min(last, end), "%Y%m%d") - dt.timedelta(days=back)).strftime("%Y%m%d"))
            st = self._range(spec, rel, spec.base, start, end)
            if st is not None:
                self._rec(spec, st, start=start, end=end, last_before=last)

    def by_year(self, spec: Spec, end: str):
        """按日期区间取，按年一个文件；从已存的最后一天往回多取 back 天（自然日），补上晚收录的。"""
        folder = self.root / spec.api
        last = self._last_in_files(folder, f"{spec.api}_[0-9][0-9][0-9][0-9].parquet", spec.dkey)
        if last is None:
            self._fail(spec, {"msg": f"没有 {spec.api}_<年>.parquet，先做全量"})
            return
        start = (dt.datetime.strptime(min(last, end), "%Y%m%d") - dt.timedelta(days=spec.back)).strftime("%Y%m%d")
        df, info = self.ts.fetch(spec.api, {**spec.base, "start_date": start, "end_date": end}, F.get(spec.api, ""))
        if df is None:
            self._fail(spec, info, start=start)
            return
        tot = {"fetched": len(df), "added": 0, "revised_rows": 0, "revised_cells": 0, "same": 0, "removed_in_window": 0}
        for y, part in (df.groupby(df[spec.dkey].astype(str).str[:4]) if len(df) else ()):
            rel = f"{spec.api}/{spec.api}_{y}.parquet"
            old = self.store.read(rel, columns=[spec.dkey])
            win = old[spec.dkey].astype(str).between(start, end) if old is not None else None
            st = self.store.upsert(rel, part, spec.key, spec.name, window=win)
            for k in tot:
                if k != "fetched":
                    tot[k] += st[k]
        self._rec(spec, tot, start=start, end=end, last_before=last)

    def snapshot(self, spec: Spec, end: str):
        for name in spec.files:
            rel = f"{spec.api}/{name}.parquet"
            p = self.root / rel
            if spec.every_days and p.is_file():
                age = (time.time() - p.stat().st_mtime) / 86400
                if age < spec.every_days:
                    self._rec(spec, {"skipped": f"距上次更新 {age:.1f} 天（< {spec.every_days}）"})
                    continue
            if spec.api == "index_member_all":
                df = self._sw_members()
                if df is None:
                    self._fail(spec, {"msg": "申万成分取数失败"})
                    continue
            else:
                df, info = self.ts.fetch(spec.api, spec.base, F.get(spec.api, ""))
                if df is None:
                    self._fail(spec, info, file=rel)
                    continue
            old = self.store.read(rel)
            st = self.store.upsert(rel, df, spec.key, spec.name)
            if old is not None and len(df):
                st["missing_now"] = int(len(old) - st["same"] - st["revised_rows"])   # 已存有、这次整表重取里没有的行（保留不删）
            self._rec(spec, st)

    def _sw_members(self):
        cl = self.store.read("index_classify/index_classify_SW2021_L1.parquet")
        if cl is None:
            return None
        parts = []
        for c in cl["index_code"].astype(str):
            for isn in ("Y", "N"):
                df, info = self.ts.fetch("index_member_all", {"l1_code": c, "is_new": isn}, F["index_member_all"])
                if df is None:
                    return None
                parts.append(df)
        return pd.concat(parts, ignore_index=True)

    def by_period(self, spec: Spec, end: str, n: int = 6):
        """最近 n 个报告期整期重取（晚报、更正、补充都并进来）。"""
        qs = []
        y = int(end[:4])
        for yy in range(y - 2, y + 1):
            for md in ("0331", "0630", "0930", "1231"):
                p = f"{yy}{md}"
                if p <= end:
                    qs.append(p)
        rel = f"{spec.api}/{spec.files[0]}.parquet"
        tot = {"periods": 0, "fetched": 0, "added": 0, "revised_rows": 0, "revised_cells": 0, "same": 0}
        for p in qs[-n:]:
            df, info = self.ts.fetch(spec.api, {"period": p}, F.get(spec.api, ""))
            if df is None:
                self._fail(spec, info, period=p)
                return
            st = self.store.upsert(rel, df, spec.key, spec.name)
            tot["periods"] += 1
            for k in st:
                if k in tot:
                    tot[k] += st[k]
        self._rec(spec, tot, periods=qs[-n:])

    # ---------------------------------------------------------------- 总入口
    def run(self, end: str | None, modules: list[str]) -> dict:
        t0 = time.time()
        if "cal" in modules or not (self.root / "trade_cal" / "trade_cal_SSE.parquet").is_file():
            for s in SPECS:
                if s.module == "cal":
                    self.snapshot(s, "")
        self.load_cal()
        end = self.resolve_end(end)
        _log(f"截止日 {end}；回取最近 {self.refetch} 个交易日；模块 {','.join(modules)}")
        for s in SPECS:
            if s.module not in modules or s.module == "cal":
                continue
            t1 = time.time()
            getattr(self, s.mode)(s, end)
            _log(f"  {s.name}: {json.dumps(self.stats[-1] if self.stats and self.stats[-1]['dataset'] == s.name else {}, ensure_ascii=False)[:180]} "
                 f"({time.time() - t1:.0f}s)")
        nrev = self.store.flush_revisions()
        sp = self.raw / "_log" / "state.json"
        sp.parent.mkdir(parents=True, exist_ok=True)
        tmp = sp.with_name(sp.name + ".tmp")
        tmp.write_text(json.dumps(dict(sorted(self.state.items())), ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(sp)
        from .checks import check_all
        chk = check_all(self.root, self.cal, end, [s for s in SPECS if s.module in modules])
        chk += [{"dataset": f["dataset"], "level": "WARN", "what": "没有数据", "detail": {"msg": f"这次没取到，先用已存的：{f.get('msg', '')}"[:200]}} for f in self.soft]
        rep = {"utc": utc(), "end": end, "modules": modules, "refetch": self.refetch, "secs": round(time.time() - t0, 1),
               "calls": getattr(self.ts, "n", None), "dead_apis": getattr(self.ts, "dead", {}), "revisions": nrev,
               "fails": self.fails, "soft_fails": self.soft, "stats": self.stats, "checks": chk,
               "ok": not self.fails and not any(c["level"] == "FAIL" for c in chk)}
        (self.logdir / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), "utf-8")
        with (self.raw / "_log" / "runs.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({k: rep[k] for k in ("utc", "end", "modules", "secs", "calls", "revisions", "ok")}, ensure_ascii=False) + "\n")
        return rep


def main(a):
    import warnings
    warnings.simplefilter("ignore", FutureWarning)   # pandas 拼接含全空列的分页时的提示，不影响结果
    logdir = Path(a.log)
    logdir.mkdir(parents=True, exist_ok=True)
    (Path(a.raw) / "_log").mkdir(parents=True, exist_ok=True)
    ts = TS(read_token(a.token_file), logdir / "calls.jsonl", gap=a.gap)
    mods = a.modules.split(",") if a.modules else MODULES
    bad = [m for m in mods if m not in MODULES]
    if bad:
        raise SystemExit(f"未知模块 {bad}；可选 {MODULES}")
    rep = Collector(Path(a.raw), logdir, ts, refetch=a.refetch).run(a.end, mods)
    fails = [c for c in rep["checks"] if c["level"] == "FAIL"]
    _log(f"完成：截止 {rep['end']}，{rep['calls']} 次调用，修订 {rep['revisions']} 格，失败 {len(rep['fails'])}，校验不通过 {len(fails)}；"
         f"报告 {logdir / 'report.json'}")
    return 0 if rep["ok"] else 2
