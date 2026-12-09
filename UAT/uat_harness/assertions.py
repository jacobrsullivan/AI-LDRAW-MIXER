"""
Explicit Optimization-Safe Assertion Recorder (`UAT/uat_harness/assertions.py`).

Replaces bare Python `assert` statements across UAT runners and oracles so running under
`python -O` / `PYTHONOPTIMIZE=1` NEVER strips file-hash, network-leak, or geometry checks.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import sys
from typing import Any, Dict, List, Sequence, Tuple


class UATAssertionFailureError(RuntimeError):
    """Raised when an explicit UAT check fails and immediate stop is requested."""


class OptimizedPythonBlockedError(RuntimeError):
    """Raised when an entry point refuses `python -O` optimized execution."""


def check_python_optimize_flag() -> Tuple[bool, int, str]:
    opt = int(getattr(sys.flags, "optimize", 0))
    if opt > 0:
        return (
            False,
            opt,
            f"Python interpreter is running with optimize={opt} (-O); assert-based legacy checks are disabled.",
        )
    return True, 0, "Python optimize=0 (standard mode)."


def refuse_optimized_python_if_enabled() -> None:
    ok, _opt, msg = check_python_optimize_flag()
    if not ok:
        raise OptimizedPythonBlockedError(msg)


@dataclass(frozen=True)
class AssertionResult:
    name: str
    passed: bool
    expected: Any
    observed: Any
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AssertionRecorder:
    """Collects named, explicit comparisons independently of Python's `__debug__` flag."""

    def __init__(self, *, fail_fast: bool = True) -> None:
        self.fail_fast = fail_fast
        self.results: List[AssertionResult] = []

    def record(
        self,
        name: str,
        passed: bool,
        *,
        expected: Any,
        observed: Any,
        detail: str = "",
        fail_fast: bool | None = None,
    ) -> AssertionResult:
        res = AssertionResult(
            name=str(name),
            passed=bool(passed),
            expected=expected,
            observed=observed,
            detail=str(detail),
        )
        self.results.append(res)
        should_raise = self.fail_fast if fail_fast is None else fail_fast
        if not res.passed and should_raise:
            msg = f"UAT assertion {name!r} failed: expected={expected!r}, observed={observed!r}"
            if detail:
                msg = f"{msg} ({detail})"
            raise UATAssertionFailureError(msg)
        return res

    def check_true(
        self,
        name: str,
        condition: bool,
        *,
        expected: Any = True,
        observed: Any = None,
        detail: str = "",
        fail_fast: bool | None = None,
    ) -> AssertionResult:
        obs = bool(condition) if observed is None else observed
        return self.record(
            name,
            bool(condition),
            expected=expected,
            observed=obs,
            detail=detail,
            fail_fast=fail_fast,
        )

    def check_eq(
        self,
        name: str,
        observed: Any,
        expected: Any,
        *,
        detail: str = "",
        fail_fast: bool | None = None,
    ) -> AssertionResult:
        return self.record(
            name,
            observed == expected,
            expected=expected,
            observed=observed,
            detail=detail,
            fail_fast=fail_fast,
        )

    def check_ne(
        self,
        name: str,
        observed: Any,
        forbidden: Any,
        *,
        detail: str = "",
        fail_fast: bool | None = None,
    ) -> AssertionResult:
        return self.record(
            name,
            observed != forbidden,
            expected=f"!= {forbidden!r}",
            observed=observed,
            detail=detail,
            fail_fast=fail_fast,
        )

    def check_ge(
        self,
        name: str,
        observed: float | int,
        minimum: float | int,
        *,
        detail: str = "",
        fail_fast: bool | None = None,
    ) -> AssertionResult:
        return self.record(
            name,
            observed >= minimum,
            expected=f">= {minimum}",
            observed=observed,
            detail=detail,
            fail_fast=fail_fast,
        )

    def check_le(
        self,
        name: str,
        observed: float | int,
        maximum: float | int,
        *,
        detail: str = "",
        fail_fast: bool | None = None,
    ) -> AssertionResult:
        return self.record(
            name,
            observed <= maximum,
            expected=f"<= {maximum}",
            observed=observed,
            detail=detail,
            fail_fast=fail_fast,
        )

    def check_in(
        self,
        name: str,
        member: Any,
        container: Sequence[Any],
        *,
        detail: str = "",
        fail_fast: bool | None = None,
    ) -> AssertionResult:
        return self.record(
            name,
            member in container,
            expected=f"in {list(container)!r}",
            observed=member,
            detail=detail,
            fail_fast=fail_fast,
        )

    @property
    def all_passed(self) -> bool:
        return len(self.results) > 0 and all(r.passed for r in self.results)

    @property
    def failed_names(self) -> List[str]:
        return [r.name for r in self.results if not r.passed]

    def to_list(self) -> List[Dict[str, Any]]:
        return [r.to_dict() for r in self.results]
