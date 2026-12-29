"""Per-phase meter model shared by the Solar API meter endpoint and the Modbus meter.

Derivations when a per-phase sensor is not configured:
  P    no per-phase power sensors → total split equally (3-phase) or all on phase 1
  V    nominal DEFAULT_GRID_VOLTAGE (only used for derivations; not reported by HTTP)
  I    P / V
  S    I * V  (credible when P≈0 but I/Q are not)
  Q    0
  PF   P / S, or ±1 by direction when S is not positive
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .const import DEFAULT_GRID_VOLTAGE


@dataclass(frozen=True, slots=True)
class PhaseReading:
    """Electrical values for one phase."""

    p: float
    i: float
    v: float
    v_measured: float | None
    s: float
    q: float
    pf: float


@dataclass(frozen=True, slots=True)
class MeterReading:
    """Electrical values for the whole meter. `phases` holds the active phases only."""

    p: float
    i: float
    s: float
    q: float
    pf: float
    frequency: float
    phases: tuple[PhaseReading, ...]
    wh_imp: float
    wh_exp: float
    wh_imp_phases: tuple[float, ...]
    wh_exp_phases: tuple[float, ...]


def power_factor(p: float, s: float, measured: float | None = None) -> float:
    """Measured PF if available, else derive its magnitude from P/S."""
    if measured is not None:
        return measured
    return min(1.0, round(abs(p) / abs(s), 3)) if s != 0 else 1.0


def read_meter(data: Mapping[str, Any]) -> MeterReading:
    """Build the meter model from coordinator data (P_Grid positive = import)."""
    p_total = data.get("P_Grid") or 0.0
    names = "ABC" if int(data.get("grid_phases") or 1) == 3 else "A"

    measured_p = [data.get(f"P_Grid_{x}") for x in names]
    if all(p is None for p in measured_p):
        powers = [p_total / len(names)] * len(names)
    else:
        powers = [p or 0.0 for p in measured_p]

    phases = []
    for x, p in zip(names, powers, strict=True):
        v_measured = data.get(f"V_Grid_{x}")
        v = v_measured or DEFAULT_GRID_VOLTAGE
        s_measured = data.get(f"S_Grid_{x}")
        i = data.get(f"I_Grid_{x}")
        if i is None:
            i = (abs(s_measured) / v) if s_measured is not None else p / v
            if p < 0:
                i = -abs(i)
        elif p != 0:
            i = abs(i) if p > 0 else -abs(i)
        s = abs(s_measured) if s_measured is not None else i * v
        phases.append(
            PhaseReading(
                p=p,
                i=i,
                v=v,
                v_measured=v_measured,
                s=s,
                q=data.get(f"Q_Grid_{x}") or 0.0,
                pf=power_factor(p, s, data.get(f"PF_Grid_{x}")),
            )
        )

    s_total = sum(abs(ph.s) for ph in phases)
    frequency = data.get("frequency")
    imported = [data.get(f"E_Grid_Import_{phase}") for phase in names]
    exported = [data.get(f"E_Grid_Export_{phase}") for phase in names]
    if all(value is not None for value in imported):
        wh_imp_phases = tuple(value for value in imported if value is not None)
        wh_imp = sum(wh_imp_phases)
    else:
        wh_imp = data.get("_tot_wh_imp") or 0.0
        wh_imp_phases = (wh_imp / len(names),) * len(names)
    if all(value is not None for value in exported):
        wh_exp_phases = tuple(value for value in exported if value is not None)
        wh_exp = sum(wh_exp_phases)
    else:
        wh_exp = data.get("_tot_wh_exp") or 0.0
        wh_exp_phases = (wh_exp / len(names),) * len(names)
    return MeterReading(
        p=p_total,
        i=sum(abs(ph.i) for ph in phases),
        s=s_total,
        q=sum(ph.q for ph in phases),
        pf=power_factor(p_total, s_total),
        frequency=50.0 if frequency is None else frequency,
        phases=tuple(phases),
        wh_imp=wh_imp,
        wh_exp=wh_exp,
        wh_imp_phases=wh_imp_phases,
        wh_exp_phases=wh_exp_phases,
    )
