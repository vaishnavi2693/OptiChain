
import pandas as pd

file_path = "dataset/DataCoSupplyChainDataset.csv"

df = pd.read_csv(file_path, encoding="latin1")

print("\nDATASET INFORMATION")
print("------------------------------")
print("Dataset Name: DataCo Supply Chain Dataset")
print("Total Rows:", df.shape[0])
print("Total Columns:", df.shape[1])

print("\nDATA TYPES AND NON-NULL COUNTS:")
df.info()
