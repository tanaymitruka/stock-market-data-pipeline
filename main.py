import sys
import logging
from pathlib import Path

# Ensure project root is always in path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from ingestion.data_fetcher import MarketDataFetcher
from processing.lstm_model import StockLSTM, prep_stock_data, train_model, predict_next_price, evaluate_model
from processing.visualizer import plot_simulation_dashboard
import simulation_engine as se  #type: ignore

# Ensure logs directory exists
log_dir = BASE_DIR / "logs"
log_dir.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_dir / "data_ingestion.log"),
        logging.StreamHandler(),
    ],
)


def main():
    # 1. Fetch historical data and save to database
    fetcher = MarketDataFetcher()
    fetcher.run_historical()

    # 2. Train LSTM model on 1 year of history for our first stock
    ticker = fetcher.tickers[0]
    df = fetcher.historical_data(ticker, period="1y")

    X_train, y_train, X_test, y_test, (c_min, c_max) = prep_stock_data(df)
    model = StockLSTM()
    model = train_model(model, X_train, y_train, X_test, y_test, epochs=20)
    lstm_price = predict_next_price(model, X_test[-1].numpy(), c_min, c_max)
    actual_prices, predicted_prices = evaluate_model(model, X_test, y_test, c_min, c_max)

    # 3. Run C++ Monte Carlo simulation (100,000 paths)
    current_price = float(df["Close"].iloc[-1])
    sim_config = se.SimulationConfig(initial_price=current_price)
    sim = se.MonteCarloSimulator(sim_config)
    sim_result = sim.run()

    # 4. Generate the 4-panel visual dashboard in output/
    plot_simulation_dashboard(
        ticker,
        sim_result,
        lstm_price,
        hist_df=df,
        actual_prices=actual_prices,
        predicted_prices=predicted_prices,
    )

    # 5. Start the live market feed
    fetcher.run_live_feed()


if __name__ == "__main__":
    main()