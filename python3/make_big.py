# This file generates big3.grist file which is a copy of big.grist file with 1.2 million records added to it.
# and exceeds the memory limit of 2.5GB of the old engine.

from database import migrate, Database
from eng import Engine
import shutil, sqlite3


# Copy the big.grist file to the current directory as big3.grist
shutil.copyfile("big.grist", "big3.grist")

# Load the big3.grist file
conn = sqlite3.connect("big3.grist")
conn.execute("begin")

last_id = 226014
for i in range(226014 + 1, 226014 + 1 + 1_200_000):
  print(f'Adding record {i}') if i % 100_000 == 0 else None
  conn.execute(f'''insert into SalesRecords (
                  Country,
                  manualSort,
                  PreviousOrder,
                  PlanetRadiusMiles,
                  CountryReference,
                  OrderId,
                  UnitsSold,
                  UnitPrice,
                  UnitCost,
                  TotalRevenue,
                  TotalCost,
                  TotalProfit
                ) values (
                  "Finland",
                  ?,
                  ?,
                  3958.8,
                  38,
                  0,
                  0,
                  0,
                  0,
                  0,
                  0,
                  0)
              ''', (i,i-1))
conn.commit()
conn.close()

print('Migrating to the new format')

# Now migrate this file and recalculate using the new engine. This way we would be able
# to load it in tests without migrating it again.
migrate("big3.grist")

print('Calculating using the new engine')
db = Database("big3.grist", False)
db.open() # Ignore closing it for now.
en = Engine(db)
en.apply(['Calculate'])
db.close()
