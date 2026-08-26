"""Market data provider abstract base class and concrete implementations.

数据源与本地存储层：
- 每根 K 线标记数据源 (DataSource)
- 写入前执行完整性校验，拒绝 NaN/Infinity/OHLC 错误/异常数量级等
- 正式数据库与演示(Mock)/测试数据库物理隔离
"""
from __future__ import annotations

import math
import os
import random
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from ashare_agent.schemas.models import BarData, DataSource, PRODUCTION_SOURCES


class MarketDataProvider(ABC):
    """Abstract base class for market data providers."""

    @abstractmethod
    def list_instruments(self) -> List[Dict[str, str]]:
        """List available instruments [{symbol, name, ipo_date}]."""
        pass

    @abstractmethod
    def get_calendar(self, start_date: str, end_date: str) -> List[str]:
        """Get trading calendar list."""
        pass

    @abstractmethod
    def download_bars(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        adjust: str = "qfq",
    ) -> List[BarData]:
        """Download historical daily bars."""
        pass


# ---------------------------------------------------------------------------
# 数据库路径
# ---------------------------------------------------------------------------
MARKET_DB = "data/market.db"
DEMO_MOCK_DB = "data/demo_mock.db"


# ---------------------------------------------------------------------------
# 数据完整性校验
# ---------------------------------------------------------------------------
class DataIntegrityError(Exception):
    """数据完整性校验失败异常。"""

    def __init__(self, message: str, violations: List[dict]):
        super().__init__(message)
        self.violations = violations


def validate_bars(bars: List[BarData]) -> Tuple[List[BarData], List[dict]]:
    """校验一批 K 线，返回 (通过校验的 bars, 违规记录列表)。"""
    good: List[BarData] = []
    violations: List[dict] = []
    seen_keys: Dict[str, str] = {}

    for b in bars:
        # 数值有限性
        vals = [b.open, b.high, b.low, b.close, b.volume, b.amount]
        if any(v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) for v in vals):
            violations.append({"symbol": b.symbol, "dt": b.dt, "reason": "NaN/Infinity"})
            continue

        # 价格必须为正
        if b.open <= 0 or b.high <= 0 or b.low <= 0 or b.close <= 0:
            violations.append({"symbol": b.symbol, "dt": b.dt, "reason": "非正价格"})
            continue

        # OHLC 关系
        if not (b.high >= max(b.open, b.close) - 1e-9 and b.low <= min(b.open, b.close) + 1e-9 and b.high >= b.low):
            violations.append({"symbol": b.symbol, "dt": b.dt, "reason": "OHLC关系错误"})
            continue

        # 成交量/成交额非负
        if b.volume < 0 or b.amount < 0:
            violations.append({"symbol": b.symbol, "dt": b.dt, "reason": "成交量为负"})
            continue

        # 异常数量级：价格 > 1e6 视为污染（A股单股价格合理上限远低于此）
        if b.close > 1e6 or b.open > 1e6 or b.high > 1e6 or b.low > 1e6:
            violations.append({"symbol": b.symbol, "dt": b.dt, "reason": f"异常数量级 close={b.close:.2e}"})
            continue

        # 重复主键
        key = f"{b.symbol}|{b.dt}"
        if key in seen_keys:
            violations.append({"symbol": b.symbol, "dt": b.dt, "reason": f"重复主键(与{seen_keys[key]})"})
            continue
        seen_keys[key] = "self"

        good.append(b)

    # 时间倒序检查
    dates = [b.dt for b in good]
    if dates != sorted(dates):
        violations.append({"symbol": good[0].symbol if good else "?", "dt": "", "reason": "时间倒序"})
        good = sorted(good, key=lambda x: x.dt)

    return good, violations


class DataSourcePolicy:
    """数据来源优先级策略：正式训练默认只允许生产源。"""

    @staticmethod
    def allowed_sources(demo: bool = False) -> set:
        if demo:
            return set(DataSource)
        return set(PRODUCTION_SOURCES)


