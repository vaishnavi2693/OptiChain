
import pandas as pd
import joblib

from sklearn.model_selection import GroupShuffleSplit
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestRegressor, ExtraTreesRegressor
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

print("\nMODEL INPUT FEATURES:")
print(X.columns.tolist())
print("\nTOTAL FEATURES:", len(X.columns))


# Identify categorical and numerical columns
categorical_features = [
    col for col in X.columns
    if (
        pd.api.types.is_object_dtype(X[col])
        or isinstance(X[col].dtype, pd.CategoricalDtype)
        or pd.api.types.is_string_dtype(X[col])
    )
]

numerical_features = [
    col for col in X.columns
    if col not in categorical_features
]


# Create preprocessing pipeline
def create_preprocessor():
    return ColumnTransformer(
        transformers=[
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                categorical_features
            ),
            (
                "numerical",
                "passthrough",
                numerical_features
            )
        ]
    )


# Split dataset using the same groups for both models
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


# Define models
models = {
    "Random Forest": RandomForestRegressor(
        n_estimators=100,
        random_state=42,
        n_jobs=-1
    ),

    "Extra Trees": ExtraTreesRegressor(
        n_estimators=100,
        random_state=42,
        n_jobs=-1
    )
}


# Store evaluation results
results = {}
trained_pipelines = {}


# Train and evaluate both models
for model_name, model in models.items():

    print(f"\nTraining the {model_name} model...")

    pipeline = Pipeline(
        steps=[
            ("preprocessor", create_preprocessor()),
            ("model", model)
        ]
    )

    pipeline.fit(X_train, y_train)

    predictions = pipeline.predict(X_test)

    mae = mean_absolute_error(y_test, predictions)
    rmse = mean_squared_error(y_test, predictions) ** 0.5
    r2 = r2_score(y_test, predictions)

    results[model_name] = {
        "MAE": round(mae, 3),
        "RMSE": round(rmse, 3),
        "R2 Score": round(r2, 3)
    }

    trained_pipelines[model_name] = pipeline


# Display model comparison
comparison = pd.DataFrame(results).T

print("\nMACHINE LEARNING MODEL COMPARISON")
print("--------------------------------")
print(comparison.to_string())


# Select Random Forest for OptiChain
selected_model = trained_pipelines["Random Forest"]

rf_results = results["Random Forest"]

print("\nRANDOM FOREST MODEL EVALUATION")
print("------------------------------")
print("Mean Absolute Error:", rf_results["MAE"])
print("Root Mean Squared Error:", rf_results["RMSE"])
print("R2 Score:", rf_results["R2 Score"])


# Save Random Forest model
joblib.dump(
    selected_model,
    "ml_model/delivery_time_model.pkl"
)

print("\nRandom Forest model saved successfully!")
