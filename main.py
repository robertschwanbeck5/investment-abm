from model import Economy


def main(steps: int = 100, seed: int = 42) -> None:
    economy = Economy(seed=seed)
    for _ in range(steps):
        economy.step()
    results = economy.datacollector.get_model_vars_dataframe()
    print(results.tail())
    print(f"{len(economy.trades)} trades over {steps} steps")


if __name__ == "__main__":
    main()
