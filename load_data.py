from pathlib import Path
import pandas as pd

data_dir = Path("data")

# Finds the files even if they are inside the subfolder under data
dishes_file = next(data_dir.rglob("dishes.csv"))
restaurants_file = next(data_dir.rglob("restaurants.csv"))

dishes = pd.read_csv(dishes_file)
restaurants = pd.read_csv(restaurants_file)

print("Restaurants:", len(restaurants))
print("Dishes:", len(dishes))
print("Closed restaurants:", (~restaurants["is_open"]).sum())
print("Dishes with peanut:", dishes["allergens"].fillna("").str.contains("peanut").sum())