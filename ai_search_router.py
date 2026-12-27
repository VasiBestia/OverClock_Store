from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
import json
import logging
import math
import re
import threading
import time
from typing import Any, Final, Literal
import unicodedata

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

logger: Final[logging.Logger] = logging.getLogger(__name__)

MAX_BODY_BYTES: Final[int] = 4096
MAX_AI_RESULTS: Final[int] = 8
DEFAULT_PAGE_SIZE: Final[int] = 20
MAX_PAGE_SIZE: Final[int] = 50
MAX_PAGE: Final[int] = 1_000_000
SEARCH_RATE_LIMIT: Final[int] = 12
PRODUCTS_RATE_LIMIT: Final[int] = 90
RATE_WINDOW_SECONDS: Final[float] = 60.0
CATALOG_CURRENCY: Final[str] = "RON"

CategoryKey = Literal[
    "cpu", "gpu", "ram", "motherboard", "psu", "case", "cooler", "storage"
]
ScopeKey = Literal["cpu_gpu", "board_ram", "storage_psu", "build", "service"]
CurrencyKey = Literal["USD", "RON", "EUR", "GBP", "other"]
IntentKey = Literal[
    "component_search", "build_request", "compatibility_check", "clarify"
]
UsageKey = Literal["gaming", "video_editing", "office", "workstation"]
ResolutionKey = Literal["1080p", "1440p", "2160p"]
BrandPolicyKey = Literal["required", "preferred"]

CATEGORY_TO_SQL_SLUG: Final[dict[str, str]] = {
    "cpu": "cpu",
    "gpu": "video_card",
    "ram": "memory",
    "motherboard": "motherboard",
    "psu": "power_supply",
    "case": "cases",
    "cooler": "cpu_cooler",
    "storage": "internal_hard_drive",
}

SCOPE_ALLOWED_CATEGORIES: Final[dict[str, frozenset[str]]] = {
    "cpu_gpu": frozenset({"cpu", "gpu"}),
    "board_ram": frozenset({"motherboard", "ram"}),
    "storage_psu": frozenset({"storage", "psu"}),
    "build": frozenset(CATEGORY_TO_SQL_SLUG.keys()),
    "service": frozenset(),
}

ALLOWED_PRODUCTS_QUERY_PARAMS: Final[frozenset[str]] = frozenset(
    {
        "category",
        "brand",
        "family",
        "budget_max",
        "currency",
        "min_cores",
        "min_memory_gb",
        "memory_gb",
        "ddr_generation",
        "module_count",
        "min_wattage_w",
        "page",
        "page_size",
    }
)

CATEGORY_PATTERNS: Final[
    tuple[tuple[CategoryKey, re.Pattern[str]], ...]
] = (
    (
        "motherboard",
        re.compile(
            r"\b(placi de baza|placa de baza|motherboard|mobo|mainboard)\b"
        ),
    ),
    (
        "gpu",
        re.compile(
            r"\b(placi video|placa video|gpu|video card|graphics card|"
            r"grafica|rtx|gtx|radeon|rx\s*\d|arc\s*[ab]\d)\b"
        ),
    ),
    (
        "cpu",
        re.compile(
            r"\b(procesoare|procesor|cpu|processor|ryzen|core\s+i[3579]|"
            r"core\s+ultra|threadripper)\b"
        ),
    ),
    (
        "ram",
        re.compile(
            r"\b(ram|memorii ram|memorie ram|ddr[345]|kit ram|dimm)\b"
        ),
    ),
    (
        "psu",
        re.compile(r"\b(surse|sursa|psu|power supply|alimentare)\b"),
    ),
    (
        "cooler",
        re.compile(
            r"\b(cooler|coolere|racire|aio|heatsink|water\s*cooler)\b"
        ),
    ),
    (
        "case",
        re.compile(r"\b(carcase|carcasa|pc case|tower|chassis)\b"),
    ),
    (
        "storage",
        re.compile(
            r"\b(ssd|hdd|nvme|stocare|storage|hard\s*drive|hard\s*disk)\b"
        ),
    ),
)

COMPETING_BRAND_GROUPS: Final[tuple[tuple[str, frozenset[str]], ...]] = (
    ("cpu", frozenset({"amd", "intel"})),
    ("gpu", frozenset({"nvidia", "amd", "intel"})),
)

KNOWN_BRANDS: Final[tuple[str, ...]] = (
    "amd",
    "intel",
    "nvidia",
    "asus",
    "msi",
    "gigabyte",
    "asrock",
    "biostar",
    "corsair",
    "kingston",
    "g.skill",
    "gskill",
    "crucial",
    "teamgroup",
    "patriot",
    "adata",
    "lexar",
    "samsung",
    "western digital",
    "wd",
    "seagate",
    "kioxia",
    "seasonic",
    "be quiet",
    "cooler master",
    "evga",
    "thermaltake",
    "nzxt",
    "fractal",
    "lian li",
    "phanteks",
    "deepcool",
    "noctua",
    "arctic",
    "sapphire",
    "zotac",
    "pny",
    "palit",
    "powercolor",
    "xfx",
    "gainward",
    "inno3d",
)

BRAND_DISPLAY: Final[dict[str, str]] = {
    "amd": "AMD",
    "intel": "Intel",
    "nvidia": "NVIDIA",
    "asus": "ASUS",
    "msi": "MSI",
    "gigabyte": "Gigabyte",
    "asrock": "ASRock",
    "biostar": "Biostar",
    "corsair": "Corsair",
    "kingston": "Kingston",
    "g.skill": "G.Skill",
    "gskill": "G.Skill",
    "crucial": "Crucial",
    "teamgroup": "TeamGroup",
    "patriot": "Patriot",
    "adata": "ADATA",
    "lexar": "Lexar",
    "samsung": "Samsung",
    "western digital": "Western Digital",
    "wd": "WD",
    "seagate": "Seagate",
    "kioxia": "Kioxia",
    "seasonic": "Seasonic",
    "be quiet": "be quiet!",
    "cooler master": "Cooler Master",
    "evga": "EVGA",
    "thermaltake": "Thermaltake",
    "nzxt": "NZXT",
    "fractal": "Fractal",
    "lian li": "Lian Li",
    "phanteks": "Phanteks",
    "deepcool": "DeepCool",
    "noctua": "Noctua",
    "arctic": "Arctic",
    "sapphire": "Sapphire",
    "zotac": "Zotac",
    "pny": "PNY",
    "palit": "Palit",
    "powercolor": "PowerColor",
    "xfx": "XFX",
    "gainward": "Gainward",
    "inno3d": "Inno3D",
}

