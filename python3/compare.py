import time
from common import start
from make import get_new, get_old, load_new, load_old

print("### Adding records with 2 formulas with identity relation test 1k rows")

count = 1_000

def simple_test(en):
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
  return elapsed()

count = 1_000
old_time = simple_test(get_old())
print(f"Old, Time: {old_time:.3f}s")
new_time = simple_test(get_new())
print(f"New, Time: {new_time:.3f}s")

print(f'Old is {new_time / old_time:.2f} times faster than new one.')

################################################################################

print("### Adding records with 2 formulas with identity relation test 10k rows")

count = 10_000
old_time = simple_test(get_old())
print(f"Old, Time: {old_time:.3f}s")

new_time = simple_test(get_new())
print(f"New, Time: {new_time:.3f}s")
print(f'Old is {new_time / old_time:.2f} times faster than new one.')

################################################################################

print("### Adding records with 2 formulas with identity relation test 30k rows")

count = 30_000
old_time = simple_test(get_old())
print(f"Old, Time: {old_time:.3f}s")

new_time = simple_test(get_new())
print(f"New, Time: {new_time:.3f}s")
print(f'Old is {new_time / old_time:.2f} times faster than new one.')

################################################################################

print("### Triggering update of 10k records by updating a single referenced record")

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
  en.apply(actions)

  # Now update the price in the Price table, this should trigger a recalc of the Value column in Items
  elapsed = start()
  en.apply(['UpdateRecord', 'Catalog', 1, {'Price': 20}])
  print(f"ref_test for {msg}: {elapsed():.3f}")
  return elapsed()
  
old = ref_test(get_old(), "old")
new = ref_test(get_new(), "new")
print(f'Old is {new / old:.2f} times faster than new one.')

################################################################################

print("### Recalculate all formulas in a big file")

# Recalculate a big Grist File.
old = load_old("big.grist", calculate = False)
new = load_new("big.grist", calculate = False)

elapsed = start()
old.apply(['Calculate'])
print(f"Old, Time: {elapsed():.3f}s")
old_time = elapsed()

elapsed = start()
new.apply(['Calculate'])
print(f"New, Time: {elapsed():.3f}s")

print(f'Old is {elapsed() / old_time:.2f} times faster than new one.')

################################################################################
# Now trigger some recalculations and see how fast they are. Changing Earth Radius will
# trigger a recalculation of 90k rows.

print("### Recalculation test of 90k rows connected to Earth Radius")

elapsed = start()
old.apply(['UpdateRecord', 'Planets', 1, {'RadiusMiles': 6371}])
old_time = elapsed()
print(f"Old, Time: {old_time:.3f}s")

elapsed = start()
new.apply(['UpdateRecord', 'Planets', 1, {'RadiusMiles': 6371}])
new_time = elapsed()
print(f"New, Time: {new_time:.3f}s")
print(f'Old is {new_time / old_time:.2f} times faster than new one.')

################################################################################
# Now update sales orders, and change country to Finland. It will trigger some lookups and reference fields.

print("### Changing 50k country fields to Finland one by one")

def finland_test(en):
  elapsed = start()
  for i in range(1, 50_000):
    en.apply(['UpdateRecord', 'SalesRecords', i, {'Country': 'Finland'}])
  return elapsed()


old_time = finland_test(old)
print(f"Old, Time: {old_time:.3f}s")
# For the new one, we will run everything in a transaction.
new.db.begin()
elapsed = start()
finland_test(new)
new.db.commit()
new_time = elapsed()
print(f"New, Time: {new_time:.3f}s")

print(f'Old is {new_time / old_time:.2f} times faster than new one.')


print('Finished')
