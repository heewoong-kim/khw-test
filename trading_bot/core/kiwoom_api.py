"""
키움 Open API+ 연결 모듈 (Windows COM/ActiveX 기반)
"""
import time
from typing import Optional
from loguru import logger

try:
    from pykiwoom.kiwoom import Kiwoom
    KIWOOM_AVAILABLE = True
except ImportError:
    KIWOOM_AVAILABLE = False
    logger.warning("pykiwoom 미설치 - 시뮬레이션 모드로 실행됩니다.")

from config.settings import IS_REAL_ACCOUNT


class KiwoomAPI:

    def __init__(self):
        self.kiwoom: Optional[object] = None
        self.is_connected = False
        self.account_no = ""

    def connect(self) -> bool:
        if not KIWOOM_AVAILABLE:
            logger.info("[시뮬레이션] 키움 API 연결")
            self.is_connected = True
            return True
        try:
            self.kiwoom = Kiwoom()
            self.kiwoom.CommConnect(block=True)
            if self.kiwoom.GetConnectState() == 1:
                accounts = self.kiwoom.GetLoginInfo("ACCNO").split(";")
                self.account_no = accounts[0].strip()
                logger.info(f"키움 API 연결 성공 | 계좌: {self.account_no}")
                self.is_connected = True
                return True
            logger.error("키움 API 연결 실패")
            return False
        except Exception as e:
            logger.error(f"키움 API 연결 오류: {e}")
            return False

    def get_stock_list(self, market: str = "0") -> list[str]:
        if not KIWOOM_AVAILABLE:
            return ["005930", "000660", "035420", "051910", "006400"]
        codes = self.kiwoom.GetCodeListByMarket(market)
        return [c for c in codes.split(";") if c.strip()]

    def get_ohlcv(self, code: str, start: str, end: str = "") -> "pd.DataFrame":
        import pandas as pd
        if not KIWOOM_AVAILABLE:
            return self._dummy_ohlcv(code, start)
        try:
            df = self.kiwoom.block_request(
                "opt10081",
                종목코드=code,
                기준일자=end or "",
                수정주가구분=1,
                output="주식일봉차트조회",
                next=0,
            )
            df = df[df["일자"] >= start].copy()
            df["일자"] = pd.to_datetime(df["일자"])
            df = df.rename(columns={"일자": "date", "시가": "open", "고가": "high",
                                     "저가": "low", "현재가": "close", "거래량": "volume"})
            for col in ["open", "high", "low", "close", "volume"]:
                df[col] = df[col].astype(float).abs()
            return df.sort_values("date").reset_index(drop=True)
        except Exception as e:
            logger.error(f"{code} OHLCV 조회 오류: {e}")
            return pd.DataFrame()

    def get_current_price(self, code: str) -> dict:
        if not KIWOOM_AVAILABLE:
            return {"code": code, "price": 50000, "volume": 100000, "market_cap": 1000}
        try:
            data = self.kiwoom.block_request("opt10001", 종목코드=code,
                                              output="주식기본정보", next=0)
            return {
                "code": code,
                "price": abs(int(data.iloc[0]["현재가"])),
                "volume": abs(int(data.iloc[0]["거래량"])),
                "market_cap": abs(int(data.iloc[0]["시가총액"])) // 100_000_000,
            }
        except Exception as e:
            logger.error(f"{code} 현재가 조회 오류: {e}")
            return {}

    def get_balance(self) -> dict:
        if not KIWOOM_AVAILABLE:
            return {"cash": 10_000_000, "total_eval": 10_000_000, "positions": {}}
        try:
            df = self.kiwoom.block_request(
                "opw00018", 계좌번호=self.account_no, 비밀번호="",
                비밀번호입력매체구분="00", 조회구분=1, output="계좌평가잔고개요", next=0,
            )
            cash = abs(int(df.iloc[0]["d+2출금가능금액"]))
            total_eval = abs(int(df.iloc[0]["총평가금액"]))
            pos_df = self.kiwoom.block_request(
                "opw00018", 계좌번호=self.account_no, 비밀번호="",
                비밀번호입력매체구분="00", 조회구분=1, output="계좌평가잔고내역", next=0,
            )
            positions = {}
            for _, row in pos_df.iterrows():
                code = row["종목번호"].replace("A", "")
                positions[code] = {
                    "name": row["종목명"], "qty": int(row["보유수량"]),
                    "avg_price": abs(int(row["매입가"])),
                    "current_price": abs(int(row["현재가"])),
                    "profit_rate": float(row["수익률(%)"]),
                }
            return {"cash": cash, "total_eval": total_eval, "positions": positions}
        except Exception as e:
            logger.error(f"잔고 조회 오류: {e}")
            return {}

    def send_order(self, order_type: int, code: str, qty: int,
                   price: int = 0, order_name: str = "") -> bool:
        if not KIWOOM_AVAILABLE:
            action = "매수" if order_type == 1 else "매도"
            logger.info(f"[시뮬레이션] {action} | {code} {qty}주 @ {'시장가' if price == 0 else price}")
            return True
        try:
            hoga_gb = "03" if price == 0 else "00"
            result = self.kiwoom.SendOrder(
                order_name or f"order_{code}", "0101", self.account_no,
                order_type, code, qty, price, hoga_gb, "",
            )
            if result == 0:
                logger.info(f"주문 성공 | {order_type} {code} {qty}주")
                return True
            logger.error(f"주문 실패 | result={result}")
            return False
        except Exception as e:
            logger.error(f"주문 오류: {e}")
            return False

    def _dummy_ohlcv(self, code: str, start: str) -> "pd.DataFrame":
        import pandas as pd
        import numpy as np
        np.random.seed(hash(code) % 2**31)
        dates = pd.date_range(start=start, periods=300, freq="B")
        price = 50000 * (1 + np.random.randn(len(dates)) * 0.02).cumprod()
        return pd.DataFrame({
            "date": dates,
            "open":  price * (1 + np.random.uniform(-0.01, 0.01, len(dates))),
            "high":  price * (1 + np.random.uniform(0, 0.03, len(dates))),
            "low":   price * (1 - np.random.uniform(0, 0.03, len(dates))),
            "close": price,
            "volume": np.random.randint(50000, 500000, len(dates)),
        })