FAMILY_PATTERNS: Final[
    tuple[tuple[re.Pattern[str], CategoryKey | None, str | None], ...]
] = (
    (
        re.compile(
            r"\b(rtx\s*(?:geforce\s+)?\d{4}(?:\s*ti)?"
            r"(?:\s*super)?)\b"
        ),
        "gpu",
        "NVIDIA",
    ),
    (
        re.compile(
            r"\b(gtx\s*(?:geforce\s+)?\d{3,4}(?:\s*ti)?"
            r"(?:\s*super)?)\b"
        ),
        "gpu",
        "NVIDIA",
    ),
    (
        re.compile(
            r"\b(rx\s*(?:radeon\s+)?\d{3,4}(?:\s*xtx|\s*xt|\s*gre)?)\b"
        ),
        "gpu",
        "AMD",
    ),
    (re.compile(r"\b(arc\s*[ab]\d{3})\b"), "gpu", "Intel"),
    (
        re.compile(r"\b(ryzen\s*[3579](?:\s*\d{4}[a-z0-9]*)?)\b"),
        "cpu",
        "AMD",
    ),
    (
        re.compile(
            r"\b(core\s*i[3579](?:[-\s]?\d{4,5}[a-z0-9]*)?)\b"
        ),
        "cpu",
        "Intel",
    ),
    (
        re.compile(
            r"\b(core\s*ultra\s*[579](?:\s*\d{3}[a-z]*)?)\b"
        ),
        "cpu",
        "Intel",
    ),
    (
        re.compile(r"\b(threadripper(?:\s*\d{4}[a-z]*)?)\b"),
        "cpu",
        "AMD",
    ),
)

COMPAT_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(compatibil|compatibila|compatibilitate|se potriveste|"
    r"merge cu|works with|compatible|fit in|bottleneck)\b|"
    r"\bmerge\b.+\bcu\b|\bse potriveste\b.+\bcu\b"
)
BUILD_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(build|configuratie|sistem complet|calculator complet|"
    r"pc complet|pc de gaming|pc pentru|setup complet|asamblare)\b"
)
NEGATION_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(fara|without|except|exclude|exclud|nu vreau|nu doresc|"
    r"do not want|not\s+(?:amd|intel|nvidia|ddr4|ddr5|ssd|hdd)|"
    r"no\s+(?:amd|intel|nvidia|ddr4|ddr5|ssd|hdd))\b"
)
HW_UPPER_CEILING_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(?:sub|under|below|max|maxim|cel mult|at most|pana la|"
    r"up to|<=|<)\s*(\d+(?:[.,]\d+)?)\s*(core|cores|nuclee|"
    r"nucleu|gb|tb|w|watt|watts|wati)\b"
)
HW_RANGE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(\d+)\s*(?:-|–|pana la|to|si)\s*(\d+)\s*"
    r"(core|cores|nuclee|gb|tb|w|watt|watts|wati)\b"
)
UNSUPPORTED_SPEC_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(ray\s*tracing|dlss|fsr|wifi\s*[67]|bluetooth|"
    r"thunderbolt|cas\s*latency|cl\d{2}|atx\s*3\.?[01]|rgb|"
    r"decibel|zgomot|noise|clearance|inaltime\s+cooler|"
    r"lungime\s+gpu)\b"
)
BUDGET_RANGE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:intre\s+)?(\d[\d.,]*)\s*(?:-|–|pana la|to|si)\s*"
    r"(\d[\d.,]*)\s*(lei|ron|usd|eur|euro|gbp|lire|\$|€|£)"
)
CURRENCY_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?P<prefix>\$|€|£)?\s*"
    r"(?P<amount>\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)"
    r"(?P<k>k)?\s*(?P<suffix>lei|ron|usd|dolari|dollar|dollars|"
    r"eur|euro|gbp|lire|pounds?|\$|€|£|chf|pln|huf)?"
)
HW_UNIT_AFTER_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:gb|tb|mb|mhz|ghz|w|watt|watts|wati|core|cores|"
    r"nuclee|nucleu|p|hz|mm|cm|x\s*\d)"
)
MODEL_BEFORE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:rtx|gtx|rx|ddr|ryzen|core|i[3579]|ultra|arc|am|lga|"
    r"b|x|z|h|a|gen|pcie|usb|cat)\s*[-]?$"
)
STRICT_BUDGET_PREFIX: Final[re.Pattern[str]] = re.compile(
    r"(?:\b(?:sub|under|below|mai putin de|mai ieftin de)\s*|<)"
    r"\s*$"
)
BUDGET_KEYWORD_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:\b(?:buget|budget|sub|under|below|pana in|pana la|max|"
    r"maxim|up to|at most|pret|price|cost|in)\s*|<=|<)\s*$"
)
REQUIRED_BRAND_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(?:doar|only|strict|numai|exclusiv|must be|obligatoriu)\b"
)

DIACRITIC_MAP: Final[dict[str, str]] = {
    "ș": "s",
    "ş": "s",
    "ț": "t",
    "ţ": "t",
    "ă": "a",
    "â": "a",
    "î": "i",
}


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=3, max_length=500)
    scope: ScopeKey | None = None


