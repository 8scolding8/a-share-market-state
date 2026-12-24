"""原始层里每个数据集怎么增量取：接口、字段、主键、文件、取法、发布滞后、是否核心。

文件名与 12-14 的全量（p2_fetch.py）一致，增量直接并进去：
- by_day：逐交易日取，按年一个文件 <api>[_<变体>]_<年>.parquet；
- by_code：一个代码一个文件（<代码，点换下划线>.parquet），按日期区间取；
- by_range：一个文件，按日期区间取（两融、期货、shibor、股东增减持、指数权重）；
- by_year：按日期区间取，按年一个文件（券商盈利预测，周末也有）；
- snapshot：小表整表重取（股票列表、改名、基金 / 期权 / 期货合约表、GDP、申万成分）；
- by_period：财报按报告期取最近几期（补晚报、更正）。
lag：数据通常比交易日晚几个交易日才发布（两融 T+1 早上才有）；截止日没有数时，lag 以内只记提醒，超过才算缺。
core：核心数据缺了就停下（看板算不出来）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

F = {  # 字段（与 p2_fetch.py 相同）
    "trade_cal": "exchange,cal_date,is_open,pretrade_date",
    "stock_basic": "ts_code,symbol,name,area,industry,fullname,market,exchange,curr_type,list_status,list_date,delist_date,is_hs",
    "namechange": "ts_code,name,start_date,end_date,ann_date,change_reason",
    "daily": "ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount",
    "adj_factor": "ts_code,trade_date,adj_factor",
    "daily_basic": "ts_code,trade_date,close,turnover_rate,turnover_rate_f,volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,"
                   "total_share,float_share,free_share,total_mv,circ_mv",
    "stk_limit": "trade_date,ts_code,pre_close,up_limit,down_limit",
    "suspend_d": "ts_code,trade_date,suspend_timing,suspend_type",
    "stock_st": "ts_code,name,trade_date,type,type_name",
    "dividend": "ts_code,end_date,ann_date,div_proc,stk_div,stk_bo_rate,stk_co_rate,cash_div,cash_div_tax,record_date,ex_date,"
                "pay_date,div_listdate,imp_ann_date,base_date,base_share",
    "stk_holdertrade": "ts_code,ann_date,holder_name,holder_type,in_de,change_vol,change_ratio,after_share,after_ratio,avg_price,"
                       "total_share,begin_date,close_date",
    "index_daily": "ts_code,trade_date,close,open,high,low,pre_close,change,pct_chg,vol,amount",
    "index_dailybasic": "ts_code,trade_date,total_mv,float_mv,total_share,float_share,free_share,turnover_rate,turnover_rate_f,pe,pe_ttm,pb",
    "sw_daily": "ts_code,trade_date,name,open,low,high,close,change,pct_change,vol,amount,pe,pb,float_mv,total_mv",
    "index_member_all": "l1_code,l1_name,l2_code,l2_name,l3_code,l3_name,ts_code,name,in_date,out_date,is_new",
    "index_weight": "index_code,con_code,trade_date,weight",
    "opt_basic": "ts_code,exchange,name,per_unit,opt_code,opt_type,call_put,exercise_type,exercise_price,s_month,maturity_date,"
                 "list_price,list_date,delist_date,last_edate,last_ddate,quote_unit,min_price_chg",
    "opt_daily": "ts_code,trade_date,exchange,pre_settle,pre_close,open,high,low,close,settle,vol,amount,oi",
    "fund_daily": "ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount",
    "shibor": "date,on,1w,2w,1m,3m,6m,9m,1y",
    "fut_basic": "ts_code,symbol,exchange,name,fut_code,multiplier,trade_unit,per_unit,quote_unit,list_date,delist_date,d_month,last_ddate",
    "fut_daily": "ts_code,trade_date,pre_close,pre_settle,open,high,low,close,settle,change1,change2,vol,amount,oi,oi_chg",
    "margin": "trade_date,exchange_id,rzye,rzmre,rzche,rqye,rqmcl,rzrqye,rqyl",
    "fund_basic": "ts_code,name,management,custodian,fund_type,found_date,due_date,list_date,issue_date,delist_date,issue_amount,"
                  "m_fee,c_fee,duration_year,p_value,min_amount,exp_return,benchmark,status,invest_type,type,trustee,"
                  "purc_startdate,redm_startdate,market",
    "fund_share": "ts_code,trade_date,fd_share,fund_type,market",
    "income_vip": "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,end_type,update_flag,n_income,n_income_attr_p",
    "balancesheet_vip": "ts_code,ann_date,f_ann_date,end_date,report_type,comp_type,end_type,update_flag,"
                        "total_hldr_eqy_exc_min_int,total_hldr_eqy_inc_min_int",
    "cn_gdp": "",
    "us_tycr": "date,y10",
    "stk_ah_comparison": "ts_code,trade_date,hk_code,name",
    "report_rc": "ts_code,name,report_date,report_title,report_type,classify,org_name,author_name,quarter,op_rt,op_pr,tp,np,eps,"
                 "pe,rd,roe,ev_ebitda,rating,max_price,min_price,imp_dg,create_time",
}


@dataclass
class Spec:
    name: str            # 数据集名（日志、校验用）
    api: str
    mode: str            # by_day / by_code / by_range / by_year / snapshot / by_period
    key: list[str]
    module: str          # 所属采集模块（可单独运行）
    variant: str = ""    # by_day 文件名里的变体（如 opt_daily_SSE）
    base: dict = field(default_factory=dict)
    dkey: str = "trade_date"
    files: list[str] = field(default_factory=list)   # snapshot / by_range：文件（相对 tushare/<api>/）；by_code：自动按目录里已有文件
    lag: int = 0
    core: bool = False
    daily: bool = True   # 每个交易日都该有数（校验用）；False = 不定期（分红、停牌、股东增减持……）
    back: int = 0        # by_range 且 daily=False、by_year：每次往回多取几天（自然日）；0 = 默认 60
    optional: bool = False   # 取不到时不拦住当晚的更新：先等后面几档再试，最后一档照旧数算（by_year）
    every_days: int = 0  # >0：距上次取超过这么多天才重取（慢的快照表）


SPECS: list[Spec] = [
    # ---- 日历、元数据
    Spec("trade_cal", "trade_cal", "snapshot", ["exchange", "cal_date"], "cal", files=["trade_cal_SSE"],
         base={"exchange": "SSE", "start_date": "19900101", "end_date": "20271231"}, daily=False),
    Spec("stock_basic_L", "stock_basic", "snapshot", ["ts_code"], "meta", files=["stock_basic_L"], base={"list_status": "L"}, daily=False),
    Spec("stock_basic_D", "stock_basic", "snapshot", ["ts_code"], "meta", files=["stock_basic_D"], base={"list_status": "D"}, daily=False),
    Spec("stock_basic_P", "stock_basic", "snapshot", ["ts_code"], "meta", files=["stock_basic_P"], base={"list_status": "P"}, daily=False),
    Spec("namechange", "namechange", "snapshot", ["ts_code", "name", "start_date", "ann_date"], "meta", files=["namechange_all"], daily=False),
    Spec("fund_basic_E", "fund_basic", "snapshot", ["ts_code"], "meta", files=["fund_basic_E"], base={"market": "E"}, daily=False),
    Spec("fund_basic_O", "fund_basic", "snapshot", ["ts_code"], "meta", files=["fund_basic_O"], base={"market": "O"}, daily=False, every_days=7),
    Spec("opt_basic_SSE", "opt_basic", "snapshot", ["ts_code"], "meta", files=["opt_basic_SSE"], base={"exchange": "SSE"}, daily=False),
    Spec("opt_basic_SZSE", "opt_basic", "snapshot", ["ts_code"], "meta", files=["opt_basic_SZSE"], base={"exchange": "SZSE"}, daily=False),
    Spec("fut_basic", "fut_basic", "snapshot", ["ts_code"], "meta", files=["fut_basic_CFFEX"], base={"exchange": "CFFEX", "fut_type": "1"}, daily=False),
    Spec("cn_gdp", "cn_gdp", "snapshot", ["quarter"], "meta", files=["cn_gdp"], base={"start_q": "1992Q1", "end_q": "2030Q4"}, daily=False),
    Spec("index_member_all", "index_member_all", "snapshot", ["ts_code", "l3_code", "in_date"], "meta", files=["index_member_all_SW2021"],
         daily=False, every_days=7),
    # ---- 个股逐日
    Spec("daily", "daily", "by_day", ["ts_code", "trade_date"], "stock", core=True),
    Spec("adj_factor", "adj_factor", "by_day", ["ts_code", "trade_date"], "stock", core=True),
    Spec("daily_basic", "daily_basic", "by_day", ["ts_code", "trade_date"], "stock", core=True),
    Spec("stk_limit", "stk_limit", "by_day", ["ts_code", "trade_date"], "stock"),
    Spec("suspend_d", "suspend_d", "by_day", ["ts_code", "trade_date", "suspend_type"], "stock", daily=False),
    Spec("stock_st", "stock_st", "by_day", ["ts_code", "trade_date", "type"], "stock", core=True),
    Spec("dividend", "dividend", "by_day", ["ts_code", "end_date", "ann_date", "div_proc", "ex_date"], "stock", dkey="ex_date", daily=False),
    # ---- 指数（中证、深证、申万一级）
    Spec("index_daily", "index_daily", "by_code", ["ts_code", "trade_date"], "index", core=True),
    Spec("index_dailybasic", "index_dailybasic", "by_range", ["ts_code", "trade_date"], "index",       # 中证全指的滚动市盈率（MS-29-01），2011-08-02 起
         files=["index_dailybasic_000985_CSI"], base={"ts_code": "000985.CSI"}),
    Spec("sw_daily", "sw_daily", "by_code_day", ["ts_code", "trade_date"], "index"),
    Spec("index_weight_000300", "index_weight", "by_range", ["index_code", "con_code", "trade_date"], "index",
         files=["index_weight_000300_SH"], base={"index_code": "000300.SH"}, daily=False),
    Spec("index_weight_399300", "index_weight", "by_range", ["index_code", "con_code", "trade_date"], "index",
         files=["index_weight_399300_SZ"], base={"index_code": "399300.SZ"}, daily=False),
    # ---- 基金（ETF 日线、份额）
    Spec("fund_daily", "fund_daily", "by_code_day", ["ts_code", "trade_date"], "fund"),
    Spec("fund_share", "fund_share", "by_code_day", ["ts_code", "trade_date"], "fund", lag=1),   # 12-14 实测：当天晚上份额还没发布
    # ---- 衍生品、利率
    Spec("opt_daily_SSE", "opt_daily", "by_day", ["ts_code", "trade_date"], "deriv", variant="SSE", base={"exchange": "SSE"}),
    Spec("opt_daily_SZSE", "opt_daily", "by_day", ["ts_code", "trade_date"], "deriv", variant="SZSE", base={"exchange": "SZSE"}),
    Spec("fut_daily", "fut_daily", "by_range", ["ts_code", "trade_date"], "deriv", files=["fut_daily_CFFEX"], base={"exchange": "CFFEX"}),
    Spec("shibor", "shibor", "by_range", ["date"], "deriv", files=["shibor"], dkey="date"),
    # 美国国债收益率（股债性价比 3.0 用；当晚只有前一天的）、A+H 名单（发现新的 H 股，好去取它的股本）
    Spec("us_tycr", "us_tycr", "by_range", ["date"], "deriv", files=["us_tycr"], dkey="date", daily=False, back=20),
    Spec("stk_ah_comparison", "stk_ah_comparison", "by_range", ["ts_code", "trade_date"], "deriv", files=["stk_ah_comparison"], daily=False, back=5),
    # ---- 资金
    Spec("margin_SSE", "margin", "by_range", ["trade_date", "exchange_id"], "flow", files=["margin_SSE"], base={"exchange_id": "SSE"}, lag=1),
    Spec("margin_SZSE", "margin", "by_range", ["trade_date", "exchange_id"], "flow", files=["margin_SZSE"], base={"exchange_id": "SZSE"}, lag=1),
    Spec("margin_BSE", "margin", "by_range", ["trade_date", "exchange_id"], "flow", files=["margin_BSE"], base={"exchange_id": "BSE"}, lag=1),
    Spec("stk_holdertrade", "stk_holdertrade", "by_range",
         ["ts_code", "ann_date", "holder_name", "in_de", "change_vol", "begin_date", "close_date"], "flow",
         files=["stk_holdertrade"], dkey="ann_date", daily=False),
    # ---- 券商盈利预测（MS-31-01 的一致预期净利润；多数在研报日期后 3 天内收录，回取 20 天补齐）
    Spec("report_rc", "report_rc", "by_year", ["ts_code", "report_date", "org_name", "author_name", "report_title", "quarter"], "fin",
         dkey="report_date", daily=False, back=20, optional=True),
    # ---- 财报（按报告期取最近几期）
    Spec("income_vip", "income_vip", "by_period",
         ["ts_code", "ann_date", "f_ann_date", "end_date", "report_type", "comp_type", "end_type", "update_flag"], "fin",
         files=["income_vip"], dkey="end_date", daily=False),
    Spec("balancesheet_vip", "balancesheet_vip", "by_period",
         ["ts_code", "ann_date", "f_ann_date", "end_date", "report_type", "comp_type", "end_type", "update_flag"], "fin",
         files=["balancesheet_vip"], dkey="end_date", daily=False),
]

MODULES = ["cal", "meta", "stock", "index", "fund", "deriv", "flow", "fin"]
