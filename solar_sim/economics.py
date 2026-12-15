"""Економічний ефект: окупність, NPV, LCOE."""

from dataclasses import dataclass

import pandas as pd

from .config import Economics, Losses


@dataclass
class EconomicResult:
    capex: float  # капітальні витрати, грн
    first_year_savings: float  # економія за перший рік, грн
    simple_payback_years: float  # простий строк окупності, років
    discounted_payback_years: float | None  # дисконтований строк окупності
    npv: float  # чиста приведена вартість, грн
    lcoe: float  # приведена вартість енергії, грн/кВт·год
    cashflow: pd.DataFrame  # потоки грошей по роках


def evaluate(annual_energy_kwh: float, pdc0_kw: float, econ: Economics, losses: Losses) -> EconomicResult:
    """Розрахунок економіки станції на весь строк служби."""
    capex = econ.capex_per_kw * pdc0_kw
    rows = []
    cumulative = -capex
    cumulative_disc = -capex
    disc_energy = 0.0
    disc_costs = capex
    discounted_payback = None

    for year in range(1, econ.lifetime_years + 1):
        energy = annual_energy_kwh * (1 - losses.degradation_per_year) ** (year - 1)
        tariff = econ.tariff * (1 + econ.tariff_growth) ** (year - 1)
        cash = energy * tariff - econ.opex_per_year
        disc = (1 + econ.discount_rate) ** year

        prev_disc = cumulative_disc
        cumulative += cash
        cumulative_disc += cash / disc
        disc_energy += energy / disc
        disc_costs += econ.opex_per_year / disc
        if discounted_payback is None and cumulative_disc >= 0:
            discounted_payback = year - 1 + (-prev_disc) / (cash / disc)

        rows.append(
            {
                "рік": year,
                "енергія, кВт·год": energy,
                "тариф, грн": tariff,
                "грошовий потік, грн": cash,
                "накопичено, грн": cumulative,
                "накопичено (дисконт.), грн": cumulative_disc,
            }
        )

    first_savings = annual_energy_kwh * econ.tariff - econ.opex_per_year
    return EconomicResult(
        capex=capex,
        first_year_savings=first_savings,
        simple_payback_years=capex / first_savings if first_savings > 0 else float("inf"),
        discounted_payback_years=discounted_payback,
        npv=cumulative_disc,
        lcoe=disc_costs / disc_energy,
        cashflow=pd.DataFrame(rows).set_index("рік"),
    )
