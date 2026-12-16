"""
NEPSE multi-session failed-breakout research engine.

Rules:
1. Only completed, validated daily candles.
2. Breakout against a previously confirmed swing level.
3. Strict close beyond the swing triggers a breakout candidate.
4. Subsequent strict close inside the level confirms failure.
5. Confirmation must occur within the configured session window.
6. Continued directional expansion can invalidate the failure candidate.
7. Unresolved candidates expire when the confirmation window closes.
8. Terminal states cannot reactivate.
9. No future data, production scoring or trading recommendations.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import date, datetime
from enum import Enum
from fractions import Fraction
from math import isfinite
from zoneinfo import ZoneInfo


def _threshold(price: float, pct: float, sign: int) -> Fraction:
    # Decimal spellings of validated floats preserve exact percentage boundaries.
    return Fraction(str(price)) * (1 + sign * Fraction(str(pct)) / 100)


def _finite_derived(value) -> float:
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("nonfinite_derived_breakout_value") from exc
    if not isfinite(result):
        raise ValueError("nonfinite_derived_breakout_value")
    return result


class Direction(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"


class BreakoutState(str, Enum):
    TRIGGERED = "triggered"
    MONITORING = "monitoring"
    FAILURE_CONFIRMED = "failure_confirmed"
    INVALIDATED = "invalidated"
    EXPIRED = "expired"


TERMINAL_STATES = {
    BreakoutState.FAILURE_CONFIRMED,
    BreakoutState.INVALIDATED,
    BreakoutState.EXPIRED,
}

ALLOWED_TRANSITIONS: dict[BreakoutState, set[BreakoutState]] = {
    BreakoutState.TRIGGERED: {
        BreakoutState.MONITORING,
        BreakoutState.FAILURE_CONFIRMED,
        BreakoutState.INVALIDATED,
        BreakoutState.EXPIRED,
    },
    BreakoutState.MONITORING: {
        BreakoutState.FAILURE_CONFIRMED,
        BreakoutState.INVALIDATED,
        BreakoutState.EXPIRED,
    },
}


@dataclass(frozen=True)
class FailedBreakoutConfig:
    # Explicit research parameters; not calibrated NEPSE thresholds.
    confirmation_sessions: int = 5
    minimum_breakout_pct: float = 0.0
    minimum_reentry_pct: float = 0.0
    continuation_invalidation_pct: float = 3.0
    pivot_width: int = 2

    def __post_init__(self) -> None:
        for name in ("confirmation_sessions", "pivot_width"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")

        for name in (
            "minimum_breakout_pct",
            "minimum_reentry_pct",
            "continuation_invalidation_pct",
        ):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or not 0 <= value < 100
            ):
                raise ValueError(f"{name} must be finite and within [0, 100)")

        if self.continuation_invalidation_pct <= self.minimum_breakout_pct:
            raise ValueError("Continuation threshold must exceed breakout threshold")


@dataclass(frozen=True)
class Candle:
    session_date: str
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class SwingLevel:
    side: str
    price: float
    pivot_session: str
    confirmed_session: str


@dataclass(frozen=True)
class LifecycleEvent:
    session_date: str
    state: str
    reason: str
    observed_close: float
    sessions_elapsed: int


@dataclass
class BreakoutCandidate:
    candidate_id: str
    direction: str
    level: float

    pivot_session: str
    pivot_confirmed_session: str

    trigger_session: str
    trigger_index: int
    trigger_close: float
    trigger_high: float
    trigger_low: float

    expiry_index: int
    invalidation_level: float
    reentry_level: float

    state: BreakoutState = BreakoutState.TRIGGERED
    sessions_elapsed: int = 0
    monitoring_sessions: int = 0

    maximum_extension_pct: float = 0.0
    maximum_extension_session: str | None = None
    maximum_reentry_pct: float = 0.0
    maximum_reentry_session: str | None = None

    resolution_session: str | None = None
    resolution_close: float | None = None
    resolution_reason: str | None = None

    history: list[LifecycleEvent] | None = None

    def __post_init__(self) -> None:
        if self.history is None:
            self.history = []

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def remaining_sessions(self, current_index: int) -> int:
        if self.terminal:
            return 0
        return max(0, self.expiry_index - current_index)

    def transition(
        self,
        new_state: BreakoutState,
        candle: Candle,
        index: int,
        reason: str,
    ) -> None:
        if self.terminal:
            raise RuntimeError("Terminal breakout candidates cannot transition")

        if new_state not in ALLOWED_TRANSITIONS.get(self.state, set()):
            raise RuntimeError(f"Invalid transition: {self.state} -> {new_state}")

        self.state = new_state
        self.sessions_elapsed = index - self.trigger_index

        self.history.append(
            LifecycleEvent(
                session_date=candle.session_date,
                state=new_state.value,
                reason=reason,
                observed_close=candle.close,
                sessions_elapsed=self.sessions_elapsed,
            )
        )

        if self.terminal:
            self.resolution_session = candle.session_date
            self.resolution_close = candle.close
            self.resolution_reason = reason

    def serialize(self, current_index: int | None = None) -> dict:
        result = asdict(self)
        result["state"] = self.state.value
        result["terminal"] = self.terminal
        result["active"] = not self.terminal
        if current_index is not None:
            result["remaining_confirmation_sessions"] = self.remaining_sessions(current_index)
        return result


def validate_candles(rows: list[dict]) -> list[Candle]:
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")

    candles: list[Candle] = []
    seen: set[str] = set()

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"Row {index}: invalid row")

        if row.get("completed") is not True:
            raise ValueError(f"Row {index}: incomplete candle")

        raw_date = row.get("session_date", row.get("date"))
        try:
            session = date.fromisoformat(str(raw_date)).isoformat()
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Row {index}: invalid session date") from exc

        if session in seen:
            raise ValueError(f"Duplicate session date: {session}")

        seen.add(session)
        values: dict[str, float] = {}

        for key in ("open", "high", "low", "close", "volume"):
            raw_value = row.get(key)
            if isinstance(raw_value, bool):
                raise ValueError(f"{session}: boolean {key} is invalid")

            try:
                value = float(raw_value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"{session}: invalid {key}") from exc

            if not isfinite(value):
                raise ValueError(f"{session}: non-finite {key}")

            if key == "volume":
                if value < 0:
                    raise ValueError(f"{session}: negative volume")
            elif value <= 0:
                raise ValueError(f"{session}: non-positive price")

            values[key] = value

        if values["high"] < max(values["open"], values["close"], values["low"]):
            raise ValueError(f"{session}: inconsistent high")

        if values["low"] > min(values["open"], values["close"], values["high"]):
            raise ValueError(f"{session}: inconsistent low")

        candles.append(Candle(session_date=session, **values))

    return sorted(candles, key=lambda candle: candle.session_date)


class FailedBreakoutEngine:
    def __init__(self, config: FailedBreakoutConfig | None = None) -> None:
        self.config = config or FailedBreakoutConfig()
        self.candles: list[Candle] = []
        self.active_levels: dict[str, SwingLevel] = {}
        self.consumed_levels: set[tuple[str, str, float]] = set()
        self.candidates: dict[str, BreakoutCandidate] = {}
        self.active_candidates: dict[str, BreakoutCandidate] = {}

    def _confirm_pivots(self, index: int) -> None:
        width = self.config.pivot_width
        pivot_index = index - width

        if pivot_index < width:
            return

        pivot = self.candles[pivot_index]
        window = self.candles[pivot_index - width : index + 1]
        neighbors = [candle for j, candle in enumerate(window) if j != width]

        if all(pivot.high > candle.high for candle in neighbors):
            self.active_levels["high"] = SwingLevel(
                side="high",
                price=pivot.high,
                pivot_session=pivot.session_date,
                confirmed_session=self.candles[index].session_date,
            )

        if all(pivot.low < candle.low for candle in neighbors):
            self.active_levels["low"] = SwingLevel(
                side="low",
                price=pivot.low,
                pivot_session=pivot.session_date,
                confirmed_session=self.candles[index].session_date,
            )

    def _create_candidate(
        self,
        level: SwingLevel,
        candle: Candle,
        index: int,
    ) -> BreakoutCandidate:
        bullish = level.side == "high"
        direction = Direction.BULLISH.value if bullish else Direction.BEARISH.value

        invalidation_level = _finite_derived(_threshold(
            level.price, self.config.continuation_invalidation_pct, 1 if bullish else -1))
        reentry_level = _finite_derived(_threshold(
            level.price, self.config.minimum_reentry_pct, -1 if bullish else 1))

        identity = (
            f"{direction}:{level.pivot_session}:{level.price:.6f}:"
            f"{candle.session_date}"
        )

        candidate = BreakoutCandidate(
            candidate_id=identity,
            direction=direction,
            level=level.price,
            pivot_session=level.pivot_session,
            pivot_confirmed_session=level.confirmed_session,
            trigger_session=candle.session_date,
            trigger_index=index,
            trigger_close=candle.close,
            trigger_high=candle.high,
            trigger_low=candle.low,
            expiry_index=index + self.config.confirmation_sessions,
            invalidation_level=invalidation_level,
            reentry_level=reentry_level,
        )

        candidate.history.append(
            LifecycleEvent(
                session_date=candle.session_date,
                state=BreakoutState.TRIGGERED.value,
                reason="strict_close_beyond_confirmed_swing",
                observed_close=candle.close,
                sessions_elapsed=0,
            )
        )

        self._update_excursions(candidate, candle)
        self.candidates[identity] = candidate
        self.active_candidates[identity] = candidate
        return candidate

    def _update_excursions(
        self,
        candidate: BreakoutCandidate,
        candle: Candle,
    ) -> None:
        level = candidate.level

        if candidate.direction == Direction.BULLISH.value:
            extension = ((candle.high - level) / level) * 100
            reentry = ((level - candle.close) / level) * 100
        else:
            extension = ((level - candle.low) / level) * 100
            reentry = ((candle.close - level) / level) * 100

        extension = _finite_derived(max(extension, 0.0))
        reentry = _finite_derived(max(reentry, 0.0))

        if extension > candidate.maximum_extension_pct:
            candidate.maximum_extension_pct = extension
            candidate.maximum_extension_session = candle.session_date

        if reentry > candidate.maximum_reentry_pct:
            candidate.maximum_reentry_pct = reentry
            candidate.maximum_reentry_session = candle.session_date

    def _failure_confirmed(
        self,
        candidate: BreakoutCandidate,
        candle: Candle,
    ) -> bool:
        bullish = candidate.direction == Direction.BULLISH.value
        boundary = _threshold(candidate.level, self.config.minimum_reentry_pct, -1 if bullish else 1)
        close = Fraction(str(candle.close))
        return close < boundary if bullish else close > boundary

    def _continuation_invalidated(
        self,
        candidate: BreakoutCandidate,
        candle: Candle,
    ) -> bool:
        bullish = candidate.direction == Direction.BULLISH.value
        boundary = _threshold(candidate.level, self.config.continuation_invalidation_pct, 1 if bullish else -1)
        close = Fraction(str(candle.close))
        return close >= boundary if bullish else close <= boundary

    def _process_existing(
        self,
        candle: Candle,
        index: int,
    ) -> list[BreakoutCandidate]:
        newly_resolved_failures = []
        for identity, candidate in list(self.active_candidates.items()):
            if index <= candidate.trigger_index:
                continue

            candidate.sessions_elapsed = index - candidate.trigger_index
            self._update_excursions(candidate, candle)

            if index > candidate.expiry_index:
                candidate.transition(
                    BreakoutState.EXPIRED,
                    candle,
                    index,
                    "confirmation_window_exceeded",
                )
            elif self._failure_confirmed(candidate, candle):
                candidate.transition(
                    BreakoutState.FAILURE_CONFIRMED,
                    candle,
                    index,
                    "strict_close_back_inside_breakout_level",
                )
            elif self._continuation_invalidated(candidate, candle):
                candidate.transition(
                    BreakoutState.INVALIDATED,
                    candle,
                    index,
                    "directional_continuation_threshold_reached",
                )
            elif index == candidate.expiry_index:
                candidate.transition(
                    BreakoutState.EXPIRED,
                    candle,
                    index,
                    "confirmation_window_closed_without_resolution",
                )
            else:
                if candidate.state == BreakoutState.TRIGGERED:
                    candidate.transition(
                        BreakoutState.MONITORING,
                        candle,
                        index,
                        "awaiting_subsequent_close_confirmation",
                    )
                candidate.monitoring_sessions += 1

            if candidate.terminal:
                if candidate.state == BreakoutState.FAILURE_CONFIRMED:
                    newly_resolved_failures.append(candidate)
                del self.active_candidates[identity]
        return newly_resolved_failures

    def _detect_new_breakouts(
        self,
        candle: Candle,
        index: int,
    ) -> None:
        for side, level in list(self.active_levels.items()):
            level_key = (side, level.pivot_session, level.price)
            if level_key in self.consumed_levels:
                continue

            if candle.session_date <= level.confirmed_session:
                continue

            boundary = _threshold(level.price, self.config.minimum_breakout_pct, 1 if side == "high" else -1)
            close = Fraction(str(candle.close))
            crossed = close > boundary if side == "high" else close < boundary

            if not crossed:
                continue

            candidate = self._create_candidate(level, candle, index)
            self.consumed_levels.add(level_key)
            del self.active_levels[side]

            if self._continuation_invalidated(candidate, candle):
                candidate.transition(
                    BreakoutState.INVALIDATED,
                    candle,
                    index,
                    "trigger_already_exceeds_continuation_threshold",
                )
                del self.active_candidates[candidate.candidate_id]

    def process(self, candle: Candle) -> None:
        if not isinstance(candle, Candle):
            raise ValueError("Expected a validated Candle")
        candle = validate_candles([{**asdict(candle), "completed": True}])[0]
        if self.candles:
            previous = self.candles[-1].session_date
            if candle.session_date <= previous:
                raise ValueError("Candles must arrive in chronological order")

        # Derived-value checks can fail after candidate lifecycle methods have
        # begun mutating state. Stage only the small mutable candidate state so
        # a rejected candle can be retried without advancing the engine.
        previous_length = len(self.candles)
        previous_levels = self.active_levels.copy()
        previous_consumed = self.consumed_levels.copy()
        previous_candidates, previous_active = deepcopy((self.candidates, self.active_candidates))
        self.candles.append(candle)
        index = len(self.candles) - 1
        try:
            newly_resolved_failures = self._process_existing(candle, index)
            self._detect_new_breakouts(candle, index)
            self._confirm_pivots(index)
        except (ValueError, OverflowError):
            del self.candles[previous_length:]
            self.active_levels = previous_levels
            self.consumed_levels = previous_consumed
            self.candidates = previous_candidates
            self.active_candidates = previous_active
            raise
        return newly_resolved_failures

    def snapshot(self) -> dict:
        current_index = len(self.candles) - 1 if self.candles else None
        all_candidates = [
            candidate.serialize(current_index)
            for candidate in self.candidates.values()
        ]

        counts = {state.value: 0 for state in BreakoutState}
        for candidate in self.candidates.values():
            counts[candidate.state.value] += 1

        confirmed = [
            candidate
            for candidate in all_candidates
            if candidate["state"] == BreakoutState.FAILURE_CONFIRMED.value
        ]

        return {
            "method": "multi_session_failed_breakout_v2",
            "status": (
                "research_only"
                if len(self.candles) >= self.config.pivot_width * 2 + 2
                else "insufficient_history"
            ),
            "as_of_session": (
                self.candles[-1].session_date if self.candles else None
            ),
            "history_sessions": len(self.candles),
            "configuration": asdict(self.config),
            "counts": counts,
            "candidates": all_candidates,
            "active_candidates": [
                candidate.serialize(current_index)
                for candidate in self.active_candidates.values()
            ],
            "confirmed_failures": confirmed,
            "failed_upside_breakouts": [
                candidate
                for candidate in confirmed
                if candidate["direction"] == Direction.BULLISH.value
            ],
            "failed_downside_breakouts": [
                candidate
                for candidate in confirmed
                if candidate["direction"] == Direction.BEARISH.value
            ],
            "invalidated_candidates": [
                candidate
                for candidate in all_candidates
                if candidate["state"] == BreakoutState.INVALIDATED.value
            ],
            "expired_candidates": [
                candidate
                for candidate in all_candidates
                if candidate["state"] == BreakoutState.EXPIRED.value
            ],
            "production_score": None,
            "action": "NO TRADE",
            "recommendation_enabled": False,
            "limitations": [
                "Parameters are configurable research defaults.",
                "Session continuity must be independently verified.",
                "Daily OHLC cannot establish intraday event order.",
                "Failure observations do not prove manipulation.",
                "No predictive calibration or execution authorization.",
            ],
        }


def detect_failed_breakouts(
    rows: list[dict],
    *,
    eligible: bool = False,
    verified_sessions: list[str] | None = None,
    as_of: str | None = None,
    decision_at: str | None = None,
    config: FailedBreakoutConfig | None = None,
) -> dict:
    base = {
        "status": "unavailable",
        "candidates": [],
        "active_candidates": [],
        "confirmed_failures": [],
        "production_score": None,
        "action": "NO TRADE",
        "recommendation_enabled": False,
    }

    if eligible is not True:
        return {**base, "reason": "eligibility_unverified"}

    if not verified_sessions or as_of is None:
        return {**base, "reason": "verified_calendar_or_cutoff_missing"}
    if decision_at is None:
        return {**base, "reason": "decision_timestamp_missing"}

    try:
        cutoff = date.fromisoformat(str(as_of))
        decision_time = datetime.fromisoformat(str(decision_at).replace("Z", "+00:00"))
        if decision_time.utcoffset() is None:
            raise ValueError("Decision timestamp must be timezone-aware")
        kathmandu_decision_date = decision_time.astimezone(ZoneInfo("Asia/Kathmandu")).date()
        if cutoff > kathmandu_decision_date:
            raise ValueError("Cutoff session is after the Kathmandu decision date")
        calendar = [date.fromisoformat(str(day)).isoformat() for day in verified_sessions]

        if calendar != sorted(set(calendar)):
            raise ValueError("Calendar must be unique and ascending")

        if cutoff.isoformat() not in set(calendar):
            raise ValueError("Cutoff session must exist in verified calendar")

        if not isinstance(rows, list):
            raise ValueError("rows must be a list")

        prefix: list[dict] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Invalid candle row")

            session = date.fromisoformat(
                str(row.get("session_date", row.get("date")))
            )
            if session <= cutoff:
                available_at = datetime.fromisoformat(
                    str(row.get("available_at")).replace("Z", "+00:00")
                )
                if available_at.utcoffset() is None:
                    raise ValueError("Candle availability must be timezone-aware")
                if available_at > decision_time:
                    return {**base, "reason": "candle_not_available_at_decision",
                            "session_date": session.isoformat()}
                prefix.append(row)

        candles = validate_candles(prefix)
    except (ValueError, TypeError) as exc:
        return {
            **base,
            "reason": "invalid_input",
            "detail": str(exc),
        }

    if not candles:
        return {**base, "reason": "empty_history"}

    cutoff_string = cutoff.isoformat()
    if candles[-1].session_date != cutoff_string:
        return {**base, "reason": "missing_current_session"}

    expected = {
        session
        for session in calendar
        if candles[0].session_date <= session <= cutoff_string
    }
    observed = {candle.session_date for candle in candles}

    if observed != expected:
        return {
            **base,
            "reason": "calendar_coverage_mismatch",
            "missing_sessions": sorted(expected - observed),
            "unexpected_sessions": sorted(observed - expected),
        }

    engine = FailedBreakoutEngine(config)
    try:
        for candle in candles:
            engine.process(candle)
    except (ValueError, OverflowError) as exc:
        return {**base, "reason": "invalid_derived_values", "detail": str(exc)}

    return engine.snapshot()