# ---------------------------------------------------------------------------
# 本地 SQLite 存储
# ---------------------------------------------------------------------------
class LocalSqliteStore:
    """本地 SQLite 数据库存储，带数据源标记与完整性校验。"""

    def __init__(self, db_path: str = MARKET_DB):
        self.db_path = db_path
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS daily_bars (
                    symbol TEXT,
                    dt TEXT,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    amount REAL,
                    adjust_factor REAL,
                    turnover_rate REAL,
                    is_st INTEGER,
                    is_suspended INTEGER,
                    limit_up REAL,
                    limit_down REAL,
                    source TEXT DEFAULT 'BAOSTOCK',
                    PRIMARY KEY (symbol, dt)
                )
            """)
            # 兼容旧表：补齐 source 列
            cols = [r[1] for r in cursor.execute("PRAGMA table_info(daily_bars)").fetchall()]
            if "source" not in cols:
                cursor.execute("ALTER TABLE daily_bars ADD COLUMN source TEXT DEFAULT 'BAOSTOCK'")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS instruments (
                    symbol TEXT PRIMARY KEY,
                    name TEXT,
                    ipo_date TEXT,
                    industry TEXT,
                    updated_at TEXT
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)
            conn.commit()

    def save_bars(self, bars: List[BarData], validate: bool = True) -> Tuple[int, List[dict]]:
        """写入 K 线，返回 (成功条数, 违规列表)。校验不过的 bar 不写入。"""
        if not bars:
            return 0, []
        good, violations = validate_bars(bars) if validate else (list(bars), [])
        if good:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                for b in good:
                    cursor.execute("""
                        INSERT OR REPLACE INTO daily_bars
                        (symbol, dt, open, high, low, close, volume, amount, adjust_factor, turnover_rate, is_st, is_suspended, limit_up, limit_down, source)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        b.symbol, b.dt, b.open, b.high, b.low, b.close,
                        b.volume, b.amount, b.adjust_factor, b.turnover_rate,
                        1 if b.is_st else 0, 1 if b.is_suspended else 0,
                        b.limit_up, b.limit_down, b.source.value
                    ))
                conn.commit()
        return len(good), violations

    def load_bars(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        sources: Optional[set] = None,
    ) -> List[BarData]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            query = "SELECT symbol, dt, open, high, low, close, volume, amount, adjust_factor, turnover_rate, is_st, is_suspended, limit_up, limit_down, source FROM daily_bars WHERE symbol = ?"
            params: list = [symbol]
            if start_date:
                query += " AND dt >= ?"
                params.append(start_date)
            if end_date:
                query += " AND dt <= ?"
                params.append(end_date)
            if sources is not None:
                srcs = [s.value for s in sources]
                query += f" AND source IN ({','.join('?' * len(srcs))})"
                params.extend(srcs)
            query += " ORDER BY dt ASC"
            cursor.execute(query, params)
            rows = cursor.fetchall()

            bars = []
            for r in rows:
                try:
                    source = DataSource(r[14]) if r[14] else DataSource.BAOSTOCK
                except ValueError:
                    source = DataSource.BAOSTOCK
                bars.append(BarData(
                    symbol=r[0], dt=r[1], open=r[2], high=r[3], low=r[4], close=r[5],
                    volume=r[6], amount=r[7],
                    adjust_factor=r[8] if r[8] is not None else 1.0,
                    turnover_rate=r[9], is_st=bool(r[10]), is_suspended=bool(r[11]),
                    limit_up=r[12], limit_down=r[13], source=source,
                ))
            return bars

    def list_saved_symbols(self, sources: Optional[set] = None) -> List[str]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            if sources is not None:
                srcs = [s.value for s in sources]
                q = f"SELECT DISTINCT symbol FROM daily_bars WHERE source IN ({','.join('?' * len(srcs))}) ORDER BY symbol"
                cursor.execute(q, srcs)
            else:
                cursor.execute("SELECT DISTINCT symbol FROM daily_bars ORDER BY symbol")
            return [row[0] for row in cursor.fetchall()]

    def corrupt_stats(self) -> Dict[str, int]:
        """统计当前数据库中的污染行数。"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM daily_bars WHERE close > 1e6 OR open > 1e6 OR high > 1e6 OR low > 1e6 OR close <= 0")
            return {"corrupt_bars": cursor.fetchone()[0]}

    def save_instruments(self, instruments: List[Dict[str, str]]):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            now = datetime.now().isoformat()
            for inst in instruments:
                cursor.execute("""
                    INSERT OR REPLACE INTO instruments (symbol, name, ipo_date, industry, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (inst["symbol"], inst["name"], inst.get("ipo_date", ""), inst.get("industry", ""), now))
            conn.commit()

    def get_instruments(self) -> List[Dict[str, str]]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT symbol, name, ipo_date, industry FROM instruments")
            rows = cursor.fetchall()
            return [{"symbol": r[0], "name": r[1], "ipo_date": r[2], "industry": r[3]} for r in rows]