class Criteria(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: IntentKey
    category: CategoryKey | None = None
    brand: str | None = None
    brand_policy: BrandPolicyKey | None = None
    family: str | None = None
    min_cores: int | None = Field(default=None, ge=1, le=256)
    min_memory_gb: int | None = Field(default=None, ge=1, le=64_000)
    memory_gb: int | None = Field(default=None, ge=1, le=2048)
    module_count: int | None = Field(default=None, ge=1, le=16)
    ddr_generation: Literal["DDR3", "DDR4", "DDR5"] | None = None
    min_wattage_w: int | None = Field(default=None, ge=100, le=3000)
    budget_max: float | None = Field(default=None, gt=0)
    budget_exclusive: bool = False
    currency: CurrencyKey | None = None
    usage: UsageKey | None = None
    resolution: ResolutionKey | None = None


class _IpRateLimiter:
    """Sliding-window limiter; contorii se reseteaza la restart."""

    def __init__(self, limit: int, window_seconds: float) -> None:
        self._limit = limit
        self._window = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> int | None:
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._limit:
                return max(1, math.ceil(self._window - (now - bucket[0])))
            bucket.append(now)
            if len(self._hits) > 4096:
                stale = [
                    ip
                    for ip, q in self._hits.items()
                    if not q or q[-1] <= cutoff
                ]
                for ip in stale:
                    del self._hits[ip]
            return None


@dataclass(frozen=True, slots=True)
class BudgetParse:
    amount: float | None = None
    currency: CurrencyKey | None = None
    exclusive: bool = False
    issue: str | None = None


@dataclass(frozen=True, slots=True)
class ProductCandidate:
    product_id: int
    name: str
    category: CategoryKey
    category_slug: str
    category_name: str
    price_ron: float
    stock_qty: int
    image_url: str
    brand: str
    chipset_vendor: str | None = None
    socket_code: str | None = None
    core_count: int | None = None
    tdp: int | None = None
    chipset: str | None = None
    memory_gb: int | None = None
    module_count: int | None = None
    ddr_generation: str | None = None
    capacity_gb: int | None = None
    interface: str | None = None
    wattage_w: int | None = None
    efficiency: str | None = None
    case_type: str | None = None
    form_factor: str | None = None


def plain(raw: str) -> str:
    lowered = raw.lower()
    for src, dst in DIACRITIC_MAP.items():
        lowered = lowered.replace(src, dst)
    decomposed = unicodedata.normalize("NFKD", lowered)
    stripped = "".join(
        ch for ch in decomposed if not unicodedata.combining(ch)
    )
    return re.sub(r"\s+", " ", stripped).strip()


def _error_response(
    status: int, code: str, message: str, retry_after: int | None = None
) -> JSONResponse:
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        status_code=status,
        content={
            "error": {"code": code, "message": message},
            "code": code,
            "message": message,
        },
        headers=headers,
    )


def _normalize_amount(token: str, has_k: bool) -> float | None:
    cleaned = token.strip()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", cleaned):
        val = float(cleaned.replace(".", "").replace(",", ""))
    else:
        val = float(cleaned.replace(",", "."))
    if has_k:
        val *= 1000.0
    if val <= 0 or not math.isfinite(val):
        return None
    return val


def _map_currency(prefix: str | None, suffix: str | None) -> CurrencyKey | None:
    token = (suffix or prefix or "").lower()
    if not token:
        return None
    if token in {"lei", "ron"}:
        return "RON"
    if token in {"usd", "dolari", "dollar", "dollars", "$"}:
        return "USD"
    if token in {"eur", "euro", "€"}:
        return "EUR"
    if token in {"gbp", "lire", "pound", "pounds", "£"}:
        return "GBP"
    return "other"


def read_budget(norm: str) -> BudgetParse:
    if BUDGET_RANGE_PATTERN.search(norm):
        return BudgetParse(
            issue=(
                "Intervalele de buget nu sunt suportate direct; specifica "
                "o limita superioara unica in RON (ex: sub 2500 lei)."
            )
        )

    matches: list[tuple[float, CurrencyKey | None, bool]] = []
    for m in CURRENCY_PATTERN.finditer(norm):
        prefix = m.group("prefix")
        suffix = m.group("suffix")
        after = norm[m.end():m.end()+14]
        before = norm[max(0, m.start() - 18):m.start()]
        has_k = bool(m.group("k"))

        if not prefix and not suffix and HW_UNIT_AFTER_PATTERN.search(after):
            continue
        if not prefix and not suffix and MODEL_BEFORE_PATTERN.search(before):
            continue
        # Evita interpretarea rezolutiei "4k" sau "2k" drept buget in mii.
        if (
            has_k
            and not prefix
            and not suffix
            and m.group("amount") in {"2", "4", "8"}
        ):
            continue

        has_budget_kw = bool(BUDGET_KEYWORD_PATTERN.search(before))
        currency = _map_currency(prefix, suffix)
        if currency is None and not has_budget_kw:
            continue
        if (
            not prefix
            and not suffix
            and re.search(r"\b(?:pentru|for)\s+$", before)
        ):
            continue

        val = _normalize_amount(m.group("amount"), has_k)
        if val is None or (currency is None and val < 50):
            continue

        exclusive = bool(STRICT_BUDGET_PREFIX.search(before))
        matches.append((val, currency, exclusive))

    if not matches:
        return BudgetParse()
    if len(matches) > 1:
        return BudgetParse(
            issue=(
                "Am detectat mai multe sume in cerere; indica un singur "
                "plafon maxim de buget in RON."
            )
        )

    amount, currency, exclusive = matches[0]
    effective_currency: CurrencyKey = (
        currency if currency is not None else "RON"
    )
    if effective_currency != "RON":
        return BudgetParse(
            amount=amount,
            currency=effective_currency,
            exclusive=exclusive,
            issue=(
                "Preturile din OverClock Store sunt stocate in RON. "
                "Nu se face conversie automata din "
                f"{effective_currency}; reformuleaza bugetul in lei/RON."
            ),
        )
    return BudgetParse(amount=amount, currency="RON", exclusive=exclusive)


def mentioned_brands(norm: str) -> list[str]:
    found: list[str] = []
    for brand in KNOWN_BRANDS:
        if re.search(r"\b" + re.escape(brand) + r"\b", norm):
            canonical = BRAND_DISPLAY[brand]
            if canonical not in found:
                found.append(canonical)
    return found


def detect_category(norm: str) -> CategoryKey | None:
    for cat, pat in CATEGORY_PATTERNS:
        if pat.search(norm):
            return cat
    return None


def special_intent(norm: str) -> IntentKey | None:
    if COMPAT_PATTERN.search(norm):
        return "compatibility_check"
    if BUILD_PATTERN.search(norm):
        return "build_request"
    return None


def query_issue(
    norm: str, cat: CategoryKey | None, intent: IntentKey | None
) -> str | None:
    if NEGATION_PATTERN.search(norm):
        return (
            "Excluderile si negatiile (ex: 'fara AMD', 'except') nu sunt "
            "suportate; specifica pozitiv caracteristicile dorite."
        )
    if HW_UPPER_CEILING_PATTERN.search(norm):
        return (
            "Plafoanele superioare pentru specificatii hardware "
            "(ex: 'maxim 8 nuclee') nu sunt suportate; cautarea locala "
            "aplica doar praguri minime."
        )
    if HW_RANGE_PATTERN.search(norm):
        return (
            "Intervalele numerice pentru specificatii hardware nu sunt "
            "suportate; indica o singura valoare minima."
        )
    m_unsup = UNSUPPORTED_SPEC_PATTERN.search(norm)
    if m_unsup:
        return (
            f"Atributul '{m_unsup.group(0)}' nu este indexat in schema "
            "SQL curenta; cauta dupa categorie, marca, buget in RON, "
            "nuclee, VRAM, capacitate sau putere (W)."
        )

    if intent not in {"build_request", "compatibility_check"}:
        brands_lower = {b.lower() for b in mentioned_brands(norm)}
        for group_cat, competitors in COMPETING_BRAND_GROUPS:
            if cat == group_cat and len(brands_lower & competitors) >= 2:
                return (
                    f"Ai mentionat mai multe marci concurente pentru "
                    f"{group_cat.upper()}; alege una singura pentru filtrare."
                )
    return None


