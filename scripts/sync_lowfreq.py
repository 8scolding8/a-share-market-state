"""把低频信号研究（事件库，第 1–4 步）的结果复制到 <data>/derived/lowfreq/，供 `python -m mstate site` 生成「08 低频信号」页，
并把其中可下载的文件放进 docs/lowfreq/。用户 12-08 要求把这项研究的结果和文件上线到网站。

    python scripts/sync_lowfreq.py --src <研究目录> --ev3 <第 3 步作业目录> --ev4 <第 4 步作业目录> --data <工作数据目录>

- 只复制下面清单里的结果文件（文档、结果表、图、冻结清单），不复制原始数据和研究代码。
- 每个文件记 SHA-256 和字节数，写进 manifest.json；只记来源目录的名字，不记本机绝对路径。
- 不联网。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import date
from pathlib import Path

# (来源, 文件名)。来源：src = 研究目录，ev3 = 第 3 步作业，ev4 = 第 4 步作业
FILES = [
    ("src", "结论.md"), ("src", "事件类型说明.md"), ("src", "候选信号清单.md"), ("src", "第三步检验.md"), ("src", "监控表.md"),
    ("src", "事件库.csv"), ("src", "事件增删.csv"), ("src", "政策与外部事件.csv"),
    ("src", "ev3_summary.json"), ("src", "冻结清单.json"), ("src", "样本外跟踪.csv"),
    ("ev3", "收益风险对照表.csv"), ("ev3", "单信号期望.csv"), ("ev3", "组合期望.csv"), ("ev3", "稳健性.csv"), ("ev3", "失效条件.csv"),
    ("ev3", "触发明细.csv"), ("ev3", "矩阵二_信号x类型.csv"),
    ("ev3", "矩阵一_底_120日.png"), ("ev3", "矩阵一_底_60日.png"), ("ev3", "矩阵一_顶_120日.png"), ("ev3", "矩阵一_顶_60日.png"),
    ("ev3", "矩阵二_底.png"), ("ev3", "矩阵二_顶.png"),
    ("ev4", "监控表.csv"), ("ev4", "相似事件.csv"),
]
PRIVATE = ("C:\\Users", "/c/Users", "/home/")   # 文本文件里出现本机路径就停下，不往公开仓库里放


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", required=True, help="研究目录（择时指标体系搭建任务/低频信号研究_事件库）")
    ap.add_argument("--ev3", required=True, help="第 3 步作业目录（含矩阵图和结果表）")
    ap.add_argument("--ev4", required=True, help="第 4 步作业目录（含监控表.csv、相似事件.csv）")
    ap.add_argument("--data", required=True, help="工作数据目录（其下 derived/lowfreq/ 写结果）")
    a = ap.parse_args(argv)
    roots = {"src": Path(a.src), "ev3": Path(a.ev3), "ev4": Path(a.ev4)}
    out = Path(a.data).expanduser() / "derived" / "lowfreq"
    missing = [f"{k}/{n}" for k, n in FILES if not (roots[k] / n).is_file()]
    if missing:
        print("缺文件：" + "、".join(missing), file=sys.stderr)
        return 1
    for k, n in FILES:
        p = roots[k] / n
        if p.suffix in (".md", ".csv", ".json"):
            t = p.read_text(encoding="utf-8-sig")
            bad = [s for s in PRIVATE if s in t]
            if bad:
                print(f"{n} 里有本机路径（{bad[0]}），不复制", file=sys.stderr)
                return 1
    if out.exists():
        shutil.rmtree(out)   # 这个目录只放本脚本的结果，整份重建
    out.mkdir(parents=True)
    man = {"同步日期": str(date.today()), "来源": {k: v.name for k, v in roots.items()}, "文件": {}}
    for k, n in FILES:
        shutil.copy2(roots[k] / n, out / n)
        man["文件"][n] = {"来源": k, "字节": (out / n).stat().st_size, "sha256": sha(out / n)}
    (out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(f"已复制 {len(FILES)} 个文件到 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
