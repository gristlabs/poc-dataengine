import os
import time
from common import start
from common.common import clear_times, print_times
from make import get_new, get_old, load_new, load_old

print("### Recalculate 10k rows with a previous formula")

count = 20_000
def parent_test(en):
  en.apply([
      ['AddTable', 'Orders', []],
      ['AddColumn', 'Orders', 'Value', {'type': 'Int' }],
      ['AddColumn', 'Orders', 'Previous', {'type': 'Ref:Orders', 'formula': 'Orders.lookupOne(id=($id + 1))', 'isFormula': True}],
      ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Value + ($Previous.Total if $Previous.id else 0)', 'isFormula': True}],
    ])
  actions = ['BulkAddRecord', 'Orders', [None] * count, {'Value': [1] * count}]
  en.apply(actions)
  clear_times()
  print('Triggering cascade')
  elapsed = start()
  en.apply(['UpdateRecord', 'Orders', count, {'Value': 100}])
  return elapsed()
  
os.unlink("a.db") if os.path.exists("a.db") else None
new = parent_test(get_new("a.db"))
print(f"New, Time: {new:.3f}s")
print_times()
