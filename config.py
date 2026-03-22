import os
from dotenv import load_dotenv

load_dotenv()

# ── Search ────────────────────────────────────────────────────────────────────
SEARCH_QUERY = os.getenv("SEARCH_QUERY", "8845HS laptop")

# ── Schedule (Turkey = UTC+3, no DST) ────────────────────────────────────────
# Cron fires at these UTC hours → 10,13,16,19,22 TR
SCHEDULE_UTC_HOURS = [7, 10, 13, 16, 19]

# ── Email ─────────────────────────────────────────────────────────────────────
SMTP_HOST        = "smtp.gmail.com"
SMTP_PORT        = 587
EMAIL_SENDER     = os.getenv("EMAIL_SENDER")
EMAIL_PASSWORD   = os.getenv("EMAIL_APP_PASSWORD")
EMAIL_RECIPIENT  = os.getenv("EMAIL_RECIPIENT")

# ── ScraperAPI (free tier fallback — leave empty to disable) ──────────────────
SCRAPERAPI_KEY = os.getenv("SCRAPERAPI_KEY", "")

# ── Scraping ──────────────────────────────────────────────────────────────────
REQUEST_TIMEOUT     = 20    # seconds for requests library
PAGE_LOAD_TIMEOUT   = 30    # seconds for Playwright
MIN_DELAY           = 2.0   # polite delay between requests (seconds)
MAX_DELAY           = 5.0
MAX_RESULTS_PER_SITE = 50   # per site limit (generous — real filter is in main.py)
PRICE_FLOOR         = 30_000  # TL — minimum price (filters out cheap unrelated items)
PRICE_CEILING       = 45_000  # TL — maximum price
TITLE_KEYWORD       = "8845"  # Product name must contain this (case-insensitive)

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_FILE         = "logs/monitor.log"
LOG_MAX_BYTES    = 5 * 1024 * 1024   # 5 MB
LOG_BACKUP_COUNT = 3

# ── Price history file ────────────────────────────────────────────────────────
PRICE_HISTORY_FILE = "price_history.json"
