"""Parameter schemas and strict validation for operators."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from vision_lab.core.types import Params, ParamValue
from vision_lab.errors import ErrorCode, LabError

Kind = Literal["int", "float", "enum", "bool"]


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: Kind
    default: ParamValue
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    choices: tuple[str, ...] = ()
    odd: bool = False


def int_param(name: str, default: int, low: int, high: int, *, odd: bool = False) -> ParamSpec:
    return ParamSpec(name, "int", default, float(low), float(high), 2.0 if odd else 1.0, odd=odd)


def float_param(name: str, default: float, low: float, high: float, *, step: float = 0.01) -> ParamSpec:
    return ParamSpec(name, "float", default, low, high, step)


def enum_param(name: str, default: str, choices: Sequence[str]) -> ParamSpec:
    return ParamSpec(name, "enum", default, choices=tuple(choices))


def bool_param(name: str, *, default: bool) -> ParamSpec:
    return ParamSpec(name, "bool", default)


def _bad(name: str, reason: str) -> LabError:
    return LabError(ErrorCode.INVALID_PARAMETER, name=name, reason=reason)


def _check_number(spec: ParamSpec, value: ParamValue) -> ParamValue:
    # bool is a subclass of int in Python; JSON `true` must never pass as the number 1.
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _bad(spec.name, "type")
    if spec.kind == "int" and not (isinstance(value, int) or float(value).is_integer()):
        raise _bad(spec.name, "type")
    number = int(value) if spec.kind == "int" else float(value)
    if isinstance(number, float) and not math.isfinite(number):
        raise _bad(spec.name, "range")
    low, high = spec.minimum, spec.maximum
    if (low is not None and number < low) or (high is not None and number > high):
        raise _bad(spec.name, "range")
    if spec.odd and int(number) % 2 == 0:
        raise _bad(spec.name, "odd")
    return number


def _check_one(spec: ParamSpec, value: ParamValue) -> ParamValue:
    if spec.kind == "bool":
        if not isinstance(value, bool):
            raise _bad(spec.name, "type")
        return value
    if spec.kind == "enum":
        if not isinstance(value, str) or value not in spec.choices:
            raise _bad(spec.name, "choice")
        return value
    return _check_number(spec, value)


def p_int(params: Params, name: str) -> int:
    """Typed accessor for a parameter that validate_parameters already checked."""
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(name)
    return value


def p_float(params: Params, name: str) -> float:
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(name)
    return float(value)


def p_str(params: Params, name: str) -> str:
    value = params[name]
    if not isinstance(value, str):
        raise TypeError(name)
    return value


def p_bool(params: Params, name: str) -> bool:
    value = params[name]
    if not isinstance(value, bool):
        raise TypeError(name)
    return value


def validate_parameters(specs: Sequence[ParamSpec], raw: Mapping[str, object]) -> Params:
    """Return a complete, normalised parameter dict or raise LabError(INVALID_PARAMETER).

    Unknown names are rejected rather than ignored, so a typo can never silently run defaults.
    """
    known = {spec.name for spec in specs}
    for name in raw:
        if name not in known:
            raise _bad(str(name)[:40], "unknown")
    result: Params = {}
    for spec in specs:
        value = raw.get(spec.name, spec.default)
        if not isinstance(value, bool | int | float | str):
            raise _bad(spec.name, "type")
        result[spec.name] = _check_one(spec, value)
    return result
