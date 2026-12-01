"""
data_fetcher.py
Binance (ccxt) ve BIST100/NASDAQ (yfinance) için OHLCV veri çekme katmanı.
"""
import logging
import ccxt
import pandas as pd
import yfinance as yf

logger = logging.getLogger("data_fetcher")

_binance = ccxt.binance({
    "enableRateLimit": True,
    "options": {"defaultType": "spot"},
})


def fetch_binance_ohlcv(symbol: str, timeframe: str = "1h", limit: int = 300) -> pd.DataFrame:
    """
    Binance'ten OHLCV verisi çeker ve standart bir DataFrame'e dönüştürür.
    Kolonlar: open, high, low, close, volume (index: timestamp)
    """
    try:
        raw = _binance.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    except Exception as e:
        logger.error(f"[Binance] {symbol} {timeframe} verisi çekilemedi: {e}")
        return pd.DataFrame()

    df = pd.DataFrame(raw, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
    df.set_index("timestamp", inplace=True)
    df = df.astype(float)
    df.attrs["symbol"] = symbol
    df.attrs["timeframe"] = timeframe
    return df


def fetch_yfinance_ohlcv(symbol: str, interval: str = "1h", lookback_days: int = 30) -> pd.DataFrame:
    """
    BIST100 (.IS uzantılı) ve NASDAQ hisseleri için yfinance üzerinden veri çeker.
    NOT: yfinance intraday veri için sınırlı geçmiş sağlar (örn. 15m -> son ~60 gün).
    """
    period = f"{lookback_days}d" if interval != "1d" else "2y"
    try:
        raw = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=True)
    except Exception as e:
        logger.error(f"[yfinance] {symbol} {interval} verisi çekilemedi: {e}")
        return pd.DataFrame()

    if raw.empty:
        return raw

    # MultiIndex kolon sorunu (bazı yfinance sürümleri MultiIndex döndürür)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)

    raw.columns = [c.lower() for c in raw.columns]
    raw = raw[["open", "high", "low", "close", "volume"]].astype(float)
    raw.attrs["symbol"] = symbol
    raw.attrs["timeframe"] = interval
    return raw


def fetch_multi_timeframe(symbol: str, market: str, timeframes: list) -> dict:
    """
    Bir sembol için birden çok zaman dilimini tek seferde çeker.
    market: 'crypto' | 'bist' | 'nasdaq'
    """
    result = {}
    for tf in timeframes:
        if market == "crypto":
            df = fetch_binance_ohlcv(symbol, timeframe=tf)
        else:
            df = fetch_yfinance_ohlcv(symbol, interval=tf)
        if not df.empty:
            result[tf] = df
    return result
