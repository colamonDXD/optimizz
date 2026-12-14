"""Settings, read from the environment and an optional .env file in the project root."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except ImportError:  # python-dotenv is optional
    pass

DATA_DIR = os.environ.get("OPTUNE_DATA", os.path.join(ROOT, "data"))
WEB_DIR = os.path.join(ROOT, "web")
os.makedirs(DATA_DIR, exist_ok=True)

AGNES_BASE_URL = os.environ.get("AGNES_BASE_URL", "https://apihub.agnes-ai.com/v1").rstrip("/")
AGNES_MODEL = os.environ.get("AGNES_MODEL", "agnes-3.0-flash")
# USD per 1M tokens, list price for agnes-3.0-flash (agnes-ai.com/en/docs/pricing, checked 2026-12-07).
PRICE_IN = float(os.environ.get("AGNES_PRICE_IN", "0.05"))
PRICE_OUT = float(os.environ.get("AGNES_PRICE_OUT", "0.15"))
MAX_TOKENS = int(os.environ.get("AGNES_MAX_TOKENS", "3000"))

_state = {"mode": os.environ.get("OPTUNE_MODE", "live").lower()}


# Hosted demo: offline replay only, and visitors cannot submit code (the sandbox is not a security boundary).
PUBLIC = os.environ.get("OPTUNE_PUBLIC") == "1"
if PUBLIC:
    _state["mode"] = "mock"


def api_key():
    if PUBLIC:
        return ""
    return os.environ.get("AGNES_API_KEY", "").strip()


def requested_mode():
    return _state["mode"]


def set_mode(mode):
    if mode not in ("live", "mock"):
        raise ValueError("mode must be 'live' or 'mock'")
    _state["mode"] = mode


def live():
    """Live only when asked for AND a key is configured: never pretend."""
    return _state["mode"] == "live" and bool(api_key())
