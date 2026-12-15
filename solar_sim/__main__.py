"""Запуск повної симуляції: python -m solar_sim [--source pvgis|climate|clearsky]."""

import argparse
import json
from pathlib import Path

from dataclasses import asdict

import pandas as pd

from . import economics, generation, losses, plots, weather
from .config import SimulationConfig


def run(source: str = "climate", out_dir: Path = Path("output")) -> dict:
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
    monthly = pd.DataFrame(
        {
            "інсоляція на панелі, кВт·год/м²": sim["poa"].groupby(sim.index.month).sum() / 1000,
            "генерація DC, кВт·год": sim["p_dc"].groupby(sim.index.month).sum(),
            "генерація AC, кВт·год": sim["p_ac"].groupby(sim.index.month).sum(),
            "корисна генерація, кВт·год": sim["p_net"].groupby(sim.index.month).sum(),
            "середній ККД модуля, %": sim["efficiency"].groupby(sim.index.month).mean() * 100,
            "середня t модуля вдень, °C": sim["temp_cell"].where(sim["poa"] > 0)
            .groupby(sim.index.month).mean(),
        }
    )
    monthly.index.name = "місяць"
    monthly.round(2).to_csv(out_dir / "monthly.csv")
    loss_kwh.round(1).to_csv(out_dir / "losses.csv")
    econ.cashflow.to_csv(out_dir / "cashflow.csv")
    plots.daily_profiles(sim, out_dir / "daily_profiles.png")
    plots.monthly_energy(sim, out_dir / "monthly_energy.png")
    plots.losses_breakdown(loss_kwh, out_dir / "losses.png")
    plots.payback(econ.cashflow, out_dir / "payback.png")

    summary = {
        "source": source,
        "location": asdict(cfg.location),
        "system": asdict(cfg.system),
        "losses_config": asdict(cfg.losses),
        "economics_config": asdict(cfg.economics),
        "ghi_kwh_m2": round(meteo["ghi"].sum() / 1000, 1),
        "poa_kwh_m2": round(sim["poa"].sum() / 1000, 1),
        "energy_dc_kwh": round(balance["DC"], 1),
        "energy_ac_kwh": round(balance["AC (після інвертора)"], 1),
        "energy_net_kwh": round(balance["Корисна генерація"], 1),
        "specific_yield_kwh_per_kw": round(balance["Корисна генерація"] / cfg.system.pdc0_kw, 1),
        "performance_ratio": round(
            balance["Корисна генерація"] / (sim["poa"].sum() / 1000 * cfg.system.pdc0_kw), 3
        ),
        "capacity_factor": round(balance["Корисна генерація"] / (cfg.system.pdc0_kw * 8760), 4),
        "mean_module_efficiency": round(float(sim["efficiency"].mean()), 4),
        "losses_kwh": {k: round(v, 1) for k, v in loss_kwh.items()},
        "capex_uah": round(econ.capex, 0),
        "first_year_savings_uah": round(econ.first_year_savings, 0),
        "simple_payback_years": round(econ.simple_payback_years, 2),
        "discounted_payback_years": None if econ.discounted_payback_years is None
        else round(econ.discounted_payback_years, 2),
        "npv_uah": round(econ.npv, 0),
        "lcoe_uah_per_kwh": round(econ.lcoe, 3),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))

    print(f"Станція {cfg.system.pdc0_kw} кВт, {cfg.location.name}, дані: {source}")
    print(f"Річна інсоляція (горизонт.): {summary['ghi_kwh_m2']:.0f} кВт·год/м²")
    print(f"Річна інсоляція на панелі: {sim['poa'].sum() / 1000:.0f} кВт·год/м²")
    for name, value in balance.items():
        print(f"  {name}: {value:,.0f} кВт·год")
    print(f"Питомий виробіток: {balance['Корисна генерація'] / cfg.system.pdc0_kw:.0f} кВт·год/кВт")
    print(f"Коефіцієнт продуктивності (PR): {summary['performance_ratio']:.2f}")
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
    parser.add_argument("--source", choices=["pvgis", "climate", "clearsky"],
                        default="climate",
                        help="джерело метеоданих: pvgis (потрібен інтернет), climate "
                             "(кліматичні норми Києва), clearsky (ясне небо)")
    parser.add_argument("--out", type=Path, default=Path("output"), help="тека для результатів")
    args = parser.parse_args()
    run(args.source, args.out)


if __name__ == "__main__":
    main()
