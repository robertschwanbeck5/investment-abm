"""Run the economy once without the dashboard and print the collected data."""

from __future__ import annotations

from model import Economy


def main(k: float = 0.5, commitment_valuation: str = "recurring", seed: int = 42) -> None:
    """Run the economy and print the start, the end of investment, and the shock.

    Args:
        k: Share of the investee's spending that buys the investor's products.
        commitment_valuation: ``"recurring"`` or ``"contracted"``; see ``Economy``.
        seed: Random seed.
    """
    economy = Economy(k=k, commitment_valuation=commitment_valuation, seed=seed)
    economy.run_model()
    data = economy.datacollector.get_model_vars_dataframe()
    print(data.iloc[[0, -2, -1]].to_string())


if __name__ == "__main__":
    main()
