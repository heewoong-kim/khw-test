"""
Blue Dot RS 트레이딩 봇

사용법:
  python main.py              # 실제 매매
  python main.py --dry-run    # 시뮬레이션 (주문 미실행)
  python main.py --screen     # 스크리닝만 실행
"""
import argparse
import time
from datetime import datetime
from loguru import logger

from core.kiwoom_api import KiwoomAPI
from core.position_manager import PositionManager
from strategy.screener import BlueDotScreener
from utils.logger import setup_logger
from config.settings import SCREENING_TIME, MARKET_OPEN, MARKET_CLOSE, POSITION_CHECK_INTERVAL


def is_market_open() -> bool:
    now = datetime.now().strftime("%H:%M")
    return MARKET_OPEN <= now <= MARKET_CLOSE


def is_time(target: str, tolerance_sec: int = 30) -> bool:
    now = datetime.now()
    now_sec = now.hour * 3600 + now.minute * 60 + now.second
    h, m = map(int, target.split(":"))
    return abs(now_sec - (h * 3600 + m * 60)) <= tolerance_sec


class TradingBot:
    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        self.api = KiwoomAPI()
        self.screener: BlueDotScreener | None = None
        self.position_mgr: PositionManager | None = None
        self.candidates = []
        self._screening_done_today = False

    def start(self):
        logger.info("=== Blue Dot 트레이딩 봇 시작 ===")
        if self.dry_run:
            logger.info("[DRY RUN] 실제 주문은 실행되지 않습니다.")
        if not self.api.connect():
            logger.error("API 연결 실패")
            return
        self.screener = BlueDotScreener(self.api)
        self.position_mgr = PositionManager(self.api)
        logger.info(self.position_mgr.summary())
        self._run_loop()

    def _run_loop(self):
        while True:
            try:
                if is_time(SCREENING_TIME) and not self._screening_done_today:
                    logger.info("장 전 Blue Dot 스크리닝 시작...")
                    self.candidates = self.screener.run()
                    self._screening_done_today = True
                    if not self.candidates.empty:
                        logger.info(f"스크리닝 완료 - {len(self.candidates)}개 후보:\n"
                                    + self.candidates[["code", "rs_rank", "current_price"]].to_string())

                if is_market_open():
                    self._check_exit_signals()
                    if not self.candidates.empty and is_time(MARKET_OPEN, tolerance_sec=300):
                        self._execute_buys()

                if datetime.now().hour == 0 and datetime.now().minute < 1:
                    self._screening_done_today = False

                time.sleep(POSITION_CHECK_INTERVAL)
            except KeyboardInterrupt:
                logger.info("봇 종료")
                break
            except Exception as e:
                logger.error(f"메인 루프 오류: {e}")
                time.sleep(5)

    def _check_exit_signals(self):
        for sig in self.position_mgr.check_exit_signals():
            logger.info(f"청산 시그널 | {sig['name']}({sig['code']}) | "
                        f"{sig['reason']} | {sig['profit_rate']:+.1f}%")
            if not self.dry_run:
                ok = self.api.send_order(2, sig["code"], sig["qty"], 0)
                if ok:
                    self.position_mgr.remove_position(sig["code"])
            else:
                logger.info(f"[DRY RUN] 매도 건너뜀: {sig['code']}")

    def _execute_buys(self):
        if self.candidates.empty:
            return
        balance = self.api.get_balance()
        if not balance:
            return
        total_assets = balance["total_eval"]
        cash = balance["cash"]

        for _, row in self.candidates.iterrows():
            code = row["code"]
            if code in self.position_mgr.positions:
                continue
            price = int(row["current_price"])
            qty = self.position_mgr.calc_buy_qty(total_assets, price)
            buy_amount = qty * price
            if buy_amount > cash:
                continue
            if not self.position_mgr.can_buy(total_assets, buy_amount):
                continue
            logger.info(f"매수 | {code} | RS: {row['rs_rank']} | {price:,}원 × {qty}주")
            if not self.dry_run:
                ok = self.api.send_order(1, code, qty, 0, "BlueDot_매수")
                if ok:
                    self.position_mgr.add_position(code, code, qty, price)
                    cash -= buy_amount
            else:
                logger.info(f"[DRY RUN] 매수 건너뜀: {code}")


def screen_only(output_csv: str = ""):
    api = KiwoomAPI()
    if not api.connect():
        return
    result = BlueDotScreener(api).run()
    if result.empty:
        print("Blue Dot 조건 충족 종목 없음")
        return
    print("\n=== Blue Dot 후보 종목 ===")
    print(result.to_string(index=False))
    if output_csv:
        result.to_csv(output_csv, index=False, encoding="utf-8-sig")
        logger.info(f"결과 저장: {output_csv}")


if __name__ == "__main__":
    setup_logger()
    parser = argparse.ArgumentParser(description="Blue Dot RS 트레이딩 봇")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--screen", action="store_true")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    if args.screen:
        screen_only(args.output)
    else:
        TradingBot(dry_run=args.dry_run).start()
