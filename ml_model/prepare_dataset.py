
import pandas as pd

# Load the original dataset
file_path = "dataset/DataCoSupplyChainDataset.csv"

df = pd.read_csv(file_path, encoding="latin1")

# Convert order date into datetime format
df["order date (DateOrders)"] = pd.to_datetime(
    df["order date (DateOrders)"],
    errors="coerce"
)

# Select useful input features
features = [
    "Days for shipment (scheduled)",
    "Shipping Mode",
    "Market",
    "Order Region",
    "Category Name",
    "Customer Segment",
    "Order Item Quantity",
    "Product Price"
]

# Create date-based features
df["Order Month"] = df["order date (DateOrders)"].dt.month
df["Order Day"] = df["order date (DateOrders)"].dt.dayofweek

features.extend(["Order Month", "Order Day"])

# Select the target variable
target = "Days for shipping (real)"

# Create the cleaned dataset
clean_df = df[features + [target, "Order Id"]].copy()

# Remove rows with missing values
clean_df = clean_df.dropna()

# Save the cleaned dataset
output_path = "dataset/cleaned_supply_chain_data.csv"

clean_df.to_csv(output_path, index=False)

print("Dataset preparation completed!")
print("Original records:", len(df))
print("Cleaned records:", len(clean_df))
print("Selected columns:", clean_df.columns.tolist())
print("Saved to:", output_path)
