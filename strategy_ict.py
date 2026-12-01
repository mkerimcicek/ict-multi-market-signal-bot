"""
strategy_ict.py
ICT / Smart Money Concepts (SMC) tespit algoritmaları:
  - Fair Value Gap (FVG)
  - Order Block (OB)
  - Change of Character (ChoCh) / Break of Structure (BOS)  [market_structure.py]
  - Likidite Alımı (Liquidity Sweep)

Ve bunları birleştirerek Multi-Timeframe (MTF) işlem setup'ı üreten ana fonksiyonlar.
"""
import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Optional, Literal

from market_structure import detect_swing_points, market_structure_events
import config


@dataclass
class Setup:
    symbol: str
    direction: str          # 'LONG' | 'SHORT'
    concept: str             # Örn: "1H FVG + ChoCh + Liquidite Alımı"
    entry: float
    stop_loss: float
    take_profit: float
    rr: float
    bias_timeframe: str
    entry_timeframe: str
    htf_trend: str


# ---------------------------------------------------------------------------
# 1) FAIR VALUE GAP (FVG)
# ---------------------------------------------------------------------------
def detect_fvg(df: pd.DataFrame, min_gap_percent: float = config.FVG_MIN_GAP_PERCENT) -> pd.DataFrame:
    """
    3 mumluk klasik ICT FVG mantığı:

    Bullish FVG (i. mumda tespit edilir, i-2/i-1/i mumlarına bakılır):
        candle[i].low > candle[i-2].high  ->  boşluk = [candle[i-2].high, candle[i].low]

    Bearish FVG:
        candle[i].high < candle[i-2].low  ->  boşluk = [candle[i].high, candle[i-2].low]
    """
    df = df.copy()
    n = len(df)
    fvg_type = [None] * n
    fvg_top = np.full(n, np.nan)
    fvg_bottom = np.full(n, np.nan)

    highs = df["high"].values
    lows = df["low"].values

    for i in range(2, n):
        candle_1_high = highs[i - 2]
        candle_1_low = lows[i - 2]
        candle_3_high = highs[i]
        candle_3_low = lows[i]

        gap_up = candle_3_low - candle_1_high
        if gap_up > 0 and (gap_up / candle_1_high) * 100 >= min_gap_percent:
            fvg_type[i] = "bullish"
            fvg_top[i] = candle_3_low
            fvg_bottom[i] = candle_1_high

        gap_down = candle_1_low - candle_3_high
        if gap_down > 0 and (gap_down / candle_1_low) * 100 >= min_gap_percent:
            fvg_type[i] = "bearish"
            fvg_top[i] = candle_1_low
            fvg_bottom[i] = candle_3_high

    df["fvg_type"] = fvg_type
    df["fvg_top"] = fvg_top
    df["fvg_bottom"] = fvg_bottom

    # FVG'nin daha sonra fiyat tarafından doldurulup doldurulmadığını işaretle
    df["fvg_filled"] = False
    for i in range(n):
        if df["fvg_type"].iloc[i] is None:
            continue
        top, bottom = df["fvg_top"].iloc[i], df["fvg_bottom"].iloc[i]
        future_slice = df.iloc[i + 1:]
        if df["fvg_type"].iloc[i] == "bullish":
            filled = (future_slice["low"] <= bottom).any()
        else:
            filled = (future_slice["high"] >= top).any()
        df.iat[i, df.columns.get_loc("fvg_filled")] = bool(filled)

    return df


def get_active_fvgs(df_with_fvg: pd.DataFrame, direction: Optional[str] = None) -> pd.DataFrame:
    """Henüz doldurulmamış (aktif/geçerli) FVG'leri döndürür."""
    mask = (df_with_fvg["fvg_type"].notna()) & (~df_with_fvg["fvg_filled"])
    if direction:
        mask &= (df_with_fvg["fvg_type"] == direction)
    return df_with_fvg[mask]