# ---------------------------------------------------------------------------
# Baostock
# ---------------------------------------------------------------------------
class BaostockProvider(MarketDataProvider):
    """Baostock free data provider for A-share historical market data."""

    def __init__(self):
        self._logged_in = False

    def _ensure_login(self):
        if not self._logged_in:
            import baostock as bs
            lg = bs.login()
            if lg.error_code == '0':
                self._logged_in = True
            else:
                raise RuntimeError(f"Baostock 登录失败: {lg.error_msg}")

    def _logout(self):
        if self._logged_in:
            try:
                import baostock as bs
                bs.logout()
            except Exception:
                pass
            self._logged_in = False

    def list_instruments(self) -> List[Dict[str, str]]:
        self._ensure_login()
        import baostock as bs
        rs = bs.query_all_stock(day=datetime.now().strftime("%Y-%m-%d"))
        stocks = []
        if rs.error_code == '0':
            while (rs.error_code == '0') and rs.next():
                row = rs.get_row_data()
                if row[0].startswith(("sh.60", "sz.00", "sz.30", "sh.68")):
                    symbol = row[0].replace("sh.", "").replace("sz.", "")
                    prefix = "SH" if row[0].startswith("sh.") else "SZ"
                    stocks.append({
                        "symbol": f"{symbol}.{prefix}",
                        "raw_code": row[0],
                        "name": row[2],
                        "ipo_date": "",
                        "industry": ""
                    })
        return stocks

    def get_calendar(self, start_date: str, end_date: str) -> List[str]:
        self._ensure_login()
        import baostock as bs
        rs = bs.query_trade_dates(start_date=start_date, end_date=end_date)
        dates = []
        if rs.error_code == '0':
            while (rs.error_code == '0') and rs.next():
                row = rs.get_row_data()
                if row[1] == '1':
                    dates.append(row[0])
        return dates

    def download_bars(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        adjust: str = "qfq",
    ) -> List[BarData]:
        """下载原始价格 + 复权因子。

        不复权价格存 open/high/low/close；adj_factor(t) = 后复权close(t) / 不复权close(t)。
        禁止直接把「以今天为锚点的前复权价」作为历史盲测输入。
        """
        self._ensure_login()
        import baostock as bs

        code = symbol.lower()
        if code.endswith(".sh"):
            bs_code = "sh." + code.split(".")[0]
        elif code.endswith(".sz"):
            bs_code = "sz." + code.split(".")[0]
        elif "." in code:
            parts = code.split(".")
            bs_code = parts[1] + "." + parts[0]
        else:
            bs_code = "sh." + code if code.startswith("6") else "sz." + code

        fields = "date,code,open,high,low,close,volume,amount,adjustflag,turn,tradestatus,isST"

        # 1) 不复权价格（用于撮合、涨跌停、费用）
        raw_rows = {}
        rs = bs.query_history_k_data_plus(
            bs_code, fields, start_date=start_date, end_date=end_date,
            frequency="d", adjustflag="3"
        )
        if rs.error_code == '0':
            while (rs.error_code == '0') and rs.next():
                row = rs.get_row_data()
                raw_rows[row[0]] = row

        # 2) 后复权价格（用于推导复权因子）
        hfq_close = {}
        rs2 = bs.query_history_k_data_plus(
            bs_code, "date,close", start_date=start_date, end_date=end_date,
            frequency="d", adjustflag="1"
        )
        if rs2.error_code == '0':
            while (rs2.error_code == '0') and rs2.next():
                row = rs2.get_row_data()
                hfq_close[row[0]] = float(row[1]) if row[1] else 0.0

        bars: List[BarData] = []
        for dt in sorted(raw_rows.keys()):
            row = raw_rows[dt]
            try:
                op = float(row[2]) if row[2] else 0.0
                hi = float(row[3]) if row[3] else 0.0
                lo = float(row[4]) if row[4] else 0.0
                cl = float(row[5]) if row[5] else 0.0
                vol = float(row[6]) if row[6] else 0.0
                amt = float(row[7]) if row[7] else 0.0
                turn = float(row[9]) if (len(row) > 9 and row[9]) else None
                trade_status = int(row[10]) if (len(row) > 10 and row[10]) else 1
                is_st = int(row[11]) == 1 if (len(row) > 11 and row[11]) else False

                # 复权因子 = 后复权close / 不复权close
                hq = hfq_close.get(dt, 0.0)
                adj_factor = round(hq / cl, 10) if (cl > 0 and hq > 0) else 1.0

                if op > 0 and cl > 0:
                    bars.append(BarData(
                        symbol=symbol, dt=dt, open=op, high=hi, low=lo, close=cl,
                        volume=vol, amount=amt, adjust_factor=adj_factor,
                        turnover_rate=turn, is_st=is_st,
                        is_suspended=(trade_status == 0), source=DataSource.BAOSTOCK,
                    ))
            except (ValueError, IndexError):
                continue
        return bars


