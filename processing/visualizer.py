from pathlib import Path
import matplotlib.pyplot as plt


def plot_simulation_dashboard(
    ticker,
    sim_result,                  # Output from C++ Monte Carlo engine
    lstm_predicted_price,        # Tomorrow's price predicted by LSTM
    hist_df=None,                # Historical price DataFrame
    actual_prices=None,          # Real test-set prices for backtest chart
    predicted_prices=None,       # LSTM test-set predictions for backtest chart
    currency="₹",
):
    # Create output folder inside the project root if it doesn't exist
    output_dir = Path(__file__).resolve().parent.parent / "output"
    output_dir.mkdir(exist_ok=True)

    # Create a 2x2 grid of 4 charts
    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(14, 9))

    # =========================================================
    # Chart 1 (Top-Left): Candlestick Chart + VWAP (last 30 days)
    # =========================================================
    if hist_df is not None and not hist_df.empty:
        df = hist_df.tail(30).copy()

        # Loop through each day and draw one candle (wick + body)
        for i in range(len(df)):
            open_p = float(df["Open"].iloc[i])
            high_p = float(df["High"].iloc[i])
            low_p = float(df["Low"].iloc[i])
            close_p = float(df["Close"].iloc[i])

            color = "green" if close_p >= open_p else "red"

            # Draw the thin high-low wick line
            ax1.plot([i, i], [low_p, high_p], color=color, linewidth=1.2)

            # Draw the open-close body bar
            body_height = abs(close_p - open_p)
            body_bottom = min(open_p, close_p)
            ax1.bar(i, body_height, bottom=body_bottom, color=color, width=0.6)

        # Approximate VWAP if not already in the DataFrame
        if "VWAP" not in df.columns:
            df["VWAP"] = (df["High"] + df["Low"] + df["Close"]) / 3.0

        # Overlay VWAP line
        ax1.plot(range(len(df)), df["VWAP"].values, color="blue", linewidth=1.5, label="VWAP")
        ax1.legend(loc="upper left")

        ax1.set_title(f"{ticker} - Candlesticks (Last 30 Days)")
        ax1.set_xlabel("Days")
        ax1.set_ylabel(f"Price ({currency})")
    else:
        ax1.text(0.5, 0.5, "No Historical Data", ha="center", va="center")

    # =========================================================
    # Chart 2 (Top-Right): LSTM Actual vs. Predicted Prices
    # =========================================================
    if actual_prices is not None and predicted_prices is not None:
        ax2.plot(actual_prices, color="black", linewidth=1.8, label="Actual Price")
        ax2.plot(predicted_prices, color="orange", linestyle="--", linewidth=1.8, label="LSTM Predicted")
        ax2.set_title(f"{ticker} - LSTM Forecast vs Actual")
        ax2.set_xlabel("Test Days")
        ax2.set_ylabel(f"Price ({currency})")
        ax2.legend(loc="upper left")
    else:
        ax2.text(0.5, 0.5, "No LSTM Test Data", ha="center", va="center")

    # =========================================================
    # Chart 3 (Bottom-Left): Monte Carlo Simulation (1 Year)
    # =========================================================
    # Draw the 50 simulated future paths with low opacity
    for path in sim_result.sample_paths:
        ax3.plot(path, color="blue", alpha=0.15)

    # Mark today's starting price
    ax3.axhline(
        sim_result.initial_price,
        color="black",
        linestyle="--",
        label=f"Today: {currency}{sim_result.initial_price:.2f}",
    )

    # Mark tomorrow's LSTM forecast as a red dot on Day 1
    if lstm_predicted_price is not None:
        ax3.plot(
            1,
            lstm_predicted_price,
            "ro",
            markersize=8,
            label=f"LSTM Day-1: {currency}{lstm_predicted_price:.2f}",
        )

    ax3.set_title(f"{ticker} - Monte Carlo 1-Year Simulation")
    ax3.set_xlabel("Trading Days Ahead")
    ax3.set_ylabel(f"Price ({currency})")
    ax3.legend(loc="upper left")

    # =========================================================
    # Chart 4 (Bottom-Right): Final Price Distribution + 95% VaR
    # =========================================================
    # Histogram of all 100,000 simulated prices at Day 252
    ax4.hist(sim_result.final_prices, bins=50, color="skyblue", edgecolor="white")

    # Red line showing the worst 5% cutoff (95% Value at Risk boundary)
    ax4.axvline(
        sim_result.percentile_5,
        color="red",
        linestyle="--",
        linewidth=1.8,
        label=f"95% VaR Cutoff: {currency}{sim_result.percentile_5:.2f}",
    )

    ax4.set_title(f"{ticker} - Final Price Distribution (Risk)")
    ax4.set_xlabel(f"Final Price ({currency})")
    ax4.set_ylabel("Number of Paths")
    ax4.legend(loc="upper right")

    # Save chart image and close figure to free memory
    plt.tight_layout()
    chart_file = str(output_dir / f"{ticker}_dashboard.png")
    plt.savefig(chart_file, dpi=150)
    plt.close()

    # Print key numbers cleanly in the terminal
    print(f"\n--- {ticker} Forecast Summary ---")
    print(f"Current Price:       {currency}{sim_result.initial_price:.2f}")
    if lstm_predicted_price is not None:
        print(f"LSTM Day-1 Forecast: {currency}{lstm_predicted_price:.2f}")
    print(f"1-Yr Monte Carlo:    {currency}{sim_result.mean_final_price:.2f}")
    print(f"95% Value at Risk:   {currency}{sim_result.var_95:.2f}")
    print(f"Dashboard saved to:  {chart_file}\n")

    return chart_file