# ---------------------------------------------------------------------------
# 2) ORDER BLOCK (OB)
# ---------------------------------------------------------------------------
def detect_order_blocks(df: pd.DataFrame, lookback: int = config.OB_LOOKBACK_CANDLES) -> pd.DataFrame:
    """
    Order Block mantığı:

    Bullish OB: Yapısal bir kırılıma (BOS_UP / CHOCH_UP) neden olan impulsif yükseliş
                hareketinden HEMEN ÖNCEKİ son DÜŞÜŞ (kırmızı) mumu.
    Bearish OB: Yapısal bir kırılıma (BOS_DOWN / CHOCH_DOWN) neden olan impulsif düşüş
                hareketinden HEMEN ÖNCEKİ son YÜKSELİŞ (yeşil) mumu.

    Böylece OB, sadece "son ters mum" değil, gerçekten yapı kırılımına yol açan
    kurumsal emir bloğu olarak tanımlanır.
    """
    df = market_structure_events(df, lookback=config.SWING_LOOKBACK)
    n = len(df)

    ob_type = [None] * n
    ob_top = np.full(n, np.nan)
    ob_bottom = np.full(n, np.nan)

    events = df["structure_event"].values
    opens = df["open"].values
    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values

    for i in range(1, n):
        event = events[i]
        if event not in ("BOS_UP", "CHOCH_UP", "BOS_DOWN", "CHOCH_DOWN"):
            continue

        search_start = max(0, i - lookback)

        if event in ("BOS_UP", "CHOCH_UP"):
            for j in range(i, search_start, -1):
                if closes[j] < opens[j]:  # kırmızı mum
                    ob_type[j] = "bullish"
                    ob_top[j] = highs[j]
                    ob_bottom[j] = lows[j]
                    break
        else:
            for j in range(i, search_start, -1):
                if closes[j] > opens[j]:  # yeşil mum
                    ob_type[j] = "bearish"
                    ob_top[j] = highs[j]
                    ob_bottom[j] = lows[j]
                    break

    df["ob_type"] = ob_type
    df["ob_top"] = ob_top
    df["ob_bottom"] = ob_bottom

    # OB'nin daha sonra fiyat tarafından "mitigate" (test) edilip edilmediği
    df["ob_mitigated"] = False
    for i in range(n):
        if df["ob_type"].iloc[i] is None:
            continue
        top, bottom = df["ob_top"].iloc[i], df["ob_bottom"].iloc[i]
        future_slice = df.iloc[i + 1:]
        if df["ob_type"].iloc[i] == "bullish":
            mitigated = (future_slice["low"] <= top).any()
        else:
            mitigated = (future_slice["high"] >= bottom).any()
        df.iat[i, df.columns.get_loc("ob_mitigated")] = bool(mitigated)

    return df


def get_active_order_blocks(df_with_ob: pd.DataFrame, direction: Optional[str] = None) -> pd.DataFrame:
    """Henüz mitigate edilmemiş (aktif) Order Block'ları döndürür."""
    mask = (df_with_ob["ob_type"].notna()) & (~df_with_ob["ob_mitigated"])
    if direction:
        mask &= (df_with_ob["ob_type"] == direction)
    return df_with_ob[mask]


# ---------------------------------------------------------------------------
# 3) LİKİDİTE ALIMI (LIQUIDITY SWEEP)
# ---------------------------------------------------------------------------
def detect_liquidity_sweep(df: pd.DataFrame, lookback: int = config.SWING_LOOKBACK) -> pd.DataFrame:
    """
    Likidite alımı: Fiyatın önceki bir swing high/low seviyesinin ötesine FİTİLLE
    (wick) gidip, o seviyenin İÇİNE kapanması (reddi/rejection).

    sweep_type: 'buy_side'  (swing high üstü alındı, satış beklenir)
                'sell_side' (swing low altı alındı, alış beklenir)
    """
    df = detect_swing_points(df, lookback=lookback)
    n = len(df)

    sweep_type = [None] * n
    swept_level = np.full(n, np.nan)

    last_swing_high = None
    last_swing_low = None

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values

    for i in range(n):
        if not np.isnan(df["swing_high"].iloc[i]):
            last_swing_high = df["swing_high"].iloc[i]
        if not np.isnan(df["swing_low"].iloc[i]):
            last_swing_low = df["swing_low"].iloc[i]

        if last_swing_high is not None:
            if highs[i] > last_swing_high and closes[i] < last_swing_high:
                sweep_type[i] = "buy_side"
                swept_level[i] = last_swing_high

        if last_swing_low is not None:
            if lows[i] < last_swing_low and closes[i] > last_swing_low:
                sweep_type[i] = "sell_side"
                swept_level[i] = last_swing_low

    df["sweep_type"] = sweep_type
    df["swept_level"] = swept_level
    return df


