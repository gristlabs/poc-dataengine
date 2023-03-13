# Please generate big3.grist file using make_big.py before running this script.

from common import start
from make import load_new
import os, psutil

# Loading big3.grist takes around 2.7GB of memory to calculate in the old engine
elapsed = start()
en = load_new("big3.grist", calculate = False)
# en.apply(['Calculate']) # This is not needed in the new engine, as it is calculated already.
print(f"Calculated in, Time: {elapsed():.3f}s")
calc_time = elapsed()

# Show current used memory in MB
def mem():
  process = psutil.Process(os.getpid())
  return process.memory_info().rss / 1024 / 1024

print(mem())

# Now make some changes to the records
elapsed = start()
ids = [i + 1 for i in range(1000)]
en.apply(['BulkUpdateRecord', 'SalesRecords', ids, {'Country': ['Finland'] * 1000 } ])
print(f"Updated 1000 rows in, Time: {elapsed():.3f}s")
calc_time = elapsed()

print(mem())
