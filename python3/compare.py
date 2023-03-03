import time
from common import start
from make import get_new, get_old

count = 1_000

def simple_test(en, msg=""):
  en.apply([
      ['AddTable', 'Orders', []],
      ['AddColumn', 'Orders', 'Price', {'type': 'Int' }],
      ['AddColumn', 'Orders', 'Rate', {'type': 'Int', 'formula': '$Price + 1', 'isFormula': True}],
      ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Price * $Rate', 'isFormula': True}],
    ])
  en.apply(['AddRecord', 'Orders', None, {'Price': 0}])
  elapsed = start()
  actions = list(['AddRecord', 'Orders', None, {'Price': i % 100}] for i in range(count))
  en.apply(actions)
  print(f"simple_test for {msg}: {elapsed():.3f}")
  return elapsed()
  
print("Simple test for 1_000 records")
old = simple_test(get_old(), "old")
new = simple_test(get_new(), "new")
print(f'Old is {new / old:.2f} times faster than new one.')

count = 10_000
print("Simple for 10_000 records")
old = simple_test(get_old(), "old for 1000 records")
new = simple_test(get_new(), "new for 1000 records")
print(f'Old is {new / old:.2f} times faster than new one.')

count = 10_000

def ref_test(en, msg=""):
  en.apply([
      ['AddTable', 'Catalog', []],
      ['AddColumn', 'Catalog', 'Price', {'type': 'Int' }],
      ['AddTable', 'Items', []],
      ['AddColumn', 'Items', 'Catalog', {'type': 'Ref:Catalog' }],
      ['AddColumn', 'Items', 'Price', {'type': 'Int', 'formula': '$Catalog.Price', 'isFormula': True}],
    ])
  en.apply(['AddRecord', 'Catalog', None, {'Price': 10}])
  actions = list(['AddRecord', 'Items', None, {'Catalog': 1}] for i in range(count))
  print(f'Adding {len(actions)} records')
  en.apply(actions)

  # Now update the price in the Price table, this should trigger a recalc of the Value column in Items
  elapsed = start()
  print(f'Updating catalog price (that triggers all those records to be recalculated)')
  en.apply(['UpdateRecord', 'Catalog', 1, {'Price': 20}])
  print(f"ref_test for {msg}: {elapsed():.3f}")
  return elapsed()
  
print("Reference test")
old = ref_test(get_old(), "old")
new = ref_test(get_new(), "new")
print(f'Old is {new / old:.2f} times faster than new one.')
