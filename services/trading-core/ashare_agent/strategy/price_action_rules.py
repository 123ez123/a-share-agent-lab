"""PRICE_ACTION_V0_1 规则定义（来源标记）。

source: BOOK_BASE / USER_CONFIRMED / PROVISIONAL_ENGINEERING_DEFAULT
"""
from __future__ import annotations

from typing import Any, Dict


def build_price_action_v0_1_rules() -> Dict[str, Any]:
    """构建裸K价格行为交易系统 V0.1 的完整规则集。"""
    return {
        # 总原则
        "PA00": {"name": "价格行为优先", "source": "BOOK_BASE", "enabled": True,
                  "desc": "裸K/成交量/关键位为主，MA/MACD/KDJ/RSI 不作为核心"},
        "PA01": {"name": "位置比形态重要", "source": "BOOK_BASE", "enabled": True,
                  "desc": "结构→关键位→信号→成交量→空间→风险→入场"},
        "PA02": {"name": "关键位是区域", "source": "BOOK_BASE", "enabled": True,
                  "desc": "关键位用价格区间表示，非精确单价"},
        "PA03": {"name": "没有空间不交易", "source": "BOOK_BASE", "enabled": True},
        "PA04": {"name": "风险先于收益", "source": "BOOK_BASE", "enabled": True},
        "PA05": {"name": "只做可解释交易", "source": "BOOK_BASE", "enabled": True},

        # 市场结构
        "MR01": {"name": "上涨结构", "source": "BOOK_BASE", "enabled": True, "desc": "HH+HL"},
        "MR02": {"name": "下跌结构", "source": "BOOK_BASE", "enabled": True, "desc": "LH+LL，不主动抄底"},
        "MR03": {"name": "震荡结构", "source": "BOOK_BASE", "enabled": True},
        "MR04": {"name": "结构不清晰", "source": "BOOK_BASE", "enabled": True, "desc": "WATCH"},

        # 关键位
        "KL01": {"name": "水平支撑", "source": "BOOK_BASE", "enabled": True},
        "KL02": {"name": "水平压力", "source": "BOOK_BASE", "enabled": True},
        "KL03": {"name": "关键位强度", "source": "BOOK_BASE", "enabled": True},
        "KL04": {"name": "确认波段点无未来数据", "source": "BOOK_BASE", "enabled": True,
                  "desc": "pivot_time + confirmation_bars <= current_time"},
        "KL05": {"name": "关键位证据", "source": "BOOK_BASE", "enabled": True},

        # 价格行为信号
        "SG01": {"name": "看涨Pinbar", "source": "BOOK_BASE", "enabled": True},
        "SG02": {"name": "位置无效Pinbar", "source": "BOOK_BASE", "enabled": True},
        "SG03": {"name": "假突破支撑后收回", "source": "BOOK_BASE", "enabled": True},
        "SG04": {"name": "突破压力", "source": "BOOK_BASE", "enabled": True},
        "SG05": {"name": "突破回踩", "source": "BOOK_BASE", "enabled": True},
        "SG06": {"name": "组合反转信号", "source": "BOOK_BASE", "enabled": True},
        "SG07": {"name": "看跌信号", "source": "BOOK_BASE", "enabled": True, "desc": "用于禁止开仓/减仓"},

        # 成交量
        "VL01": {"name": "支撑拒绝成交量", "source": "BOOK_BASE", "enabled": True},
        "VL02": {"name": "突破成交量", "source": "BOOK_BASE", "enabled": True, "volume_multiplier": 1.5},
        "VL03": {"name": "回踩成交量", "source": "BOOK_BASE", "enabled": True},
        "VL04": {"name": "量价冲突", "source": "BOOK_BASE", "enabled": True},

        # 盈利空间
        "PF01": {"name": "下一目标关键位", "source": "BOOK_BASE", "enabled": True},
        "PF02": {"name": "风险空间", "source": "BOOK_BASE", "enabled": True},
        "PF03": {"name": "盈亏比", "source": "BOOK_BASE", "enabled": True, "min_reward_risk_ratio": 1.5},
        "PF04": {"name": "大幅跳空", "source": "BOOK_BASE", "enabled": True},

        # 入场
        "EN01": {"name": "日K收盘确认", "source": "USER_CONFIRMED", "enabled": True},
        "EN02": {"name": "下一交易日执行", "source": "USER_CONFIRMED", "enabled": True},
        "EN03": {"name": "Pinbar入场", "source": "BOOK_BASE", "enabled": True},
        "EN04": {"name": "突破入场", "source": "BOOK_BASE", "enabled": True},
        "EN05": {"name": "突破回踩入场", "source": "BOOK_BASE", "enabled": True},
        "EN06": {"name": "T+1", "source": "USER_CONFIRMED", "enabled": True},

        # 止损退出
        "EX01": {"name": "结构止损", "source": "BOOK_BASE", "enabled": True},
        "EX02": {"name": "跌破支撑", "source": "BOOK_BASE", "enabled": True},
        "EX03": {"name": "压力区看跌拒绝", "source": "BOOK_BASE", "enabled": True},
        "EX04": {"name": "盈利目标", "source": "BOOK_BASE", "enabled": True},
        "EX05": {"name": "持仓时间10-60日", "source": "USER_CONFIRMED", "enabled": True, "typical_min_days": 10, "typical_max_days": 60},
        "EX06": {"name": "退出下一交易日执行", "source": "USER_CONFIRMED", "enabled": True},

        # 仓位与金字塔
        "PS01": {"name": "初始仓位", "source": "BOOK_BASE", "enabled": True},
        "PY01": {"name": "只对盈利加仓", "source": "BOOK_BASE", "enabled": True},
        "PY02": {"name": "禁止亏损摊平", "source": "USER_CONFIRMED", "enabled": True},
        "PY03": {"name": "递减加仓", "source": "BOOK_BASE", "enabled": True},
        "PY04": {"name": "重新计算总风险", "source": "BOOK_BASE", "enabled": True},

        # 禁止条件
        "NT01": {"name": "信号不在关键位不交易", "source": "BOOK_BASE", "enabled": True},
        "NT02": {"name": "上方压力太近不交易", "source": "BOOK_BASE", "enabled": True},
        "NT03": {"name": "盈亏比不足不交易", "source": "BOOK_BASE", "enabled": True},
        "NT04": {"name": "结构混乱不交易", "source": "BOOK_BASE", "enabled": True},
        "NT05": {"name": "下跌加速不抄底", "source": "BOOK_BASE", "enabled": True},
        "NT06": {"name": "突破无收盘确认不交易", "source": "BOOK_BASE", "enabled": True},
        "NT07": {"name": "跳空破坏计划不追高", "source": "BOOK_BASE", "enabled": True},
        "NT08": {"name": "止损过大不掩盖风险", "source": "BOOK_BASE", "enabled": True},
        "NT09": {"name": "不因怕错过取消风控", "source": "BOOK_BASE", "enabled": True},
        "NT10": {"name": "不机械加仓亏损仓", "source": "USER_CONFIRMED", "enabled": True},
        "NT11": {"name": "停牌涨停不假设成交", "source": "BOOK_BASE", "enabled": True},
        "NT12": {"name": "不可解释不交易", "source": "BOOK_BASE", "enabled": True},
    }
