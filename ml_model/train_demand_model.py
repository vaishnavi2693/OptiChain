
import pandas as pd
import numpy as np
import joblib

from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

# Load prepared monthly demand data
df = pd.read_csv("dataset/monthly_demand_data.csv")

df["month"] = pd.to_datetime(df["month"])
df = df.sort_values(["category", "month"]).reset_index(drop=True)

# Create historical demand features
df["lag_1"] = df.groupby("category")["demand"].shift(1)
df["lag_3"] = df.groupby("category")["demand"].shift(3)
df["lag_6"] = df.groupby("category")["demand"].shift(6)
df["lag_12"] = df.groupby("category")["demand"].shift(12)

df["rolling_mean_3"] = (
    df.groupby("category")["demand"]
    .transform(lambda x: x.shift(1).rolling(3).mean())
)

df["rolling_mean_6"] = (
    df.groupby("category")["demand"]
    .transform(lambda x: x.shift(1).rolling(6).mean())
)

# Extract calendar features
df["month_number"] = df["month"].dt.month
df["year"] = df["month"].dt.year

df["month_sin"] = np.sin(2 * np.pi * df["month_number"] / 12)
df["month_cos"] = np.cos(2 * np.pi * df["month_number"] / 12)

# Remove rows without sufficient historical data
df = df.dropna().copy()

# Encode product categories
df = pd.get_dummies(df, columns=["category"], dtype=int)

# Identify feature columns
excluded_columns = ["month", "demand", "month_number"]
feature_columns = [
    column for column in df.columns
    if column not in excluded_columns
]

X = df[feature_columns]
y = df["demand"]

# Use the final six months for testing
test_start = df["month"].max() - pd.DateOffset(months=5)

train_mask = df["month"] < test_start
test_mask = df["month"] >= test_start

X_train = X.loc[train_mask]
X_test = X.loc[test_mask]

y_train = y.loc[train_mask]
y_test = y.loc[test_mask]

# Train Random Forest model
model = RandomForestRegressor(
    n_estimators=300,
    max_depth=12,
    min_samples_split=4,
    random_state=42,
    n_jobs=-1
)

model.fit(X_train, y_train)

# Evaluate model
predictions = model.predict(X_test)
predictions = np.maximum(predictions, 0)

mae = mean_absolute_error(y_test, predictions)
rmse = np.sqrt(mean_squared_error(y_test, predictions))
r2 = r2_score(y_test, predictions)

# Seasonal baseline: demand from the same month one year earlier
baseline_predictions = df.loc[test_mask, "lag_12"]

baseline_mae = mean_absolute_error(y_test, baseline_predictions)

print("\nDEMAND FORECAST MODEL RESULTS")
print("--------------------------------")
print("Training records:", len(X_train))
print("Testing records:", len(X_test))
print("Test period:", df.loc[test_mask, "month"].min(), "to", df.loc[test_mask, "month"].max())

print("\nRandom Forest Performance")
print("MAE:", round(mae, 2))
print("RMSE:", round(rmse, 2))
print("R2 Score:", round(r2, 4))

print("\nSeasonal Baseline Performance")
print("Baseline MAE:", round(baseline_mae, 2))

# Train final model using all available historical records
final_model = RandomForestRegressor(
    n_estimators=300,
    max_depth=12,
    min_samples_split=4,
    random_state=42,
    n_jobs=-1
)

final_model.fit(X, y)

# Save model and feature information
model_data = {
    "model": final_model,
    "feature_columns": feature_columns,
    "mae": mae,
    "rmse": rmse,
    "r2": r2,
    "baseline_mae": baseline_mae
}

joblib.dump(
    model_data,
    "ml_model/demand_forecast_model.pkl"
)

print("\nModel trained and saved successfully.")
print("File: ml_model/demand_forecast_model.pkl")
