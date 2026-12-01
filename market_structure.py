"""
market_structure.py
Swing High/Low tespiti ve piyasa yapısı (BOS / ChoCh) analizinin ortak alt yapısı.
strategy_ict.py tarafından kullanılır.
"""
import numpy as np
import pandas as pd


def detect_swing_points(df: pd.DataFrame, lookback: int = 5) -> pd.DataFrame:
    """
    Fraktal mantığıyla swing high / swing low noktalarını tespit eder.
    Bir mum, solundaki ve sağındaki 'lookback' kadar mumdan daha yüksek/düşükse
    swing high / swing low olarak işaretlenir.
    """
    df = df.copy()
    highs = df["high"].values
    lows = df["low"].values
    n = len(df)

    swing_high = np.full(n, np.nan)
    swing_low = np.full(n, np.nan)

    for i in range(lookback, n - lookback):
        window_high = highs[i - lookback: i + lookback + 1]
        window_low = lows[i - lookback: i + lookback + 1]
        if highs[i] == window_high.max() and np.argmax(window_high) == lookback:
            swing_high[i] = highs[i]
        if lows[i] == window_low.min() and np.argmin(window_low) == lookback:
            swing_low[i] = lows[i]

    df["swing_high"] = swing_high
    df["swing_low"] = swing_low
    return df


def market_structure_events(df: pd.DataFrame, lookback: int = 5) -> pd.DataFrame:
    """
    BOS (Break of Structure) ve ChoCh (Change of Character) olaylarını üretir.

    Mantık:
    - Trend yönü, en son geçerli swing noktalarına göre takip edilir.
    - Trend yönündeki kırılım -> BOS (trendin devamı)
    - Trend yönünün TERSİNDEKİ kırılım -> ChoCh (olası trend dönüşü)
    """
    df = detect_swing_points(df, lookback=lookback)
    n = len(df)

    last_swing_high = None
    last_swing_low = None
    trend = None  # 'up' | 'down'
    events = [None] * n

    for i in range(n):
        close = df["close"].iloc[i]

        if not np.isnan(df["swing_high"].iloc[i]):
            last_swing_high = df["swing_high"].iloc[i]
        if not np.isnan(df["swing_low"].iloc[i]):
            last_swing_low = df["swing_low"].iloc[i]

        if last_swing_high is None or last_swing_low is None:
            continue

        if close > last_swing_high:
            events[i] = "BOS_UP" if trend in (None, "up") else "CHOCH_UP"
            trend = "up"
            last_swing_high = close  # referans güncellenir, tekrar tetiklenmesin
        elif close < last_swing_low:
            events[i] = "BOS_DOWN" if trend in (None, "down") else "CHOCH_DOWN"
            trend = "down"
            last_swing_low = close

    df["structure_event"] = events

    # Trend sütunu (ileri doldurma mantığıyla): 'bullish' / 'bearish'
    current_trend = None
    trend_col = []
    for e in events:
        if e in ("BOS_UP", "CHOCH_UP"):
            current_trend = "bullish"
        elif e in ("BOS_DOWN", "CHOCH_DOWN"):
            current_trend = "bearish"
        trend_col.append(current_trend)
    df["trend"] = trend_col

    return df
