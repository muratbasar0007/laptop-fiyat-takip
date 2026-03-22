"""
HTML email report builder and Gmail SMTP sender.

Three report types:
  1. Price-drop alert   — fiyat düşüşü varsa
  2. Daily full report  — her gün 13:00'te (fiyat değişimi olmasa bile)
  3. Test-period report — 22-24 Mart 2026 arası her çalışmada
"""

import logging
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

from config import SMTP_HOST, SMTP_PORT, EMAIL_SENDER, EMAIL_PASSWORD, EMAIL_RECIPIENT
from models.price_result import PriceResult

logger = logging.getLogger(__name__)

# ── HTML fragments ─────────────────────────────────────────────────────────────

_HEAD = """\
<!DOCTYPE html>
<html lang="tr">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:20px;background:#f0f2f5;font-family:Arial,Helvetica,sans-serif;">
<div style="max-width:820px;margin:0 auto;background:#fff;border-radius:10px;
            overflow:hidden;box-shadow:0 3px 12px rgba(0,0,0,.12);">
"""

_FOOT = """\
  <div style="background:#ecf0f1;padding:12px 24px;font-size:11px;color:#95a5a6;text-align:center;">
    Bu rapor otomatik olarak oluşturulmuştur. Fiyatlar anlık değişkenlik gösterebilir.
  </div>
</div></body></html>
"""

_HEADER_TPL = """\
  <div style="background:{color};padding:20px 24px;color:white;">
    <div style="font-size:11px;letter-spacing:1px;opacity:.8;text-transform:uppercase;">{badge}</div>
    <h1 style="margin:6px 0 0;font-size:20px;">{title}</h1>
    <p style="margin:4px 0 0;opacity:.75;font-size:13px;">{subtitle}</p>
  </div>
"""

_DROP_ROW_TPL = """\
  <tr style="border-bottom:1px solid #eee;">
    <td style="padding:10px 12px;color:#555;font-size:13px;">{site}</td>
    <td style="padding:10px 12px;font-size:13px;max-width:300px;">{name}</td>
    <td style="padding:10px 12px;white-space:nowrap;">
      <span style="color:#999;text-decoration:line-through;font-size:12px;">{old_price}</span><br>
      <span style="color:#c0392b;font-weight:bold;font-size:15px;">{new_price}</span>
      <span style="background:#e74c3c;color:white;font-size:10px;padding:1px 5px;
                   border-radius:8px;margin-left:4px;">-{pct}%</span>
    </td>
    <td style="padding:10px 12px;">
      <a href="{url}" style="color:#2980b9;font-size:13px;">Ürüne Git →</a>
    </td>
  </tr>
"""

_FULL_ROW_TPL = """\
  <tr style="border-bottom:1px solid #eee;">
    <td style="padding:9px 12px;color:#555;font-size:13px;">{site}</td>
    <td style="padding:9px 12px;font-size:13px;max-width:320px;">{name}</td>
    <td style="padding:9px 12px;font-weight:bold;color:#c0392b;white-space:nowrap;">{price}</td>
    <td style="padding:9px 12px;">
      <a href="{url}" style="color:#2980b9;font-size:13px;">Ürüne Git →</a>
    </td>
  </tr>
"""

_TABLE_HEADER_DROP = """\
  <table style="width:100%;border-collapse:collapse;font-size:14px;">
    <thead><tr style="background:#ecf0f1;">
      <th style="padding:10px 12px;text-align:left;">Site</th>
      <th style="padding:10px 12px;text-align:left;">Ürün</th>
      <th style="padding:10px 12px;text-align:left;">Fiyat</th>
      <th style="padding:10px 12px;text-align:left;">Link</th>
    </tr></thead><tbody>
"""

_TABLE_HEADER_FULL = _TABLE_HEADER_DROP  # same columns for full report

_TABLE_CLOSE = "  </tbody></table>\n"

_SECTION = """\
  <div style="padding:20px 24px;">
    <h2 style="font-size:15px;color:#2c3e50;border-bottom:2px solid {accent};
               padding-bottom:6px;margin-top:0;">{heading}</h2>
    {content}
  </div>
"""

