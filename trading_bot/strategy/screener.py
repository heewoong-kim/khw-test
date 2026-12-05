"""Blue Dot 스크리너"""
import pandas as pd
from datetime import datetime, timedelta
from loguru import logger

from core.kiwoom_api import KiwoomAPI
from strategy.rs_calculator import RSEngine
from config.settings import MIN_RS_PERCENTILE, MIN_MARKET_CAP, MIN_VOLUME


class BlueDotScreener:

    def __init__(self, api: KiwoomAPI):
        self.api = api

    def run(self, markets: list[str] = None) -> pd.DataFrame:
        if markets is None:
            markets = ["0", "10"]

        start_date = (datetime.now() - timedelta(days=400)).strftime("%Y%m%d")

        logger.info("벤치마크(KOSPI) 데이터 조회 중...")
        kospi_ohlcv = self.api.get_ohlcv("0001", start_date)
        if kospi_ohlcv.empty:
            logger.error("KOSPI 데이터 조회 실패")
            return pd.DataFrame()

        benchmark_close = kospi_ohlcv.set_index("date")["close"]
        engine = RSEngine(benchmark_close)

        all_codes = []
        for market in markets:
            all_codes.extend(self.api.get_stock_list(market))
        logger.info(f"총 {len(all_codes)}개 종목 스크리닝 시작")

        candidates = self._prefilter(all_codes)
        logger.info(f"1차 필터(시가총액/거래량) 통과: {len(candidates)}종목")

        stock_data = {}
        for i, code in enumerate(candidates):
            ohlcv = self.api.get_ohlcv(code, start_date)
            if not ohlcv.empty:
                stock_data[code] = ohlcv
            if (i + 1) % 50 == 0:
                logger.info(f"  데이터 수집 {i + 1}/{len(candidates)}")

        result_df = engine.batch_analyze(stock_data)
        if result_df.empty:
            return pd.DataFrame()

        filtered = result_df[
            (result_df["is_blue_dot"]) &
            (result_df["rs_rank"] >= MIN_RS_PERCENTILE)
        ].sort_values("rs_rank", ascending=False).reset_index(drop=True)

        logger.info(f"최종 Blue Dot 후보: {len(filtered)}종목")
        return filtered[["code", "current_price", "price_52w_high", "rs_rank",
                          "rs_raw_score", "rs_new_high", "price_new_high", "is_blue_dot"]]

    def _prefilter(self, codes: list[str]) -> list[str]:
        passed = []
        for code in codes:
            info = self.api.get_current_price(code)
            if not info:
                continue
            if info.get("market_cap", 0) < MIN_MARKET_CAP:
                continue
            if info.get("volume", 0) < MIN_VOLUME:
                continue
            passed.append(code)
        return passed
