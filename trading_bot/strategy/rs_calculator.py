"""
윌리엄 오닐 방식 RS(상대강도) 계산기 + Blue Dot 탐지

Blue Dot 조건:
  RS Line (종목가 / 벤치마크) 이 52주 신고가
  BUT 주가 자체는 아직 52주 신고가가 아닌 경우
"""
import pandas as pd
import numpy as np
from loguru import logger
from config.settings import RS_PERIOD, RS_NEW_HIGH_LOOKBACK, PRICE_HIGH_LOOKBACK


def calc_rs_score(stock_close: pd.Series, benchmark_close: pd.Series) -> float:
    if len(stock_close) < RS_PERIOD:
        return np.nan
    s = stock_close.iloc[-RS_PERIOD:].values
    b = benchmark_close.iloc[-RS_PERIOD:].values

    def pct(arr, period):
        return 0.0 if len(arr) <= period else (arr[-1] / arr[-period] - 1) * 100

    return (
        (pct(s, 63)  - pct(b, 63))  * 2 +
        (pct(s, 126) - pct(b, 126)) +
        (pct(s, 189) - pct(b, 189)) +
        (pct(s, 252) - pct(b, 252))
    )


def calc_rs_line(stock_close: pd.Series, benchmark_close: pd.Series) -> pd.Series:
    s, b = stock_close.align(benchmark_close, join="inner")
    return s / b


def is_rs_new_high(rs_line: pd.Series, lookback: int = RS_NEW_HIGH_LOOKBACK) -> bool:
    if len(rs_line) < lookback + 1:
        return False
    recent = rs_line.iloc[-(lookback + 1):]
    return float(rs_line.iloc[-1]) >= float(recent.iloc[:-1].max())


def is_price_new_high(close: pd.Series, weeks: int = PRICE_HIGH_LOOKBACK) -> bool:
    days = weeks * 5
    if len(close) < days:
        return False
    window = close.iloc[-days:]
    return float(close.iloc[-1]) >= float(window.iloc[:-1].max())


def rank_rs_scores(scores: dict[str, float]) -> dict[str, int]:
    valid = {k: v for k, v in scores.items() if not np.isnan(v)}
    if not valid:
        return {}
    sorted_codes = sorted(valid, key=lambda x: valid[x])
    n = len(sorted_codes)
    return {code: max(1, min(99, int((i / n) * 99) + 1))
            for i, code in enumerate(sorted_codes)}


class RSEngine:

    def __init__(self, benchmark_close: pd.Series):
        self.benchmark = benchmark_close.sort_index()

    def analyze(self, code: str, ohlcv: pd.DataFrame) -> dict:
        if ohlcv.empty or len(ohlcv) < RS_PERIOD:
            return {"code": code, "is_blue_dot": False, "error": "데이터 부족"}

        close = ohlcv.set_index("date")["close"]
        close.index = pd.to_datetime(close.index)

        rs_raw = calc_rs_score(close, self.benchmark)
        rs_line = calc_rs_line(close, self.benchmark)
        rs_nh = is_rs_new_high(rs_line)
        price_nh = is_price_new_high(close)

        return {
            "code": code,
            "rs_raw_score": round(rs_raw, 2),
            "rs_line_current": round(float(rs_line.iloc[-1]), 6),
            "rs_new_high": rs_nh,
            "price_new_high": price_nh,
            "is_blue_dot": rs_nh and not price_nh,
            "current_price": float(close.iloc[-1]),
            "price_52w_high": float(close.iloc[-min(260, len(close)):].max()),
        }

    def batch_analyze(self, stock_data: dict[str, pd.DataFrame]) -> pd.DataFrame:
        results, raw_scores = [], {}
        for code, ohlcv in stock_data.items():
            r = self.analyze(code, ohlcv)
            if "error" not in r:
                raw_scores[code] = r["rs_raw_score"]
                results.append(r)

        ranks = rank_rs_scores(raw_scores)
        for r in results:
            r["rs_rank"] = ranks.get(r["code"], 0)

        df = pd.DataFrame(results)
        if df.empty:
            return df
        df = df.sort_values("rs_rank", ascending=False).reset_index(drop=True)
        logger.info(f"RS 분석 완료: {len(df)}종목 | Blue Dot: {df['is_blue_dot'].sum()}종목")
        return df