def scope_issue(
    scope: ScopeKey | None, intent: IntentKey, cat: CategoryKey | None
) -> str | None:
    if not scope:
        return None
    if scope == "service":
        return (
            "Pentru programari sau diagnostice service foloseste sectiunea "
            "Service din cont (POST /api/account/tickets)."
        )
    if intent in {"build_request", "compatibility_check"}:
        return None
    if cat is not None and cat not in SCOPE_ALLOWED_CATEGORIES[scope]:
        return (
            f"Categoria '{cat}' nu apartine filtrului activ '{scope}'. "
            "Schimba zona de cautare sau reformuleaza pentru "
            "componentele permise."
        )
    return None


def extract_usage(norm: str) -> UsageKey | None:
    if re.search(r"\b(gaming|jocuri|joc)\b", norm):
        return "gaming"
    if re.search(
        r"\b(editare video|video editing|premiere|davinci|montaj)\b",
        norm,
    ):
        return "video_editing"
    if re.search(
        r"\b(workstation|randare|3d|blender|cad|compilare)\b",
        norm,
    ):
        return "workstation"
    if re.search(r"\b(office|birou|browsing|scoala)\b", norm):
        return "office"
    return None


def extract_resolution(norm: str) -> ResolutionKey | None:
    if re.search(r"\b(2160p|4k|uhd)\b", norm):
        return "2160p"
    if re.search(r"\b(1440p|2k|qhd)\b", norm):
        return "1440p"
    if re.search(r"\b(1080p|fhd|full\s*hd)\b", norm):
        return "1080p"
    return None


def parse_ram_modules(
    raw_modules: str | None, name: str
) -> tuple[int | None, int | None]:
    if raw_modules:
        nums = [int(x) for x in re.findall(r"\d+", str(raw_modules))]
        if len(nums) >= 2 and 1 <= nums[0] <= 16 and 1 <= nums[1] <= 256:
            return nums[0], nums[0] * nums[1]
    m_kit = re.search(r"(\d{1,2})\s*x\s*(\d{1,3})\s*gb", plain(name))
    if m_kit:
        count, per_stick = int(m_kit.group(1)), int(m_kit.group(2))
        if 1 <= count <= 16 and 1 <= per_stick <= 256:
            return count, count * per_stick
    m_total = re.search(r"(\d{1,3})\s*gb", plain(name))
    if m_total:
        return None, int(m_total.group(1))
    return None, None


def infer_ddr(name: str) -> str | None:
    m = re.search(r"\b(ddr[345])\b", plain(name))
    return m.group(1).upper() if m else None


def infer_brand_from_name(name: str) -> str:
    norm = plain(name)
    for b in KNOWN_BRANDS:
        if re.search(r"\b" + re.escape(b) + r"\b", norm):
            return BRAND_DISPLAY[b]
    first = name.strip().split(" ", 1)[0]
    return first if first else "Unknown"


def infer_chipset_vendor(chipset: str | None, name: str) -> str | None:
    text_probe = plain(f"{chipset or ''} {name}")
    if re.search(r"\b(nvidia|geforce|rtx|gtx)\b", text_probe):
        return "NVIDIA"
    if re.search(r"\b(amd|radeon|rx\s*\d)\b", text_probe):
        return "AMD"
    if re.search(r"\b(intel|arc\s*[ab]\d)\b", text_probe):
        return "Intel"
    return None


