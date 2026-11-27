"""Pure helpers extracted without rewriting their bodies from DEV7."""
from __future__ import annotations
import html, hashlib, os, re, sys, subprocess
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

def esc(s) -> str:
    return html.escape(str(s or ""), quote=True)


def fmt_date(s: str) -> str:
    if not s:
        return "—"
    try:
        return datetime.strptime(s, "%Y-%m-%d").strftime("%d.%m.%Y")
    except Exception:
        return esc(s)


def money_to_cents(value) -> int:
    """Kwoty przechowujemy jako całkowitą liczbę groszy, bez błędów float."""
    raw = str(value or '').strip().replace('\u00a0', '').replace(' ', '').replace(',', '.')
    if not raw:
        return 0
    try:
        amount = Decimal(raw).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return 0
    return int(amount * 100)


def fmt_money(cents, currency: str = 'PLN') -> str:
    try:
        amount = Decimal(int(cents or 0)) / Decimal(100)
    except (TypeError, ValueError, InvalidOperation):
        amount = Decimal(0)
    rendered = f"{amount:,.2f}".replace(',', ' ').replace('.', ',')
    return f"{rendered} {esc(currency or 'PLN')}"


def money_input(cents) -> str:
    try:
        return f"{Decimal(int(cents or 0)) / Decimal(100):.2f}"
    except (TypeError, ValueError, InvalidOperation):
        return '0.00'


def _easter_sunday(year: int) -> date:
    """Meeus/Jones/Butcher algorithm for Gregorian Easter."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def polish_statutory_holidays(year: int) -> set[date]:
    easter = _easter_sunday(year)
    return {
        date(year,1,1), date(year,1,6),
        easter, easter + timedelta(days=1),
        date(year,5,1), date(year,5,3),
        easter + timedelta(days=49),  # Zielone Świątki
        easter + timedelta(days=60),  # Boże Ciało
        date(year,8,15), date(year,11,1), date(year,11,11),
        date(year,12,24), date(year,12,25), date(year,12,26),
    }


def _is_non_working_endpoint(d: date) -> bool:
    return d.weekday() >= 5 or d in polish_statutory_holidays(d.year)


def calculate_deadline(base_date: str, days: int, rule: str = 'calendar') -> tuple[str, str]:
    """Pomocniczy kalkulator terminów. Dzień początkowy nie jest liczony.

    calendar: dodaje dni kalendarzowe, a koniec przypadający w sobotę/niedzielę/święto
    przesuwa na najbliższy następny dzień roboczy.
    business: liczy wyłącznie dni robocze (pon-pt bez ustawowych świąt).
    """
    try:
        start = datetime.strptime(base_date, '%Y-%m-%d').date()
    except Exception:
        raise ValueError('Nieprawidłowa data początkowa.')
    if days < 0 or days > 3650:
        raise ValueError('Liczba dni musi mieścić się w zakresie 0–3650.')
    rule = (rule or 'calendar').strip().lower()
    if rule not in {'calendar','business'}:
        rule = 'calendar'
    if rule == 'business':
        d = start
        remaining = days
        while remaining:
            d += timedelta(days=1)
            if d.weekday() < 5 and d not in polish_statutory_holidays(d.year):
                remaining -= 1
        label = 'dni robocze'
    else:
        d = start + timedelta(days=days)
        label = 'dni kalendarzowe'
        while _is_non_working_endpoint(d):
            d += timedelta(days=1)
    return d.isoformat(), label


def safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(r"[^\w.()\-ąćęłńóśźżĄĆĘŁŃÓŚŹŻ ]+", "_", name, flags=re.UNICODE).strip()
    return name[:180] or "dokument"


def parse_tags(raw: str) -> list[str]:
    out=[]
    seen=set()
    for part in re.split(r"[,;]", raw or ""):
        tag=part.strip()
        if not tag:
            continue
        key=tag.casefold()
        if key not in seen:
            seen.add(key)
            out.append(tag[:80])
    return out


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_pdf_font() -> str | None:
    candidates = [
        os.getenv("SPRAWNIK_PDF_FONT", ""),
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
    ]
    for x in candidates:
        if x and Path(x).exists():
            return str(Path(x))
    return None


def open_in_default_app(path: Path) -> tuple[bool,str]:
    try:
        if os.name=='nt': os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform=='darwin': subprocess.Popen(['open',str(path)])
        else: subprocess.Popen(['xdg-open',str(path)])
        return True,''
    except Exception as exc: return False,str(exc)


def open_containing_folder(path: Path) -> tuple[bool,str]:
    try:
        if os.name=='nt': subprocess.Popen(['explorer.exe','/select,',str(path)],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        elif sys.platform=='darwin': subprocess.Popen(['open','-R',str(path)])
        else: subprocess.Popen(['xdg-open',str(path.parent)])
        return True,''
    except Exception as exc: return False,str(exc)

