"""Run the economy once without the dashboard and print the collected data."""

from __future__ import annotations

from model import Economy


def main(k: float = 0.5, seed: int = 42) -> None:
    """Run the economy and print the start, before and after the shock, and the end.

    Args:
        k: Share of each investment the investee spends back on the investor.
        seed: Random seed.
    """
    economy = Economy(k=k, seed=seed)
    economy.run_model()
    data = economy.datacollector.get_model_vars_dataframe()
    shock_step = economy.invest_steps + 1
    print(data.iloc[[0, shock_step - 1, shock_step, -1]].to_string())


if __name__ == "__main__":
    main()
