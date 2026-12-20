
import pandas as pd

from sklearn.model_selection import GroupShuffleSplit
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

# Load cleaned dataset
df = pd.read_csv("dataset/cleaned_supply_chain_data.csv")

# Target variable
y = df["Days for shipping (real)"]

# Use Order ID only for grouping
groups = df["Order Id"]

# Experiment 1: Use all selected features
X_all = df.drop(
    ["Days for shipping (real)", "Order Id"],
    axis=1
)


# Experiment 2: Remove scheduled shipping days
X_without_schedule = X_all.drop(
    "Days for shipment (scheduled)",
    axis=1
)

# Split both experiments using the same order-based split
splitter = GroupShuffleSplit(
    n_splits=1,
    test_size=0.2,
    random_state=42
)

train_indices, test_indices = next(
    splitter.split(X_all, y, groups=groups)
)

X1_train = X_all.iloc[train_indices]
X1_test = X_all.iloc[test_indices]

X2_train = X_without_schedule.iloc[train_indices]
X2_test = X_without_schedule.iloc[test_indices]

y_train = y.iloc[train_indices]
y_test = y.iloc[test_indices]

def evaluate_model(X_train, X_test, y_train, y_test, experiment_name):

    categorical_features = X_train.select_dtypes(
        include=["str", "object"]
    ).columns.tolist()

    numerical_features = X_train.select_dtypes(
        exclude=["str", "object"]
    ).columns.tolist()

    preprocessor = ColumnTransformer(
        transformers=[
            ("categorical", OneHotEncoder(handle_unknown="ignore"),
             categorical_features),
            ("numerical", "passthrough", numerical_features)
        ]
    )

    pipeline = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            ("model", RandomForestRegressor(
                n_estimators=100,
                random_state=42,
                n_jobs=-1
            ))
        ]
    )

    print("\nTraining:", experiment_name)

    pipeline.fit(X_train, y_train)

    predictions = pipeline.predict(X_test)

    mae = mean_absolute_error(y_test, predictions)
    rmse = mean_squared_error(y_test, predictions) ** 0.5
    r2 = r2_score(y_test, predictions)

    print("MAE:", round(mae, 3))
    print("RMSE:", round(rmse, 3))
    print("R2 Score:", round(r2, 3))


print("Feature Experiment Results")
print("--------------------------")

evaluate_model(
    X1_train, X1_test, y_train, y_test,
    "With Scheduled Shipping Days"
)

evaluate_model(
    X2_train, X2_test, y_train, y_test,
    "Without Scheduled Shipping Days"
)
