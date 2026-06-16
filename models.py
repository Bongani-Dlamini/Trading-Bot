"""
models.py
=========
Lightweight dataclasses that move structured data between the modules.

Keeping these here (instead of passing loose dictionaries around) makes the
scanner, risk engine and alert formatters far easier to read and maintain.
"""

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Zone:
    """A horizontal support or resistance rectangle on the chart."""
    kind: str          # "support" or "resistance"
    top: float         # upper boundary of the rectangle
    bottom: float      # lower boundary of the rectangle
    touches: int       # how many times price has reacted from this zone
    is_flip: bool = False   # True if this is a flipped (broken + retested) zone

    @property
    def mid(self) -> float:
        return (self.top + self.bottom) / 2.0

    @property
    def is_valid(self) -> bool:
        # A zone is only tradable once price has respected it at least twice.
        from config import ZONE_MIN_TOUCHES
        return self.touches >= ZONE_MIN_TOUCHES


@dataclass
class FibResult:
    """Output of the Fibonacci auto-drawing engine for one timeframe."""
    direction: str          # "up" (low->high) or "down" (high->low)
    swing_low: float
    swing_high: float
    levels: dict            # {ratio: price} for every configured fib level
    in_entry_zone: bool     # price currently inside the 23.6%-38.2% band
    nearest_level: Optional[float] = None  # ratio of the closest fib level
    reversal_flagged: bool = False         # price reached the 161.8% level


@dataclass
class PlutonicResult:
    """Output of the Plutonic Code (moving-average) engine."""
    values: dict            # {code_name: latest MA value}
    macro_trend: str        # "up", "down" or "flat"
    closest_code: str       # which code is nearest to price (Proximity Principle)
    aligned: bool           # all codes stacked in clean trend order
    recent_char_shift: Optional[str] = None  # "blue" / "brown" if just crossed
    price: float = 0.0


@dataclass
class Signal:
    """A fully-formed trade idea ready to be scored, risk-sized and sent."""
    pair: str
    market_type: str        # "forex" / "crypto" / "index" / "commodity"
    direction: str          # "BUY" / "SELL"
    setup_type: str         # "Bounce" / "Break & Retest" / "Flip Zone"
    entry_tf: str
    confluence_tf: str

    entry: float
    stop_loss: float
    tp1: float
    tp2: float
    tp3: float

    score: int = 0          # number of aligned confluence layers
    confidence: str = ""    # "HIGH" / "MEDIUM"
    reasons: List[str] = field(default_factory=list)   # one per layer

    # Risk fields (filled in by risk.py)
    sl_pips: float = 0.0
    tp1_pips: float = 0.0
    tp2_pips: float = 0.0
    tp3_pips: float = 0.0
    rrr: float = 0.0
    position_size_formula: str = ""
    pip_value_note: str = ""
