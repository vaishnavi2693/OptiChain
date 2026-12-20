import pandas as pd

file_path = "dataset/DataCoSupplyChainDataset.csv"

df = pd.read_csv(file_path, encoding="latin1")

print("Dataset loaded successfully!")

print("\nDataset Shape:")
print(df.shape)

print("\nColumn Names:")
print(df.columns.tolist())

print("\nFirst 5 Records:")
print(df.head())

print("\nMissing Values:")
print(df.isnull().sum().sort_values(ascending=False).head(20))

print("\nDuplicate Records:")
print(df.duplicated().sum())

print("\nShipping Mode Distribution:")
print(df["Shipping Mode"].value_counts())

print("\nActual Shipping Days Distribution:")
print(df["Days for shipping (real)"].value_counts().sort_index())