# ---------------------------------------------------------------------------
# 4) MULTI-TIMEFRAME SETUP ÜRETİMİ
# ---------------------------------------------------------------------------
def determine_htf_bias(htf_df: pd.DataFrame) -> Optional[str]:
    """
    4H / 1D verisine göre büyük resim yönünü (bias) belirler.
    Son yapı olayına (BOS/ChoCh) göre 'bullish' / 'bearish' döner.
    """
    structured = market_structure_events(htf_df, lookback=config.SWING_LOOKBACK)
    trend_series = structured["trend"].dropna()
    if trend_series.empty:
        return None
    return trend_series.iloc[-1]


def find_ltf_entry_trigger(ltf_df: pd.DataFrame, bias: str) -> Optional[dict]:
    """
    HTF bias yönünde, LTF (15m/1H) grafikte geçerli bir giriş tetikleyicisi arar:
      1) Likidite alımı (sweep) bias yönünde gerçekleşmiş olmalı
      2) Ardından bias yönünde bir ChoCh oluşmalı
      3) ChoCh'a neden olan hareketteki FVG veya OB, giriş bölgesi olarak kullanılır

    Dönüş: {'direction', 'concept', 'zone_top', 'zone_bottom', 'structure_stop'} veya None
    """
    df = detect_liquidity_sweep(ltf_df)
    df = market_structure_events(df, lookback=config.SWING_LOOKBACK)
    df = detect_fvg(df)
    df = detect_order_blocks(df)

    direction = "bullish" if bias == "bullish" else "bearish"
    target_sweep = "sell_side" if direction == "bullish" else "buy_side"
    target_choch = "CHOCH_UP" if direction == "bullish" else "CHOCH_DOWN"

    for i in range(len(df) - 1, 1, -1):
        if df["structure_event"].iloc[i] != target_choch:
            continue

        window = df.iloc[max(0, i - 20):i]
        if not (window["sweep_type"] == target_sweep).any():
            continue

        post_choch = df.iloc[i:min(len(df), i + 10)]
        fvg_dir = direction
        active_fvg = get_active_fvgs(post_choch, direction=fvg_dir)
        active_ob = get_active_order_blocks(post_choch, direction=fvg_dir)

        zone = None
        concept_parts = ["Likidite Alımı", "ChoCh"]

        if not active_fvg.empty:
            row = active_fvg.iloc[0]
            zone = (row["fvg_bottom"], row["fvg_top"])
            concept_parts.append("FVG")
        elif not active_ob.empty:
            row = active_ob.iloc[0]
            zone = (row["ob_bottom"], row["ob_top"])
            concept_parts.append("Order Block")
        else:
            continue

        stop_series = df["swing_low"] if direction == "bullish" else df["swing_high"]
        stop_candidates = stop_series.iloc[:i].dropna()
        if stop_candidates.empty:
            continue
        structure_stop = stop_candidates.iloc[-1]

        return {
            "direction": "LONG" if direction == "bullish" else "SHORT",
            "concept": " + ".join(concept_parts),
            "zone_bottom": zone[0],
            "zone_top": zone[1],
            "structure_stop": structure_stop,
        }

    return None
