"""Запуск повної симуляції: python -m solar_sim [--source clearsky]."""

import argparse
from pathlib import Path

from . import economics, generation, losses, plots, weather
from .config import SimulationConfig


def run(source: str = "pvgis", out_dir: Path = Path("output")) -> dict:
    cfg = SimulationConfig()
    meteo = weather.get_weather(cfg.location, source)
    sim = generation.simulate(meteo, cfg.location, cfg.system)
    sim, loss_kwh = losses.apply_losses(sim, cfg.losses)
    balance = losses.energy_balance(sim)
    econ = economics.evaluate(
        balance["Корисна генерація"], cfg.system.pdc0_kw, cfg.economics, cfg.losses
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    sim.to_csv(out_dir / "hourly.csv")
    econ.cashflow.to_csv(out_dir / "cashflow.csv")
    plots.daily_profiles(sim, out_dir / "daily_profiles.png")
    plots.monthly_energy(sim, out_dir / "monthly_energy.png")
    plots.losses_breakdown(loss_kwh, out_dir / "losses.png")
    plots.payback(econ.cashflow, out_dir / "payback.png")

    print(f"Станція {cfg.system.pdc0_kw} кВт, {cfg.location.name}, дані: {source}")
    print(f"Річна інсоляція на панелі: {sim['poa'].sum() / 1000:.0f} кВт·год/м²")
    for name, value in balance.items():
        print(f"  {name}: {value:,.0f} кВт·год")
    print(f"Питомий виробіток: {balance['Корисна генерація'] / cfg.system.pdc0_kw:.0f} кВт·год/кВт")
    print(f"Капвитрати: {econ.capex:,.0f} грн")
    print(f"Економія за 1-й рік: {econ.first_year_savings:,.0f} грн")
    print(f"Простий строк окупності: {econ.simple_payback_years:.1f} р.")
    if econ.discounted_payback_years is not None:
        print(f"Дисконтований строк окупності: {econ.discounted_payback_years:.1f} р.")
    print(f"NPV: {econ.npv:,.0f} грн, LCOE: {econ.lcoe:.2f} грн/кВт·год")
    print(f"Графіки та таблиці збережено в {out_dir}/")
    return {"balance": balance, "economics": econ}


def main() -> None:
    parser = argparse.ArgumentParser(description="Симулятор сонячної електростанції")
    parser.add_argument("--source", choices=["pvgis", "clearsky"], default="pvgis",
                        help="джерело метеоданих (clearsky працює без інтернету)")
    parser.add_argument("--out", type=Path, default=Path("output"), help="тека для результатів")
    args = parser.parse_args()
    run(args.source, args.out)


if __name__ == "__main__":
    main()
