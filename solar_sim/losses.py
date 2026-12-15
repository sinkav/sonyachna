"""Системні втрати та їх розподіл за видами."""

import pandas as pd

from .config import Losses


def loss_factors(losses: Losses) -> dict[str, float]:
    """Частки втрат, що застосовуються послідовно до генерації."""
    return {
        "Забруднення": losses.soiling,
        "Затінення": losses.shading,
        "Розбіжність модулів": losses.mismatch,
        "DC-кабелі": losses.wiring_dc,
        "AC-кабелі": losses.wiring_ac,
        "Простої": losses.availability,
    }


def apply_losses(sim: pd.DataFrame, losses: Losses) -> tuple[pd.DataFrame, pd.Series]:
    """Застосовує системні втрати до AC-потужності.

    Повертає (sim з колонкою p_net у кВт, енергія кожного виду втрат у кВт·год).
    Інтервал даних вважається погодинним, тож кВт = кВт·год за годину.
    """
    remaining = sim["p_ac"].sum()
    breakdown = {}
    total_factor = 1.0
    for name, share in loss_factors(losses).items():
        lost = remaining * share
        breakdown[name] = lost
        remaining -= lost
        total_factor *= 1 - share

    result = sim.copy()
    result["p_net"] = sim["p_ac"] * total_factor
    return result, pd.Series(breakdown, name="втрати, кВт·год")


def energy_balance(sim: pd.DataFrame) -> dict[str, float]:
    """Річний баланс енергії, кВт·год: DC, AC, після втрат."""
    return {
        "DC": sim["p_dc"].sum(),
        "AC (після інвертора)": sim["p_ac"].sum(),
        "Корисна генерація": sim["p_net"].sum(),
    }
