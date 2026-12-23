"""网站用的字体子集（docs/vendor/fonts/）。只在字表变了的时候手工跑一次；每晚的更新不跑它，也不需要 fontTools。

    python scripts/site_fonts.py --glow GlowSansSC-Condensed-Heavy.otf --zhuque ZhuqueFangsong-Regular.ttf --barlow <@fontsource/barlow-semi-condensed 解包目录>

三种字体都是 SIL OFL 1.1，可以随网站分发，协议原文放在同一个目录：
- 未来荧黑 Glow Sans SC Condensed Heavy 0.93（github.com/welai/glow-sans）：只用在总览的大字答案和超跌级别。字表 = HEAD_CHARS，
  把模型能给出的九个格名、语义名、确认状态、超跌级别全列进来，哪天换格都不缺字。
- 朱雀仿宋 0.212（github.com/TrionesType/zhuque）：页名和段名。字表 = TITLE_CHARS（改标题后缺字会落到系统字体，tests/test_site.py 会提示要重跑）。
- Barlow Semi Condensed 5.3.1（npm @fontsource/barlow-semi-condensed）：数字和西文，原样取它的拉丁子集，不再裁。
子集里保留的字写在 docs/vendor/fonts/chars.json，测试拿它核对页面标题有没有缺字。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "vendor" / "fonts"
sys.path.insert(0, str(ROOT))

ASCII = "".join(chr(c) for c in range(0x20, 0x7F))
PUNCT = "·，。、：；？！（）「」《》—–…%＋−+×÷≥≤→①②③④⑤⑥⑦⑧⑨"
BARLOW = {400: "barlow-semi-condensed-latin-400-normal.woff2", 500: "barlow-semi-condensed-latin-500-normal.woff2",
          600: "barlow-semi-condensed-latin-600-normal.woff2"}


def head_chars() -> str:
    """大字答案和超跌级别会出现的全部字：九个格名、九个语义名、确认状态、override 名、超跌四级的名字。"""
    import yaml

    from mstate.model import SEMANTIC, neutral_name
    s = "".join(neutral_name(c) for c in range(1, 10)) + "".join(SEMANTIC.values())
    s += "未确认已确认经触发恐慌过热未到一级二级三级零超跌反弹个指标到了极端无"
    for f in sorted((ROOT / "config").glob("*.y*ml")):
        cfg = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for lv in ((cfg.get("frame") or {}).get("levels") or []) if isinstance(cfg, dict) else []:
            s += str(lv.get("name", ""))
    return "".join(sorted(set(s + ASCII + PUNCT)))


def title_chars() -> str:
    """页名和段名会出现的全部字：从生成器源码里取所有写死的 <h2>/<h3> 标题和页名，再加一份常用补充。"""
    import re

    from mstate.site import views as V
    s = "".join(v[2] + v[3] for v in V.VIEWS) + "超跌分级三级指标低频信号依据与验证市场状态怎么看这个看板" + V.STATE[1] + V.BASIS[2]
    for f in sorted((ROOT / "mstate" / "site").glob("*.py")):
        t = f.read_text(encoding="utf-8")
        for m in re.finditer(r"<h[23]\b[^>]*>(.*?)</h[23]>", t, re.S):
            s += "".join(re.findall(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]", m.group(1)))
        for m in re.finditer(r"""(?:title|TITLE|name)\s*=\s*["']([^"']+)["']""", t):
            s += "".join(re.findall(r"[\u4e00-\u9fff]", m.group(1)))
    page = ROOT / "docs" / "index.html"   # 标题也有由函数拼出来的：从已生成的网页里再取一遍（所以先生成网页、再跑这个脚本）
    if page.exists():
        for m in re.finditer(r"<h[23]\b[^>]*>(.*?)</h[23]>", page.read_text(encoding="utf-8"), re.S):
            s += "".join(re.findall(r"[\u4e00-\u9fff]", re.sub(r"<[^>]+>", "", m.group(1))))
    s += "一侧拉高拉低定参基准样本外秩相关今天昨天本周截止日最近二十个交易日逐日记录停留多久历次哪些到了极端几在第格确认条件与预警趋势温度分中证全指各维当前判定落点占比历史分布前段后段去向来路切换次数收益胜率公式阈值来源口径出处核对清单距离门槛"
    return "".join(sorted(set(s + ASCII + PUNCT)))


def subset(src: Path, chars: str, dst: Path) -> set[str]:
    from fontTools import subset as S
    from fontTools.ttLib import TTFont
    opt = S.Options()
    opt.flavor = "woff2"
    opt.layout_features = ["kern", "palt", "vert", "locl", "ccmp"]
    opt.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]   # 留下版权和协议
    opt.notdef_outline = True
    opt.hinting = False
    opt.desubroutinize = True
    opt.recalc_timestamp = False
    f = TTFont(str(src), recalcTimestamp=False)
    have = {chr(c) for c in f.getBestCmap()}
    miss = sorted(set(chars) - have)
    if miss:
        print(f"{src.name} 里没有这些字（会落到系统字体）：{''.join(miss)}")
    s = S.Subsetter(opt)
    s.populate(text="".join(c for c in chars if c in have))
    s.subset(f)
    f.flavor = "woff2"
    f.save(str(dst))
    print(f"{dst.name}: {dst.stat().st_size / 1024:.0f} KB，{len(set(chars) & have)} 字")
    return set(chars) & have


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--glow", type=Path, required=True)
    a.add_argument("--zhuque", type=Path, required=True)
    a.add_argument("--barlow", type=Path, required=True)
    a = a.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    chars = {"head": "".join(sorted(subset(a.glow, head_chars(), OUT / "glow-head-0.93.woff2"))),
             "title": "".join(sorted(subset(a.zhuque, title_chars(), OUT / "zhuque-title-0.212.woff2")))}
    for w, n in BARLOW.items():
        shutil.copyfile(a.barlow / "files" / n, OUT / f"barlow-{w}-5.3.1.woff2")
    (OUT / "chars.json").write_text(json.dumps(chars, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
