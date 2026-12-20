
import pandas as pd
import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error

# Load prepared monthly demand data
df = pd.read_csv("dataset/monthly_demand_data.csv")

df["month"] = pd.to_datetime(df["month"])
df["category"] = df["category"].astype(str).str.strip()

results = []

# Evaluate each product category
for category, group in df.groupby("category"):

    group = group.sort_values("month").reset_index(drop=True)

    # Test the final 6 months
    test_start = len(group) - 6

    if test_start < 12:
        continue

    actual = group["demand"].iloc[test_start:].values

    previous_month = (
        group["demand"].shift(1).iloc[test_start:].values
    )

    previous_year = (
        group["demand"].shift(12).iloc[test_start:].values
    )

    moving_average = (
        group["demand"]
        .shift(1)
        .rolling(window=3)
        .mean()
        .iloc[test_start:]
        .values
    )

    methods = {
        "Previous Month": previous_month,
        "Previous Year": previous_year,
        "3-Month Moving Average": moving_average
    }

    active_months = int((group["demand"] > 0).sum())

    for method, predictions in methods.items():

        mae = mean_absolute_error(actual, predictions)

        rmse = np.sqrt(
            mean_squared_error(actual, predictions)
        )

        results.append({
            "category": category,
            "active_months": active_months,
            "method": method,
            "MAE": round(mae, 2),
            "RMSE": round(rmse, 2)
        })


# Create complete evaluation results
results_df = pd.DataFrame(results)

# Save results for all categories
results_df.to_csv(
    "dataset/demand_method_comparison.csv",
    index=False
)

# Select categories with at least 28 active months
regular_results = results_df[
    results_df["active_months"] >= 28
].copy()

# Save regular-demand category results separately
regular_results.to_csv(
    "dataset/demand_method_comparison_regular.csv",
    index=False
)


# Display overall comparison
print("\nALL CATEGORY RESULTS")
print("--------------------")

all_summary = (
    results_df.groupby("method")[["MAE", "RMSE"]]
    .mean()
    .round(2)
)

print(all_summary)


# Display regular-demand comparison
print("\nREGULAR-DEMAND CATEGORY RESULTS")
print("--------------------------------")

regular_summary = (
    regular_results.groupby("method")[["MAE", "RMSE"]]
    .mean()
    .round(2)
)

print(regular_summary)


print("\nCategories evaluated:", results_df["category"].nunique())

print(
    "Regular-demand categories:",
    regular_results["category"].nunique()
)

print("\nEvaluation files saved successfully.")
