import os
from dotenv import load_dotenv

load_dotenv()

# ── Search ────────────────────────────────────────────────────────────────────
SEARCH_CPU   = os.getenv("SEARCH_CPU", "Ryzen 8845HS")
SEARCH_RAM   = os.getenv("SEARCH_RAM", "16 GB")
SEARCH_QUERY = f"{SEARCH_CPU} {SEARCH_RAM}"

# ── Schedule (Turkey = UTC+3, no DST) ────────────────────────────────────────
# Cron fires at these UTC hours → 10,13,16,19,22 TR
SCHEDULE_UTC_HOURS = [7, 10, 13, 16, 19]

# ── Email ─────────────────────────────────────────────────────────────────────
SMTP_HOST        = "smtp.gmail.com"
SMTP_PORT        = 587
EMAIL_SENDER     = os.getenv("EMAIL_SENDER")
EMAIL_PASSWORD   = os.getenv("EMAIL_APP_PASSWORD")
EMAIL_RECIPIENT  = os.getenv("EMAIL_RECIPIENT")

# ── Scraping ──────────────────────────────────────────────────────────────────
REQUEST_TIMEOUT     = 20    # seconds for requests library
PAGE_LOAD_TIMEOUT   = 30    # seconds for Playwright
MIN_DELAY           = 2.0   # polite delay between requests (seconds)
MAX_DELAY           = 5.0
MAX_RESULTS_PER_SITE = 50   # per site limit (generous — real filter is price ceiling)
PRICE_CEILING       = 45_000  # TL — only include results under this price

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_FILE         = "logs/monitor.log"
LOG_MAX_BYTES    = 5 * 1024 * 1024   # 5 MB
LOG_BACKUP_COUNT = 3

# ── Price history file ────────────────────────────────────────────────────────
PRICE_HISTORY_FILE = "price_history.json"