def interpret_local(
    raw_query: str, scope: ScopeKey | None
) -> tuple[Criteria, str, str | None]:
    norm = plain(raw_query)
    s_intent = special_intent(norm)
    cat = detect_category(norm)
    usage = extract_usage(norm)
    resolution = extract_resolution(norm)
    budget = read_budget(norm)

    brand: str | None = None
    brand_policy: BrandPolicyKey | None = None
    family: str | None = None

    for f_pat, f_cat, f_vendor in FAMILY_PATTERNS:
        mf = f_pat.search(norm)
        if mf:
            raw_family = re.sub(
                r"\b(?:geforce|radeon)\s+", "", mf.group(1)
            )
            raw_family = re.sub(
                r"\b(rtx|gtx|rx)(\d)", r"\1 \2", raw_family
            )
            raw_family = re.sub(
                r"(\d)(ti|super|xtx|xt|gre)\b",
                r"\1 \2",
                raw_family,
            )
            family = re.sub(r"\s+", " ", raw_family).strip().upper()
            if cat is None and f_cat is not None:
                cat = f_cat
            if f_vendor is not None:
                brand = f_vendor
                brand_policy = (
                    "required" if REQUIRED_BRAND_PATTERN.search(norm) else "preferred"
                )
            break

    if brand is None:
        brands = mentioned_brands(norm)
        if brands:
            brand = brands[0]
            brand_policy = (
                "required" if REQUIRED_BRAND_PATTERN.search(norm) else "preferred"
            )

    issue = query_issue(norm, cat, s_intent)
    if budget.issue:
        issue = budget.issue
    if issue is None:
        issue = scope_issue(scope, s_intent or "component_search", cat)

    min_cores: int | None = None
    min_memory_gb: int | None = None
    memory_gb: int | None = None
    module_count: int | None = None
    ddr_gen: Literal["DDR3", "DDR4", "DDR5"] | None = None
    min_wattage_w: int | None = None

    m_cores = re.search(
        r"\b(\d{1,3})\s*(?:core|cores|nuclee|nucleu)\b",
        norm,
    )
    if m_cores and (cat == "cpu" or cat is None):
        min_cores = int(m_cores.group(1))
        if cat is None:
            cat = "cpu"

    m_ddr = re.search(r"\b(ddr[345])\b", norm)
    if m_ddr:
        ddr_gen = m_ddr.group(1).upper()  # type: ignore[assignment]
        if cat is None:
            cat = "ram"

    m_kit = re.search(
        r"\b(\d{1,2})\s*x\s*(\d{1,3})\s*gb\b",
        norm,
    )
    if m_kit and (cat == "ram" or cat is None):
        module_count = int(m_kit.group(1))
        memory_gb = module_count * int(m_kit.group(2))
        if cat is None:
            cat = "ram"
    else:
        m_mem = re.search(r"\b(\d{1,4})\s*(tb|gb)\b", norm)
        if m_mem:
            qty = int(m_mem.group(1))
            unit = m_mem.group(2)
            size_gb = qty * 1000 if unit == "tb" else qty
            if cat in {"gpu", "storage"}:
                min_memory_gb = size_gb
            elif cat == "ram":
                memory_gb = size_gb
            elif unit == "tb":
                cat = "storage"
                min_memory_gb = size_gb

    m_watt = re.search(
        r"\b(\d{3,4})\s*w(?:att|atts|ati)?\b",
        norm,
    )
    if m_watt and (cat == "psu" or cat is None):
        min_wattage_w = int(m_watt.group(1))
        if cat is None:
            cat = "psu"

    if issue:
        clear_brand = "marci concurente" in issue
        criteria = Criteria(
            intent="clarify",
            category=cat,
            brand=None if clear_brand else brand,
            brand_policy=None if clear_brand else brand_policy,
            family=None if clear_brand else family,
            budget_max=budget.amount,
            budget_exclusive=budget.exclusive,
            currency=budget.currency,
            usage=usage,
            resolution=resolution,
        )
        return criteria, "validation", issue

    if s_intent is not None:
        criteria = Criteria(
            intent=s_intent,
            category=cat,
            brand=brand,
            brand_policy=brand_policy,
            family=family,
            budget_max=budget.amount,
            budget_exclusive=budget.exclusive,
            currency=budget.currency,
            usage=usage,
            resolution=resolution,
        )
        return criteria, "demo", None

    if cat is None:
        criteria = Criteria(
            intent="clarify",
            budget_max=budget.amount,
            budget_exclusive=budget.exclusive,
            currency=budget.currency,
            usage=usage,
            resolution=resolution,
        )
        return (
            criteria,
            "validation",
            (
                "Specifica o categorie hardware (CPU, GPU, RAM, placa de "
                "baza, sursa, carcasa, cooler sau SSD/HDD) sau cere un "
                "build complet."
            ),
        )

    criteria = Criteria(
        intent="component_search",
        category=cat,
        brand=brand,
        brand_policy=brand_policy,
        family=family,
        min_cores=min_cores if cat == "cpu" else None,
        min_memory_gb=min_memory_gb if cat in {"gpu", "storage"} else None,
        memory_gb=memory_gb if cat == "ram" else None,
        module_count=module_count if cat == "ram" else None,
        ddr_generation=ddr_gen if cat == "ram" else None,
        min_wattage_w=min_wattage_w if cat == "psu" else None,
        budget_max=budget.amount,
        budget_exclusive=budget.exclusive,
        currency=budget.currency,
        usage=usage,
        resolution=resolution,
    )
    return criteria, "demo", None


def _build_required_checks(
    intent: IntentKey, usage: UsageKey | None
) -> list[str]:
    checks = [
        "Compatibilitate socket CPU <-> placa de baza "
        "(ex: AM5, LGA1700, AM4)",
        "Generatie memorie RAM (DDR4/DDR5) si numar module suportate",
        "Putere sursa PSU: TDP CPU + TDP GPU cu rezerva minima +25%",
        "Dimensiune placa de baza (ATX/mATX/ITX) compatibila cu carcasa",
    ]
    if intent == "build_request":
        checks.append(
            "Poți genera o configurație completă din stoc în "
            "Configuratorul PC "
            f"(profil: {usage or 'gaming'})"
        )
    return checks


def _parse_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) if math.isfinite(float(value)) else None
    m = re.search(r"\d+", str(value))
    return int(m.group(0)) if m else None


def _parse_storage_gb(value: Any) -> int | None:
    if value is None:
        return None
    raw = plain(str(value))
    m_tb = re.search(r"(\d+(?:\.\d+)?)\s*tb", raw)
    if m_tb:
        return int(round(float(m_tb.group(1)) * 1000))
    return _parse_int(value)


