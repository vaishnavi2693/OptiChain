
import pandas as pd

# Original DataCo dataset
input_file = "dataset/DataCoSupplyChainDataset.csv"

# Output file for monthly demand
output_file = "dataset/monthly_demand_data.csv"

print("Reading historical supply chain data...")

df = pd.read_csv(
    input_file,
    encoding="latin1",
    usecols=[
        "order date (DateOrders)",
        "Category Name",
        "Order Item Quantity"
    ]
)

# Convert order dates
df["order_date"] = pd.to_datetime(
    df["order date (DateOrders)"],
    errors="coerce"
)

# Clean required fields
df["quantity"] = pd.to_numeric(
    df["Order Item Quantity"],
    errors="coerce"
)

df = df.dropna(
    subset=["order_date", "Category Name", "quantity"]
)

# Create monthly date
df["month"] = (
    df["order_date"]
    .dt.to_period("M")
    .dt.to_timestamp()
)

# Group demand by month and product category
monthly = (
    df.groupby(["month", "Category Name"])["quantity"]
    .sum()
    .reset_index()
)

# Rename columns
monthly.columns = [
    "month",
    "category",
    "demand"
]

# Create a complete monthly sequence for every category
all_months = pd.date_range(
    start=monthly["month"].min(),
    end=monthly["month"].max(),
    freq="MS"
)

all_categories = monthly["category"].unique()

full_index = pd.MultiIndex.from_product(
    [all_months, all_categories],
    names=["month", "category"]
)

monthly = (
    monthly.set_index(["month", "category"])
    .reindex(full_index, fill_value=0)
    .reset_index()
)

# Save prepared dataset
monthly.to_csv(output_file, index=False)

print("\nMonthly demand dataset created successfully.")
print("Total records:", len(monthly))
print("Product categories:", monthly["category"].nunique())
print("Date range:", monthly["month"].min(), "to", monthly["month"].max())

print("\nSample records:")
print(monthly.head(10).to_string(index=False))

print("\nSaved to:", output_file)
