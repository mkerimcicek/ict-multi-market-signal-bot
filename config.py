"""
config.py
Sistem genelinde kullanılan ayarlar, API anahtarları ve piyasa parametreleri.
Hassas bilgiler .env dosyasından okunur (bkz: .env.example).
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# API ANAHTARLARI (.env dosyasından okunur - ASLA kodun içine yazmayın!)
# ---------------------------------------------------------------------------
BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "")
BINANCE_API_SECRET = os.getenv("BINANCE_API_SECRET", "")
BINANCE_TESTNET = os.getenv("BINANCE_TESTNET", "true").lower() == "true"

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")  # opsiyonel - sentiment için

# ---------------------------------------------------------------------------
# TARANACAK PİYASALAR
# ---------------------------------------------------------------------------
CRYPTO_SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]
BIST_SYMBOLS = ["THYAO.IS", "ASELS.IS", "KCHOL.IS", "SISE.IS"]
NASDAQ_SYMBOLS = ["AAPL", "NVDA", "TSLA", "MSFT"]

# ---------------------------------------------------------------------------
# ZAMAN DİLİMLERİ (Multi-Timeframe)
# ---------------------------------------------------------------------------
BIAS_TIMEFRAMES = ["1d", "4h"]      # Büyük yapı / yön (HTF - High Time Frame)
ENTRY_TIMEFRAMES = ["1h", "15m"]    # Giriş tetikleyicisi (LTF - Low Time Frame)

# ---------------------------------------------------------------------------
# RİSK YÖNETİMİ PARAMETRELERİ
# ---------------------------------------------------------------------------
MIN_RISK_REWARD = 2.0            # Minimum 1:2 RR şartı
MAX_COMMISSION_RATIO = 0.10      # Komisyon, beklenen kârın %10'unu geçemez
ACCOUNT_RISK_PER_TRADE = 0.01    # Hesabın %1'i risk edilir (pozisyon boyutlandırma)
DEFAULT_ACCOUNT_BALANCE_USDT = 1000.0  # get_balance() başarısız olursa yedek değer

# Binance komisyon oranları (VIP0, BNB indirimi yoksa varsayılan)
MAKER_FEE_RATE = 0.001   # %0.10 (limit / maker emir)
TAKER_FEE_RATE = 0.001   # %0.10 (market / taker emir)

# ---------------------------------------------------------------------------
# ICT / SMC STRATEJİ PARAMETRELERİ
# ---------------------------------------------------------------------------
SWING_LOOKBACK = 5          # Swing high/low tespiti için sağ-sol mum sayısı
FVG_MIN_GAP_PERCENT = 0.05  # FVG'nin anlamlı sayılması için minimum boşluk (%)
LIQUIDITY_EQUAL_TOLERANCE = 0.001  # Eşit tepe/dip toleransı (%0.1)
OB_LOOKBACK_CANDLES = 15    # Order Block ararken geriye bakılacak mum sayısı

# ---------------------------------------------------------------------------
# TARAMA DÖNGÜSÜ
# ---------------------------------------------------------------------------
SCAN_INTERVAL_SECONDS = {
    "crypto": 60 * 5,     # Kripto 5 dakikada bir taranır (7/24)
    "stocks": 60 * 15,    # Hisseler 15 dakikada bir (piyasa açıkken)
}

LOG_DIR = "logs"
