
import pandas as pd
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.db_config import get_db_connection

# Read the cleaned DataCo dataset
df = pd.read_csv("dataset/cleaned_supply_chain_data.csv")

# Select the columns required by the historical table
df = df[[
    "Order Id",
    "Shipping Mode",
    "Days for shipment (scheduled)",
    "Market",
    "Order Region",
    "Category Name",
    "Customer Segment",
    "Order Item Quantity",
    "Product Price",
    "Order Month",
    "Order Day",
    "Days for shipping (real)"
]]

# Replace missing values with None for MySQL
df = df.astype(object).where(pd.notna(df), None)

connection = get_db_connection()
cursor = connection.cursor()

query = """
INSERT INTO dataco_historical_records (
    order_id,
    shipping_mode,
    scheduled_days,
    market,
    order_region,
    category_name,
    customer_segment,
    order_item_quantity,
    product_price,
    order_month,
    order_day,
    actual_shipping_days
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

records = list(df.itertuples(index=False, name=None))

try:
    cursor.executemany(query, records)
    connection.commit()
    print(f"Successfully imported {cursor.rowcount} records.")

except Exception as e:
    connection.rollback()
    print("Import failed:", e)

finally:
    cursor.close()
    connection.close()
