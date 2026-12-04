#include "monte_carlo.hpp"

#include <algorithm> // For std::sort, std::min, std::max
#include <cmath>     // For std::exp, std::sqrt
#include <random>    // For random number generator and normal distribution
#include <thread>    // For running simulations on multiple CPU cores
#include <vector>    // For std::vector (dynamic arrays)

namespace simulation {

// Box to hold one thread's results so threads don't clash with each other
struct ThreadResult {
    std::vector<double> final_prices;
    std::vector<std::vector<double>> sample_paths;
};

// Helper function that each CPU thread runs independently
static void simulate_batch(
    SimulationConfig config,
    int thread_id,
    int num_paths_to_run,
    int num_samples_to_save,
    double drift_term,
    double vol_term,
    ThreadResult* output
) {
    // Each thread gets its own random generator with a different starting seed
    std::mt19937_64 rng(1337 + thread_id * 9999);
    std::normal_distribution<double> bell_curve(0.0, 1.0); // Mean = 0, StdDev = 1

    output->final_prices.reserve(num_paths_to_run);

    // Outer loop: simulate each future path
    for (int i = 0; i < num_paths_to_run; ++i) {
        bool save_this_path = (i < num_samples_to_save);

        std::vector<double> path_history;
        if (save_this_path) {
            path_history.reserve(config.time_steps + 1);
            path_history.push_back(config.initial_price); // Day 0
        }

        double price = config.initial_price;

        // Inner loop: step through each trading day (Day 1 to 252)
        for (int day = 0; day < config.time_steps; ++day) {
            double random_shock = bell_curve(rng);

            // Ito's Lemma formula: update price to the next day
            price = price * std::exp(drift_term + vol_term * random_shock);

            if (save_this_path) {
                path_history.push_back(price);
            }
        }

        // Save the final price at the end of the year
        output->final_prices.push_back(price);

        // Save the full path if it is one of our sample chart lines
        if (save_this_path) {
            output->sample_paths.push_back(path_history);
        }
    }
}

// Calculates average loss in the worst tail_pct of sorted final prices
static double average_tail_loss(const std::vector<double>& sorted_prices, double initial_price, double tail_pct) {
    int tail_count = std::max(1, int(sorted_prices.size() * tail_pct));
    double loss_sum = 0.0;
    for (int i = 0; i < tail_count; ++i) {
        loss_sum += std::max(0.0, initial_price - sorted_prices[i]);
    }
    return loss_sum / tail_count;
}

// Constructor: saves the simulation settings
MonteCarloSimulator::MonteCarloSimulator(const SimulationConfig& config)
    : config_(config) {}

// Runs the multi-threaded Monte Carlo simulation and returns summary stats
SimulationResult MonteCarloSimulator::run() const {
    SimulationResult result;
    result.initial_price = config_.initial_price;

    // Safety check for invalid inputs
    if (config_.num_paths <= 0 || config_.time_steps <= 0) {
        return result;
    }

    // 1. Pre-calculate constants from Ito's Lemma once before the loops
    double drift_term = (config_.drift - 0.5 * config_.volatility * config_.volatility) * config_.dt;
    double vol_term = config_.volatility * std::sqrt(config_.dt);

    // 2. Decide how many CPU threads to use
    int num_threads = std::thread::hardware_concurrency();
    if (num_threads <= 0) {
        num_threads = 4; // Fallback if CPU count cannot be detected
    }
    if (num_threads > config_.num_paths) {
        num_threads = config_.num_paths;
    }

    int total_paths = config_.num_paths;
    int paths_per_thread = total_paths / num_threads;
    int remaining_samples = std::min(config_.num_sample_paths, total_paths);

    // Create one result box per thread
    std::vector<ThreadResult> thread_results(num_threads);
    std::vector<std::thread> threads;

    // 3. Launch all worker threads
    int paths_assigned = 0;
    for (int t = 0; t < num_threads; ++t) {
        // Last thread picks up any leftover paths if total_paths isn't evenly divisible
        int count = (t == num_threads - 1)
                        ? (total_paths - paths_assigned)
                        : paths_per_thread;

        int samples_for_thread = std::min(remaining_samples, count);
        remaining_samples -= samples_for_thread;
        paths_assigned += count;

        threads.push_back(std::thread(
            simulate_batch,
            config_,
            t,
            count,
            samples_for_thread,
            drift_term,
            vol_term,
            &thread_results[t]
        ));
    }

    // Wait for every thread to finish
    for (int t = 0; t < num_threads; ++t) {
        threads[t].join();
    }

    // 4. Combine results from all threads into one final list
    result.final_prices.reserve(total_paths);
    for (int t = 0; t < num_threads; ++t) {
        for (double price : thread_results[t].final_prices) {
            result.final_prices.push_back(price);
        }
        for (const auto& path : thread_results[t].sample_paths) {
            result.sample_paths.push_back(path);
        }
    }

    // 5. Calculate summary statistics and risk metrics
    int n = result.final_prices.size();

    // Mean (average final price)
    double sum = 0.0;
    for (double price : result.final_prices) {
        sum += price;
    }
    result.mean_final_price = sum / n;

    // Standard deviation (spread of final prices)
    double variance_sum = 0.0;
    for (double price : result.final_prices) {
        double diff = price - result.mean_final_price;
        variance_sum += diff * diff;
    }
    result.std_dev_final_price = std::sqrt(variance_sum / n);

    // Sort prices from lowest to highest to pick percentiles
    std::sort(result.final_prices.begin(), result.final_prices.end());

    result.min_final_price = result.final_prices.front();
    result.max_final_price = result.final_prices.back();

    // Percentiles (5th, 25th, 50th/Median, 75th, 95th)
    result.percentile_5       = result.final_prices[int(n * 0.05)];
    result.percentile_25      = result.final_prices[int(n * 0.25)];
    result.median_final_price = result.final_prices[int(n * 0.50)];
    result.percentile_75      = result.final_prices[int(n * 0.75)];
    result.percentile_95      = result.final_prices[int(n * 0.95)];

    // Value at Risk (VaR): max expected loss at 95% and 99% confidence
    result.var_95 = std::max(0.0, config_.initial_price - result.percentile_5);

    double percentile_1 = result.final_prices[int(n * 0.01)];
    result.var_99 = std::max(0.0, config_.initial_price - percentile_1);

    // Expected Shortfall (CVaR): average loss in the worst 5% and 1% crashes
    result.expected_shortfall_95 = average_tail_loss(result.final_prices, config_.initial_price, 0.05);
    result.expected_shortfall_99 = average_tail_loss(result.final_prices, config_.initial_price, 0.01);

    return result;
}

} // namespace simulation
