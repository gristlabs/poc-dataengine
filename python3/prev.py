import os
import time
from common import start
from common.common import clear_times, print_times
from make import get_new, get_old, load_new, load_old

print("### Recalculate 10k rows with a previous formula")

count = 5_000
def parent_test(en):
  en.apply([
      ['AddTable', 'Orders', []],
      ['AddColumn', 'Orders', 'Value', {'type': 'Int' }],
      ['AddColumn', 'Orders', 'Previous', {'type': 'Ref:Orders', 'formula': 'Orders.lookupOne(id=($id - 1))', 'isFormula': True}],
      ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Value + ($Previous.Total if $id > 1 else 0)', 'isFormula': True}],
    ])
  actions = ['BulkAddRecord', 'Orders', [None] * count, {'Value': [1] * count}]
  en.apply(actions)
  clear_times()
  print('Triggering cascade')
  elapsed = start()
  # Now update the first one
  en.apply(['UpdateRecord', 'Orders', 1, {'Value': 100}])

  return elapsed()
  
# old = parent_test(get_old())
# print(f"Old, Time: {old:.3f}s")
os.unlink("a.db") if os.path.exists("a.db") else None
new = parent_test(get_new("a.db"))
print(f"New, Time: {new:.3f}s")

print_times()

# print(f'Old is {new / old:.2f} times faster than new one.')