_NO_RESULTS = """\
  <div style="padding:20px 24px;">
    <div style="background:#fef9e7;border-left:4px solid #f39c12;padding:14px;border-radius:4px;">
      <strong>Bu taramada filtrelere uyan ürün bulunamadı.</strong><br>
      <span style="font-size:13px;color:#777;">Siteler geçici olarak erişilemez veya arama sorgusu sonuç döndürmüyor olabilir.</span>
    </div>
  </div>
"""

_SITE_STATUS_TPL = """\
  <div style="padding:10px 24px 16px;">
    <div style="background:#f8f9fa;border-radius:6px;padding:12px 16px;">
      <div style="font-size:12px;color:#7f8c8d;text-transform:uppercase;letter-spacing:1px;margin-bottom:6px;">Site Durumu</div>
      {rows}
    </div>
  </div>
"""

_SITE_ROW_TPL = """\
      <div style="display:inline-block;margin-right:16px;font-size:13px;">
        <span style="color:{color};font-weight:bold;">{icon}</span> {site}: {status}
      </div>
"""

_FILTERED_ROW_TPL = """\
  <tr style="border-bottom:1px solid #eee;opacity:0.7;">
    <td style="padding:7px 12px;color:#888;font-size:12px;">{site}</td>
    <td style="padding:7px 12px;font-size:12px;max-width:320px;">{name}</td>
    <td style="padding:7px 12px;color:#888;white-space:nowrap;font-size:12px;">{price}</td>
    <td style="padding:7px 12px;font-size:11px;color:#e67e22;">{reason}</td>
  </tr>
"""

_TABLE_HEADER_FILTERED = """\
  <table style="width:100%;border-collapse:collapse;font-size:13px;">
    <thead><tr style="background:#fdf2e9;">
      <th style="padding:8px 12px;text-align:left;font-size:12px;">Site</th>
      <th style="padding:8px 12px;text-align:left;font-size:12px;">Ürün</th>
      <th style="padding:8px 12px;text-align:left;font-size:12px;">Fiyat</th>
      <th style="padding:8px 12px;text-align:left;font-size:12px;">Filtre</th>
    </tr></thead><tbody>
"""


# ── Helpers ────────────────────────────────────────────────────────────────────

def _trunc(text: str, n: int = 75) -> str:
    return text[:n] + "…" if len(text) > n else text


def _fmt_price(price: float) -> str:
    return f"{price:,.0f} TL".replace(",", ".")


def _pct(old: float, new: float) -> int:
    return round((old - new) / old * 100)


def _ts() -> str:
    from pytz import timezone
    return datetime.now(timezone("Europe/Istanbul")).strftime("%d.%m.%Y %H:%M")


# ── Report builders ────────────────────────────────────────────────────────────

def _build_drop_report(drops: list[tuple[PriceResult, float]], query: str) -> tuple[str, str]:
    """Returns (subject, html_body) for a price-drop alert."""
    ts   = _ts()
    best = min(drops, key=lambda t: t[0].price)

    subject = (
        f"[FIYAT DÜŞTÜ] {query} — En iyi: {best[0].price_str} | {ts}"
    )

    rows = ""
    for result, prev_price in sorted(drops, key=lambda t: t[0].price):
        rows += _DROP_ROW_TPL.format(
            site      = result.site,
            name      = _trunc(result.product_name),
            old_price = _fmt_price(prev_price),
            new_price = result.price_str,
            pct       = _pct(prev_price, result.price),
            url       = result.url,
        )

    header = _HEADER_TPL.format(
        color    = "#c0392b",
        badge    = "Fiyat Düşüşü Uyarısı",
        title    = f"{len(drops)} üründe fiyat düştü!",
        subtitle = f"{query} · {ts}",
    )
    table   = _TABLE_HEADER_DROP + rows + _TABLE_CLOSE
    section = _SECTION.format(accent="#c0392b", heading="Fiyatı Düşen Ürünler", content=table)
    html    = _HEAD + header + section + _FOOT
    return subject, html


def _build_site_status_html(site_status: Optional[dict] = None) -> str:
    """Build an HTML block showing per-site scraping status."""
    if not site_status:
        return ""
    rows = ""
    for site, count in site_status.items():
        if count > 0:
            icon, color, status = "✓", "#27ae60", f"{count} ürün bulundu"
        else:
            icon, color, status = "✗", "#e74c3c", "engellendi / sonuç yok"
        rows += _SITE_ROW_TPL.format(icon=icon, color=color, site=site, status=status)
    return _SITE_STATUS_TPL.format(rows=rows)