# ---------------------------------------------------------------------------
# Mock（演示用，有界随机游走，绝不写入正式库）
# ---------------------------------------------------------------------------
class MockDataProvider(MarketDataProvider):
    """Deterministic, bounded random-walk mock provider for demo/tests only."""

    def __init__(self, seed: int = 42):
        self.seed = seed

    def list_instruments(self) -> List[Dict[str, str]]:
        return [
            {"symbol": "600519.SH", "name": "贵州茅台(DEMO)", "ipo_date": "2001-08-27", "industry": "白酒"},
            {"symbol": "000001.SZ", "name": "平安银行(DEMO)", "ipo_date": "1991-04-03", "industry": "银行"},
            {"symbol": "300750.SZ", "name": "宁德时代(DEMO)", "ipo_date": "2018-06-11", "industry": "新能源"},
            {"symbol": "601318.SH", "name": "中国平安(DEMO)", "ipo_date": "2007-03-01", "industry": "保险"},
        ]

    def get_calendar(self, start_date: str, end_date: str) -> List[str]:
        cur = datetime.strptime(start_date, "%Y-%m-%d")
        end = datetime.strptime(end_date, "%Y-%m-%d")
        days = []
        while cur <= end:
            if cur.weekday() < 5:
                days.append(cur.strftime("%Y-%m-%d"))
            cur += timedelta(days=1)
        return days

    def download_bars(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        adjust: str = "qfq",
    ) -> List[BarData]:
        calendar = self.get_calendar(start_date, end_date)
        bars: List[BarData] = []

        # 可复现有界随机游走：日收益率限制在 ±2%，价格始终为正、有限
        rng = random.Random(self.seed)
        base_price = 100.0 if "600519" in symbol else 20.0
        price = base_price
        for i, dt in enumerate(calendar):
            # 有界日收益率：均值回归 + 噪声，限制在 [-0.02, 0.02]
            daily_ret = max(-0.02, min(0.02, rng.gauss(0.0002, 0.008)))
            open_p = round(price * (1.0 + rng.uniform(-0.005, 0.005)), 2)
            close_p = round(open_p * (1.0 + daily_ret), 2)
            high_p = round(max(open_p, close_p) * (1.0 + abs(rng.uniform(0.0, 0.01))), 2)
            low_p = round(min(open_p, close_p) * (1.0 - abs(rng.uniform(0.0, 0.01))), 2)
            low_p = max(0.01, low_p)
            vol = round(500000 + abs(rng.gauss(0, 400000)))
            amt = round(vol * close_p, 2)

            bars.append(BarData(
                symbol=symbol, dt=dt, open=open_p, high=high_p, low=low_p, close=close_p,
                volume=vol, amount=amt, adjust_factor=1.0, turnover_rate=1.8,
                is_st=False, is_suspended=False, source=DataSource.MOCK,
            ))
            price = close_p
        return bars
