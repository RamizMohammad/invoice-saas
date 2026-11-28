"""
Engine fallback.

Engines are tried in order (in-house first, Gemini after, by default). The
next engine is tried when the current one:
  * raises, or
  * runs past its timeout, or
  * answers with a mean field confidence below its threshold.

A low-confidence answer is kept: if every later engine fails, it is used
rather than failing the document. Every try is recorded as an EngineAttempt
so the extraction record shows what happened.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import asdict, dataclass

from src.common.errors.classify import classify_exception
from src.engine.extraction.engines.base import EngineError, EngineOutput, EngineRequest, ExtractionEngine

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EngineSlot:
    engine: ExtractionEngine
    timeout_seconds: float
    min_confidence: float | None = None


@dataclass
class EngineAttempt:
    engine: str
    outcome: str  # ok | error | timeout | low_confidence
    duration_ms: int
    error_code: str | None = None
    detail: str | None = None
    mean_confidence: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class AllEnginesFailedError(EngineError):
    def __init__(self, last: BaseException | None, attempts: list[EngineAttempt]) -> None:
        if last is None:
            super().__init__("no_engine_configured", "No extraction engine is configured.")
        else:
            user_message, error_code, detail = classify_exception(last)
            super().__init__(error_code, user_message, detail=detail)
        self.attempts = attempts


class EngineRouter:
    def __init__(self, slots: list[EngineSlot]) -> None:
        self._slots = slots

    @property
    def engine_names(self) -> list[str]:
        return [slot.engine.name for slot in self._slots]

    async def run(self, request: EngineRequest) -> tuple[EngineOutput, list[EngineAttempt]]:
        attempts: list[EngineAttempt] = []
        kept: EngineOutput | None = None
        last_error: BaseException | None = None

        for index, slot in enumerate(self._slots):
            name = slot.engine.name
            is_last = index == len(self._slots) - 1
            started = time.monotonic()
            try:
                output = await asyncio.wait_for(slot.engine.extract(request), timeout=slot.timeout_seconds)
            except TimeoutError as exc:
                last_error = exc
                attempts.append(EngineAttempt(name, "timeout", _ms(started), "engine_timeout"))
                logger.warning("Engine timed out | engine=%s | after=%ss", name, slot.timeout_seconds)
                continue
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = exc
                _, error_code, detail = classify_exception(exc)
                attempts.append(EngineAttempt(name, "error", _ms(started), error_code, detail[:500]))
                logger.warning("Engine failed | engine=%s | error_code=%s", name, error_code, exc_info=True)
                continue

            mean = output.mean_confidence
            if slot.min_confidence is not None and mean is not None and mean < slot.min_confidence and not is_last:
                attempts.append(EngineAttempt(name, "low_confidence", _ms(started), mean_confidence=round(mean, 4)))
                logger.info("Engine below confidence threshold | engine=%s | mean=%.3f", name, mean)
                kept = kept or output
                continue

            attempts.append(EngineAttempt(name, "ok", _ms(started), mean_confidence=_round(mean)))
            return output, attempts

        if kept is not None:
            logger.info("Using the low-confidence result | engine=%s", kept.engine)
            return kept, attempts
        raise AllEnginesFailedError(last_error, attempts)


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _round(value: float | None) -> float | None:
    return round(value, 4) if value is not None else None
