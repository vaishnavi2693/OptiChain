
import pandas as pd
import joblib

from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

# Load cleaned dataset
df = pd.read_csv("dataset/cleaned_supply_chain_data.csv")

# Separate input features, target and order ID
y = df["Days for shipping (real)"]

groups = df["Order Id"]

X = df.drop(
    ["Days for shipping (real)", "Order Id"],
    axis=1
)

# Use the same order-based test split as training
splitter = GroupShuffleSplit(
    n_splits=1,
    test_size=0.2,
    random_state=42
)

train_indices, test_indices = next(
    splitter.split(X, y, groups=groups)
)

X_train = X.iloc[train_indices]
X_test = X.iloc[test_indices]

y_train = y.iloc[train_indices]
y_test = y.iloc[test_indices]

# Load trained model
model = joblib.load("ml_model/delivery_time_model.pkl")

# Generate predictions
predictions = model.predict(X_test)

# Overall evaluation
print("Overall Model Performance")
print("--------------------------")
print("MAE:", round(mean_absolute_error(y_test, predictions), 3))
print("RMSE:", round(mean_squared_error(y_test, predictions) ** 0.5, 3))
print("R2 Score:", round(r2_score(y_test, predictions), 3))

# Evaluate predictions by shipping mode
results = pd.DataFrame({
    "Shipping Mode": X_test["Shipping Mode"].values,
    "Actual Days": y_test.values,
    "Predicted Days": predictions
})

print("\nPerformance by Shipping Mode")
print("----------------------------")

for mode, group in results.groupby("Shipping Mode"):
    mae = mean_absolute_error(
        group["Actual Days"],
        group["Predicted Days"]
    )

    print(mode, "MAE:", round(mae, 3))

# Display sample predictions
print("\nSample Predictions")
print("------------------")

print(results.head(10).round(2).to_string(index=False))

print("\nActual Shipping Days by Shipping Mode")
print("--------------------------------------")

print(
    df.groupby("Shipping Mode")["Days for shipping (real)"]
    .value_counts()
    .sort_index()
)