def _fetch_candidates(
    engine: Engine,
    category: CategoryKey,
    budget_max: float | None,
    budget_exclusive: bool,
    image_resolver: Callable[[str, str | None], str],
) -> list[ProductCandidate]:
    sql_slug = CATEGORY_TO_SQL_SLUG[category]
    price_op = "<" if budget_exclusive else "<="
    price_clause = (
        f" AND p.price_ron {price_op} :budget_max"
        if budget_max is not None
        else ""
    )
    params: dict[str, Any] = {"slug": sql_slug}
    if budget_max is not None:
        params["budget_max"] = budget_max

    # Limitat la coloanele SQL deja confirmate in Logica_AI.py.
    if category == "cpu":
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url,
                s.socket_code,
                cpu.core_count,
                cpu.tdp
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            LEFT JOIN dbo.cpu cpu
                ON p.source_table = 'cpu'
                AND p.source_row_id = cpu.id
            LEFT JOIN dbo.sockets s
                ON cpu.socket_id = s.socket_id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """
    elif category == "gpu":
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url,
                v.chipset,
                v.memory
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            LEFT JOIN dbo.video_card v
                ON p.source_table = 'video_card'
                AND p.source_row_id = v.id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """
    elif category == "ram":
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url,
                m.modules
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            LEFT JOIN dbo.memory m
                ON p.source_table = 'memory'
                AND p.source_row_id = m.id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """
    elif category == "motherboard":
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url,
                s.socket_code,
                ff.code AS form_factor
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            LEFT JOIN dbo.motherboard mb
                ON p.source_table = 'motherboard'
                AND p.source_row_id = mb.id
            LEFT JOIN dbo.sockets s
                ON mb.socket_id = s.socket_id
            LEFT JOIN dbo.form_factors ff
                ON mb.form_factor_id = ff.form_factor_id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """
    elif category == "psu":
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url,
                ps.wattage,
                ps.efficiency
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            LEFT JOIN dbo.power_supply ps
                ON p.source_table = 'power_supply'
                AND p.source_row_id = ps.id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """
    elif category == "storage":
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url,
                d.capacity,
                d.interface
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            LEFT JOIN dbo.internal_hard_drive d
                ON p.source_table = 'internal_hard_drive'
                AND p.source_row_id = d.id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """
    elif category == "case":
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url,
                ff.code AS form_factor,
                cs.type AS case_type
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            LEFT JOIN dbo.cases cs
                ON p.source_table = 'cases'
                AND p.source_row_id = cs.id
            LEFT JOIN dbo.form_factors ff
                ON cs.form_factor_id = ff.form_factor_id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """
    else:
        sql = f"""
            SELECT
                p.product_id,
                p.name,
                c.slug AS category_slug,
                c.display_name AS category_name,
                CAST(p.price_ron AS FLOAT) AS price_ron,
                p.stock_qty,
                p.image_url
            FROM dbo.products p
            INNER JOIN dbo.categories c
                ON p.category_id = c.category_id
            WHERE p.is_active = 1
                AND c.slug = :slug{price_clause}
            ORDER BY p.price_ron ASC, p.product_id ASC
        """

    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()

    candidates: list[ProductCandidate] = []
    for row in rows:
        name = str(row["name"])
        slug = str(row["category_slug"])
        mod_count, ram_gb = (
            parse_ram_modules(row.get("modules"), name)
            if category == "ram"
            else (None, None)
        )
        chipset_val = (
            str(row["chipset"])
            if row.get("chipset") is not None
            else None
        )
        candidates.append(
            ProductCandidate(
                product_id=int(row["product_id"]),
                name=name,
                category=category,
                category_slug=slug,
                category_name=str(row["category_name"]),
                price_ron=round(float(row["price_ron"]), 2),
                stock_qty=int(row["stock_qty"]),
                image_url=image_resolver(slug, row.get("image_url")),
                brand=infer_brand_from_name(name),
                chipset_vendor=(
                    infer_chipset_vendor(chipset_val, name)
                    if category == "gpu"
                    else None
                ),
                socket_code=(
                    str(row["socket_code"])
                    if row.get("socket_code")
                    else None
                ),
                core_count=_parse_int(row.get("core_count")),
                tdp=_parse_int(row.get("tdp")),
                chipset=chipset_val,
                memory_gb=(
                    _parse_int(row.get("memory"))
                    if category == "gpu"
                    else ram_gb
                ),
                module_count=mod_count,
                ddr_generation=(
                    infer_ddr(name) if category == "ram" else None
                ),
                capacity_gb=(
                    _parse_storage_gb(row.get("capacity"))
                    if category == "storage"
                    else None
                ),
                interface=(
                    str(row["interface"])
                    if row.get("interface")
                    else None
                ),
                wattage_w=_parse_int(row.get("wattage")),
                efficiency=(
                    str(row["efficiency"])
                    if row.get("efficiency")
                    else None
                ),
                case_type=(
                    str(row["case_type"])
                    if row.get("case_type")
                    else None
                ),
                form_factor=(
                    str(row["form_factor"])
                    if row.get("form_factor")
                    else None
                ),
            )
        )
    return candidates


def _matches_brand(item: ProductCandidate, target_brand: str) -> bool:
    tb = plain(target_brand)
    if plain(item.brand) == tb:
        return True
    if item.chipset_vendor and plain(item.chipset_vendor) == tb:
        return True
    return re.search(r"\b" + re.escape(tb) + r"\b", plain(item.name)) is not None


def _matches_family(item: ProductCandidate, family: str) -> bool:
    tokens = plain(family).split()
    haystack = re.sub(
        r"(\d)(ti|super|xtx|xt|gre)\b",
        r"\1 \2",
        plain(f"{item.name} {item.chipset or ''}"),
    )
    return all(
        re.search(r"\b" + re.escape(tok) + r"\b", haystack) is not None
        for tok in tokens
    )


def filter_and_rank(
    items: Iterable[ProductCandidate],
    criteria: Criteria,
    strict_brand: bool = False,
) -> list[ProductCandidate]:
    def _eligible() -> Iterator[ProductCandidate]:
        for item in items:
            if criteria.family and not _matches_family(item, criteria.family):
                continue
            if (strict_brand or criteria.brand_policy == "required") and criteria.brand:
                if not _matches_brand(item, criteria.brand):
                    continue
            if criteria.min_cores is not None:
                if (
                    item.core_count is None
                    or item.core_count < criteria.min_cores
                ):
                    continue
            if criteria.min_memory_gb is not None:
                metric = (
                    item.capacity_gb
                    if item.category == "storage"
                    else item.memory_gb
                )
                if metric is None or metric < criteria.min_memory_gb:
                    continue
            if criteria.memory_gb is not None:
                if item.memory_gb is None or item.memory_gb != criteria.memory_gb:
                    continue
            if criteria.module_count is not None:
                if (
                    item.module_count is None
                    or item.module_count != criteria.module_count
                ):
                    continue
            if criteria.ddr_generation is not None:
                if item.ddr_generation != criteria.ddr_generation:
                    continue
            if criteria.min_wattage_w is not None:
                if (
                    item.wattage_w is None
                    or item.wattage_w < criteria.min_wattage_w
                ):
                    continue
            yield item

    def _sort_key(item: ProductCandidate) -> tuple[Any, ...]:
        stock_rank = 0 if item.stock_qty > 0 else 1
        brand_rank = 0
        if criteria.brand and not _matches_brand(item, criteria.brand):
            brand_rank = 1
        threshold_delta = 0.0
        if criteria.min_cores is not None and item.core_count is not None:
            threshold_delta = float(item.core_count - criteria.min_cores)
        elif criteria.min_memory_gb is not None:
            val = (
                item.capacity_gb
                if item.category == "storage"
                else item.memory_gb
            )
            if val is not None:
                threshold_delta = float(val - criteria.min_memory_gb)
        elif (
            criteria.min_wattage_w is not None
            and item.wattage_w is not None
        ):
            threshold_delta = float(
                item.wattage_w - criteria.min_wattage_w
            )
        price_order = (
            -item.price_ron
            if criteria.budget_max is not None
            else item.price_ron
        )
        return (
            stock_rank,
            brand_rank,
            threshold_delta,
            price_order,
            item.product_id,
        )

    ranked = list(_eligible())
    ranked.sort(key=_sort_key)
    return ranked


def _build_explanation(item: ProductCandidate, criteria: Criteria) -> str:
    parts: list[str] = [
        f"{item.category_name} — {item.price_ron:.2f} RON "
        f"(stoc: {item.stock_qty})"
    ]
    if item.category == "cpu":
        if item.core_count is not None:
            parts.append(f"{item.core_count} nuclee")
        if item.socket_code:
            parts.append(f"socket {item.socket_code}")
        if item.tdp is not None:
            parts.append(f"{item.tdp}W TDP")
    elif item.category == "gpu":
        if item.chipset:
            parts.append(item.chipset)
        if item.memory_gb is not None:
            parts.append(f"{item.memory_gb} GB VRAM")
    elif item.category == "ram":
        if item.ddr_generation:
            parts.append(item.ddr_generation)
        if item.memory_gb is not None:
            kit = (
                f"{item.module_count}x"
                f"{item.memory_gb // item.module_count} GB"
                if item.module_count
                else f"{item.memory_gb} GB"
            )
            parts.append(kit)
    elif item.category == "motherboard":
        if item.socket_code:
            parts.append(f"socket {item.socket_code}")
        if item.form_factor:
            parts.append(item.form_factor)
    elif item.category == "psu":
        if item.wattage_w is not None:
            parts.append(f"{item.wattage_w} W")
        if item.efficiency:
            parts.append(item.efficiency)
    elif item.category == "storage":
        if item.capacity_gb is not None:
            label = (
                f"{item.capacity_gb / 1000:g} TB"
                if item.capacity_gb >= 1000
                else f"{item.capacity_gb} GB"
            )
            parts.append(label)
        if item.interface:
            parts.append(item.interface)
    elif item.category == "case":
        if item.form_factor:
            parts.append(item.form_factor)
        if item.case_type:
            parts.append(item.case_type)
    if criteria.budget_max is not None:
        op = "<" if criteria.budget_exclusive else "<="
        parts.append(
            f"incadrat in plafon {op} {criteria.budget_max:.0f} RON"
        )
    return " | ".join(parts)


def serialize_product(
    item: ProductCandidate, criteria: Criteria | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "product_id": item.product_id,
        "name": item.name,
        "category": item.category,
        "category_slug": item.category_slug,
        "category_name": item.category_name,
        "brand": item.brand,
        "chipset_vendor": item.chipset_vendor,
        "price_ron": item.price_ron,
        "price": item.price_ron,
        "currency": CATALOG_CURRENCY,
        "stock_qty": item.stock_qty,
        "image_url": item.image_url,
        "specs": {
            "socket_code": item.socket_code,
            "core_count": item.core_count,
            "tdp": item.tdp,
            "chipset": item.chipset,
            "memory_gb": item.memory_gb,
            "module_count": item.module_count,
            "ddr_generation": item.ddr_generation,
            "capacity_gb": item.capacity_gb,
            "interface": item.interface,
            "wattage_w": item.wattage_w,
            "efficiency": item.efficiency,
            "case_type": item.case_type,
            "form_factor": item.form_factor,
        },
    }
    if criteria is not None:
        payload["explanation"] = _build_explanation(item, criteria)
    return payload


def create_ai_router(
    engine: Engine,
    image_resolver: Callable[[str, str | None], str],
) -> APIRouter:
    """Router izolat sub /api/ai, fara chei LLM externe."""
    router = APIRouter(prefix="/api/ai", tags=["ai-search"])
    search_limiter = _IpRateLimiter(SEARCH_RATE_LIMIT, RATE_WINDOW_SECONDS)
    products_limiter = _IpRateLimiter(PRODUCTS_RATE_LIMIT, RATE_WINDOW_SECONDS)

    @router.get("/health")
    def ai_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "mode": "demo",
            "interpreter_ready": True,
            "currency": CATALOG_CURRENCY,
        }

    @router.post("/search")
    async def ai_search(request: Request) -> JSONResponse:
        client_ip = request.client.host if request.client else "unknown"
        retry = search_limiter.check(client_ip)
        if retry is not None:
            return _error_response(
                429,
                "rate_limited",
                "Limita de 12 cereri/minut atinsa pentru cautarea locala.",
                retry_after=retry,
            )

        content_type = request.headers.get("content-type", "")
        if "application/json" not in content_type.lower():
            return _error_response(
                415,
                "unsupported_media_type",
                "Content-Type trebuie sa fie application/json.",
            )

        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            return _error_response(
                413, "body_too_large", "Corpul cererii depaseste limita de 4 KiB."
            )

        try:
            raw_payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _error_response(400, "invalid_input", "JSON invalid.")

        try:
            req = SearchRequest.model_validate(raw_payload)
        except ValidationError as exc:
            error_msg = exc.errors()[0].get(
                "msg", "verificati campul query"
            )
            return _error_response(
                400,
                "invalid_input",
                f"Parametri invalizi: {error_msg}.",
            )

        criteria, source, reason = interpret_local(req.query, req.scope)
        headers = {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }

        if criteria.intent == "clarify":
            return JSONResponse(
                status_code=200,
                headers=headers,
                content={
                    "mode": "demo",
                    "interpretation_source": source,
                    "criteria": criteria.model_dump(),
                    "total": 0,
                    "products": [],
                    "messages": [
                        reason or "Cererea necesita detalii suplimentare."
                    ],
                    "suggestions": [
                        "Procesor AMD sub 1500 lei",
                        "Placa video NVIDIA 12 GB sub 3200 lei",
                        "RAM DDR5 2x16GB sub 700 lei",
                        "Sursa 750W sub 600 lei",
                    ],
                    "clarification_reason": reason,
                },
            )

        if criteria.intent in {"build_request", "compatibility_check"}:
            checks = _build_required_checks(criteria.intent, criteria.usage)
            return JSONResponse(
                status_code=200,
                headers=headers,
                content={
                    "mode": "demo",
                    "interpretation_source": source,
                    "criteria": criteria.model_dump(),
                    "total": 0,
                    "products": [],
                    "messages": [
                        "Pentru o configurație complet compatibilă, verifică "
                        "specificațiile de mai jos sau folosește "
                        "Configuratorul PC."
                    ],
                    "suggestions": [
                        "Procesor AM5 pentru gaming sub 1800 lei",
                        "Placa de baza AM5 sub 1200 lei",
                    ],
                    "configuration": {
                        "mode": criteria.intent,
                        "required_checks": checks,
                    },
                },
            )

        assert criteria.category is not None
        try:
            candidates = _fetch_candidates(
                engine=engine,
                category=criteria.category,
                budget_max=criteria.budget_max,
                budget_exclusive=criteria.budget_exclusive,
                image_resolver=image_resolver,
            )
        except SQLAlchemyError as err:
            logger.error(
                "Eroare SQL in /api/ai/search (%s): %s", criteria.category, err
            )
            return _error_response(
                500, "internal_error", "Eroare SQL la citirea catalogului."
            )

        ranked = filter_and_rank(candidates, criteria)
        total = len(ranked)
        top_products = [
            serialize_product(p, criteria)
            for p in ranked[:MAX_AI_RESULTS]
        ]
        messages = (
            [
                f"Afișate {len(top_products)} din {total} produse găsite."
            ]
            if total > 0
            else ["Nu exista produse active care sa respecte toate filtrele cerute."]
        )

        return JSONResponse(
            status_code=200,
            headers=headers,
            content={
                "mode": "demo",
                "interpretation_source": source,
                "criteria": criteria.model_dump(),
                "total": total,
                "products": top_products,
                "messages": messages,
                "suggestions": (
                    [
                        f"Cauta {criteria.category} fara plafon de pret",
                        "Verifica compatibilitate CPU + placa de baza AM5",
                    ]
                    if total == 0
                    else []
                ),
            },
        )

    @router.get("/products")
    def ai_products(request: Request) -> JSONResponse:
        client_ip = request.client.host if request.client else "unknown"
        retry = products_limiter.check(client_ip)
        if retry is not None:
            return _error_response(
                429,
                "rate_limited",
                "Limita de 90 cereri/minut atinsa pentru catalogul AI.",
                retry_after=retry,
            )

        unknown = set(request.query_params.keys()) - ALLOWED_PRODUCTS_QUERY_PARAMS
        if unknown:
            return _error_response(
                400,
                "invalid_input",
                f"Parametri necunoscuti: {', '.join(sorted(unknown))}.",
            )

        qp = request.query_params
        raw_cat = qp.get("category")
        if not raw_cat or raw_cat not in CATEGORY_TO_SQL_SLUG:
            return _error_response(
                400,
                "invalid_input",
                (
                    "Parametrul 'category' este obligatoriu "
                    "(cpu, gpu, ram, motherboard, psu, case, cooler, "
                    "storage)."
                ),
            )
        category: CategoryKey = raw_cat  # type: ignore[assignment]

        raw_currency = qp.get("currency", CATALOG_CURRENCY).upper()
        if raw_currency not in {"USD", "RON", "EUR", "GBP", "OTHER"}:
            return _error_response(400, "invalid_input", "Moneda invalida.")
        if raw_currency != CATALOG_CURRENCY:
            return _error_response(
                400,
                "invalid_input",
                (
                    "Catalogul SQL stocheaza preturi exclusiv in RON; "
                    "trimite currency=RON sau omite parametrul."
                ),
            )

        try:
            page = int(qp.get("page", "1"))
            page_size = int(qp.get("page_size", str(DEFAULT_PAGE_SIZE)))
            if not (1 <= page <= MAX_PAGE) or not (1 <= page_size <= MAX_PAGE_SIZE):
                raise ValueError("Paginare in afara limitelor.")

            budget_max = float(qp["budget_max"]) if "budget_max" in qp else None
            if budget_max is not None and (
                budget_max <= 0 or not math.isfinite(budget_max)
            ):
                raise ValueError("budget_max trebuie sa fie pozitiv.")

            min_cores = (
                int(qp["min_cores"]) if "min_cores" in qp else None
            )
            min_memory_gb = (
                int(qp["min_memory_gb"])
                if "min_memory_gb" in qp
                else None
            )
            memory_gb = (
                int(qp["memory_gb"])
                if "memory_gb" in qp
                else None
            )
            module_count = (
                int(qp["module_count"])
                if "module_count" in qp
                else None
            )
            min_wattage_w = (
                int(qp["min_wattage_w"])
                if "min_wattage_w" in qp
                else None
            )
            raw_ddr = qp.get("ddr_generation")
            ddr_gen: Literal["DDR3", "DDR4", "DDR5"] | None = (
                raw_ddr.upper()
                if raw_ddr
                else None  # type: ignore[assignment]
            )
            if (
                ddr_gen is not None
                and ddr_gen not in {"DDR3", "DDR4", "DDR5"}
            ):
                raise ValueError("ddr_generation invalid.")
        except ValueError as err:
            return _error_response(400, "invalid_input", str(err))

        if min_cores is not None and category != "cpu":
            return _error_response(
                400,
                "invalid_input",
                "min_cores este valid doar pentru category=cpu.",
            )
        if min_memory_gb is not None and category not in {"gpu", "storage"}:
            return _error_response(
                400,
                "invalid_input",
                "min_memory_gb este valid doar pentru category=gpu sau storage.",
            )
        if (
            any(v is not None for v in (memory_gb, module_count, ddr_gen))
            and category != "ram"
        ):
            return _error_response(
                400,
                "invalid_input",
                (
                    "memory_gb, module_count si ddr_generation sunt "
                    "valide doar pentru category=ram."
                ),
            )
        if min_wattage_w is not None and category != "psu":
            return _error_response(
                400,
                "invalid_input",
                "min_wattage_w este valid doar pentru category=psu.",
            )

        criteria = Criteria(
            intent="component_search",
            category=category,
            brand=qp.get("brand"),
            brand_policy="required" if qp.get("brand") else None,
            family=qp.get("family"),
            min_cores=min_cores,
            min_memory_gb=min_memory_gb,
            memory_gb=memory_gb,
            module_count=module_count,
            ddr_generation=ddr_gen,
            min_wattage_w=min_wattage_w,
            budget_max=budget_max,
            currency=CATALOG_CURRENCY,
        )

        try:
            candidates = _fetch_candidates(
                engine=engine,
                category=category,
                budget_max=budget_max,
                budget_exclusive=False,
                image_resolver=image_resolver,
            )
        except SQLAlchemyError as err:
            logger.error(
                "Eroare SQL in /api/ai/products (%s): %s", category, err
            )
            return _error_response(
                500, "internal_error", "Eroare SQL la citirea produselor."
            )

        ranked = filter_and_rank(
            candidates, criteria, strict_brand=bool(criteria.brand)
        )
        total = len(ranked)
        start = (page - 1) * page_size
        page_items = [
            serialize_product(p)
            for p in ranked[start:start + page_size]
        ]

        return JSONResponse(
            status_code=200,
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
            content={
                "total": total,
                "page": page,
                "page_size": page_size,
                "products": page_items,
                "messages": (
                    [f"Pagina {page} — {len(page_items)} produse din {total}."]
                    if page_items
                    else ["Niciun produs gasit pentru filtrele selectate."]
                ),
            },
        )

    return router