def _build_filtered_out_html(
    filtered_out: list[PriceResult],
    price_floor: int,
    price_ceiling: int,
) -> str:
    """Build an HTML section showing products that matched keyword but not price range."""
    if not filtered_out:
        return ""
    rows = ""
    for r in sorted(filtered_out, key=lambda r: r.price)[:20]:
        if r.price < price_floor:
            reason = f"< {price_floor:,} TL".replace(",", ".")
        else:
            reason = f"> {price_ceiling:,} TL".replace(",", ".")
        rows += _FILTERED_ROW_TPL.format(
            site   = r.site,
            name   = _trunc(r.product_name, 65),
            price  = _fmt_price(r.price),
            reason = reason,
        )
    table = _TABLE_HEADER_FILTERED + rows + _TABLE_CLOSE
    return _SECTION.format(
        accent  = "#e67e22",
        heading = f"Filtre Dışı Ürünler (bilgi amaçlı, {len(filtered_out)} ürün)",
        content = table,
    )


def _build_full_report(
    all_results: list[PriceResult],
    query: str,
    reason: str,  # "daily_13" | "test_period"
    site_status: Optional[dict] = None,
    filtered_out: Optional[list[PriceResult]] = None,
) -> tuple[str, str]:
    """Returns (subject, html_body) for a scheduled full-price report."""
    ts = _ts()

    if reason == "daily_13":
        badge   = "Günlük Rapor · 13:00"
        color   = "#2980b9"
        subject = f"[GÜNLÜK RAPOR] {query} | {ts}"
    else:  # test_period
        badge   = "Test Dönemi Raporu"
        color   = "#8e44ad"
        subject = f"[TEST] {query} — Güncel fiyatlar | {ts}"

    header = _HEADER_TPL.format(
        color    = color,
        badge    = badge,
        title    = f"{query} — Mevcut Fiyatlar",
        subtitle = f"{len(all_results)} ürün listelendi · {ts}",
    )

    status_html = _build_site_status_html(site_status)

    if all_results:
        rows = ""
        for result in sorted(all_results, key=lambda r: r.price)[:30]:
            rows += _FULL_ROW_TPL.format(
                site  = result.site,
                name  = _trunc(result.product_name),
                price = result.price_str,
                url   = result.url,
            )
        table   = _TABLE_HEADER_FULL + rows + _TABLE_CLOSE
        content = _SECTION.format(
            accent  = color,
            heading = "Kriterlere Uyan Ürünler (fiyata göre sıralı)",
            content = table,
        )
    else:
        content = _NO_RESULTS

    # Add filtered-out section (products with keyword match but outside price range)
    from config import PRICE_FLOOR, PRICE_CEILING
    filtered_html = _build_filtered_out_html(filtered_out or [], PRICE_FLOOR, PRICE_CEILING)

    html = _HEAD + header + status_html + content + filtered_html + _FOOT
    return subject, html


# ── Public API ─────────────────────────────────────────────────────────────────

def send_price_drop_report(drops: list[tuple[PriceResult, float]], query: str):
    subject, html = _build_drop_report(drops, query)
    _send(subject, html)


def send_full_report(all_results: list[PriceResult], query: str, reason: str,
                     site_status: Optional[dict] = None,
                     filtered_out: Optional[list[PriceResult]] = None):
    subject, html = _build_full_report(
        all_results, query, reason,
        site_status=site_status, filtered_out=filtered_out,
    )
    _send(subject, html)


def _send(subject: str, html_body: str):
    if not EMAIL_SENDER or not EMAIL_PASSWORD or not EMAIL_RECIPIENT:
        logger.error("Email credentials not configured — skipping send")
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = EMAIL_SENDER
    msg["To"]      = EMAIL_RECIPIENT
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    recipients = [r.strip() for r in EMAIL_RECIPIENT.split(",")]

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, recipients, msg.as_string())
        logger.info("Email sent: %s", subject)
    except smtplib.SMTPException as exc:
        logger.error("Failed to send email: %s", exc, exc_info=True)
        raise
