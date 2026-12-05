"""포지션 관리 및 리스크 관리"""
import json
from pathlib import Path
from datetime import datetime
from loguru import logger

from core.kiwoom_api import KiwoomAPI
from config.settings import (
    MAX_POSITION_SIZE, MAX_POSITIONS,
    STOP_LOSS_RATE, TAKE_PROFIT_RATE, TRAILING_STOP_RATE, BASE_DIR,
)

POSITIONS_FILE = BASE_DIR / "data" / "positions.json"


class Position:
    def __init__(self, code: str, name: str, qty: int, avg_price: float, entry_date: str = ""):
        self.code = code
        self.name = name
        self.qty = qty
        self.avg_price = avg_price
        self.entry_date = entry_date or datetime.now().strftime("%Y-%m-%d")
        self.peak_price = avg_price

    @property
    def stop_loss_price(self): return self.avg_price * (1 + STOP_LOSS_RATE)

    @property
    def take_profit_price(self): return self.avg_price * (1 + TAKE_PROFIT_RATE)

    @property
    def trailing_stop_price(self): return self.peak_price * (1 - TRAILING_STOP_RATE)

    def update_peak(self, price: float):
        if price > self.peak_price:
            self.peak_price = price

    def profit_rate(self, price: float) -> float:
        return (price / self.avg_price - 1) * 100

    def to_dict(self) -> dict:
        return {"code": self.code, "name": self.name, "qty": self.qty,
                "avg_price": self.avg_price, "entry_date": self.entry_date,
                "peak_price": self.peak_price}

    @classmethod
    def from_dict(cls, d: dict) -> "Position":
        pos = cls(d["code"], d["name"], d["qty"], d["avg_price"], d["entry_date"])
        pos.peak_price = d.get("peak_price", d["avg_price"])
        return pos


class PositionManager:

    def __init__(self, api: KiwoomAPI):
        self.api = api
        self.positions: dict[str, Position] = {}
        self._load()

    def add_position(self, code: str, name: str, qty: int, price: float):
        if code in self.positions:
            p = self.positions[code]
            total_qty = p.qty + qty
            p.avg_price = (p.qty * p.avg_price + qty * price) / total_qty
            p.qty = total_qty
        else:
            self.positions[code] = Position(code, name, qty, price)
        logger.info(f"매수 {name}({code}) | {qty}주 @ {price:.0f}")
        self._save()

    def remove_position(self, code: str):
        if code in self.positions:
            p = self.positions.pop(code)
            logger.info(f"청산 {p.name}({code})")
            self._save()

    def check_exit_signals(self) -> list[dict]:
        signals = []
        for code, pos in list(self.positions.items()):
            info = self.api.get_current_price(code)
            if not info:
                continue
            price = info["price"]
            pos.update_peak(price)
            reason = None
            if price <= pos.stop_loss_price:
                reason = f"손절 (기준: {pos.stop_loss_price:.0f}원)"
            elif price >= pos.take_profit_price:
                reason = f"익절 (기준: {pos.take_profit_price:.0f}원)"
            elif price <= pos.trailing_stop_price and price > pos.avg_price:
                reason = f"트레일링 스탑 (고점 {pos.peak_price:.0f}원 대비)"
            if reason:
                signals.append({"code": code, "name": pos.name, "reason": reason,
                                 "current_price": price, "profit_rate": pos.profit_rate(price),
                                 "qty": pos.qty})
        return signals

    def can_buy(self, total_assets: float, buy_amount: float) -> bool:
        if len(self.positions) >= MAX_POSITIONS:
            logger.warning(f"최대 보유 종목 수 초과 ({MAX_POSITIONS})")
            return False
        if buy_amount / total_assets > MAX_POSITION_SIZE:
            logger.warning(f"종목당 최대 비중 초과")
            return False
        return True

    def calc_buy_qty(self, total_assets: float, price: float) -> int:
        return max(1, int(total_assets * MAX_POSITION_SIZE / price))

    def _save(self):
        POSITIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(POSITIONS_FILE, "w", encoding="utf-8") as f:
            json.dump({c: p.to_dict() for c, p in self.positions.items()}, f,
                      ensure_ascii=False, indent=2)

    def _load(self):
        if POSITIONS_FILE.exists():
            with open(POSITIONS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.positions = {c: Position.from_dict(d) for c, d in data.items()}
            logger.info(f"포지션 로드: {len(self.positions)}종목")

    def summary(self) -> str:
        lines = [f"[보유 종목: {len(self.positions)}개]"]
        for code, pos in self.positions.items():
            info = self.api.get_current_price(code)
            price = info.get("price", 0) if info else 0
            pnl = pos.profit_rate(price) if price else 0
            lines.append(f"  {pos.name}({code}) | {pos.qty}주 | "
                         f"매입가 {pos.avg_price:.0f} | 현재 {price:,} | {pnl:+.1f}%")
        return "\n".join(lines)
