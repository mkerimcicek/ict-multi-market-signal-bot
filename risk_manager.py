"""
risk_manager.py
Komisyon Kalkanı (Pre-Trade Commission Check), Risk:Ödül hesaplaması
ve pozisyon boyutlandırma fonksiyonları.
"""
from dataclasses import dataclass
from typing import Optional
import config


@dataclass
class RiskCheckResult:
    passed: bool
    rr_ratio: float
    entry_commission: float
    exit_commission: float
    total_commission: float
    commission_to_profit_ratio: float
    position_size: float
    reject_reason: Optional[str] = None


def calculate_rr(entry: float, stop_loss: float, take_profit: float, direction: str) -> float:
    """Risk:Ödül oranını hesaplar."""
    if direction == "LONG":
        risk = entry - stop_loss
        reward = take_profit - entry
    else:
        risk = stop_loss - entry
        reward = entry - take_profit

    if risk <= 0:
        return 0.0
    return round(reward / risk, 2)


def calculate_position_size(account_balance: float, entry: float, stop_loss: float,
                             risk_per_trade: float = config.ACCOUNT_RISK_PER_TRADE) -> float:
    """
    Hesap bakiyesinin sabit bir yüzdesini (örn. %1) riske ederek pozisyon
    büyüklüğünü (miktar / adet) hesaplar.
    """
    risk_amount = account_balance * risk_per_trade
    price_risk = abs(entry - stop_loss)
    if price_risk <= 0:
        return 0.0
    return round(risk_amount / price_risk, 6)


def commission_shield_check(entry: float, stop_loss: float, take_profit: float,
                             direction: str,
                             account_balance: float = config.DEFAULT_ACCOUNT_BALANCE_USDT,
                             maker_fee: float = config.MAKER_FEE_RATE) -> RiskCheckResult:
    """
    "Pre-Trade Commission Check" (Komisyon Kalkanı) algoritması.

    Kurallar:
      1) RR oranı >= config.MIN_RISK_REWARD olmalı (varsayılan 1:2)
      2) Toplam komisyon, beklenen kârın %config.MAX_COMMISSION_RATIO'sini GEÇEMEZ
         - Giriş: Limit (maker) emir -> maker_fee
         - Çıkış (TP): OCO'nun limit bacağı -> maker_fee
           (SL tarafı taker olabilir, ancak burada kâr senaryosu -TP- baz alınır,
            çünkü komisyon kalkanının amacı "kârı komisyonların yemesini" engellemektir)
    """
    rr = calculate_rr(entry, stop_loss, take_profit, direction)
    qty = calculate_position_size(account_balance, entry, stop_loss)

    if qty <= 0:
        return RiskCheckResult(False, rr, 0, 0, 0, 0, 0, reject_reason="Geçersiz pozisyon boyutu (SL == Entry)")

    expected_profit = abs(take_profit - entry) * qty
    entry_commission = entry * qty * maker_fee
    exit_commission = take_profit * qty * maker_fee
    total_commission = entry_commission + exit_commission

    commission_ratio = total_commission / expected_profit if expected_profit > 0 else float("inf")

    # --- KURAL 1: Minimum RR ---
    if rr < config.MIN_RISK_REWARD:
        return RiskCheckResult(False, rr, entry_commission, exit_commission, total_commission,
                                commission_ratio, qty,
                                reject_reason=f"RR yetersiz ({rr} < {config.MIN_RISK_REWARD})")

    # --- KURAL 2: Komisyon Kalkanı ---
    if commission_ratio > config.MAX_COMMISSION_RATIO:
        return RiskCheckResult(False, rr, entry_commission, exit_commission, total_commission,
                                commission_ratio, qty,
                                reject_reason=(f"Komisyon/Kâr oranı çok yüksek "
                                               f"(%{commission_ratio*100:.2f} > %{config.MAX_COMMISSION_RATIO*100:.0f})"))

    return RiskCheckResult(True, rr, entry_commission, exit_commission, total_commission, commission_ratio, qty)
