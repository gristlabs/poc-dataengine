import time
from common import start
from make import get_new, get_old, load_new, load_old

print("### Adding records with 2 formulas with identity relation test 1k rows")

count = 1_000

def run(old_test, new_test):
  old = old_test()
  print(f"Old, Time: {old:.3f}s")
  new = new_test()
  print(f"New Time: {new:.3f}s")
  print(f'Old is {new / old:.2f} times faster than new one.')


def simple_test(en):
  en.apply([
    ['AddTable', 'Table1', []],
    ['AddColumn', 'Table1', 'A', {'type': 'Int' }],
    ['AddColumn', 'Table1', 'B', {'type': 'Int', 'formula': '$A + 1', 'isFormula': True}],
    ['AddColumn', 'Table1', 'C', {'type': 'Int', 'formula': '$A + $B', 'isFormula': True}],
  ])
  en.apply(['AddRecord', 'Table1', None, {'A': 0}])
  elapsed = start()
  actions = list(['AddRecord', 'Table1', None, {'A': i % 100}] for i in range(count))
  en.apply(actions)
  return elapsed()

count = 1_000
run(lambda: simple_test(get_old()), lambda: simple_test(get_new()))

################################################################################

print("### Adding records with 2 formulas with identity relation test 10k rows")

count = 10_000
run(lambda: simple_test(get_old()), lambda: simple_test(get_new()))


################################################################################

print("### Adding records with 2 formulas with identity relation test 30k rows, using BulkAddRecord")

def bulk_test(en):
  en.apply([
      ['AddTable', 'Table1', []],
      ['AddColumn', 'Table1', 'A', {'type': 'Int' }],
      ['AddColumn', 'Table1', 'B', {'type': 'Int', 'formula': '$A + 1', 'isFormula': True}],
      ['AddColumn', 'Table1', 'C', {'type': 'Int', 'formula': '$A + $B', 'isFormula': True}],
    ])
  elapsed = start()

  vals = [i % 100 for i in range(count)]
  actions = ['BulkAddRecord', 'Table1', [None] * count, {'A': vals}]
  en.apply(actions)
  return elapsed()

count = 30_000
run(lambda: bulk_test(get_old()), lambda: bulk_test(get_new()))


################################################################################

print("### Updating records one by one with 2 formulas with identity relation test 30k rows")

def update_test(en):
  en.apply([
      ['AddTable', 'Table1', []],
      ['AddColumn', 'Table1', 'A', {'type': 'Int' }],
      ['AddColumn', 'Table1', 'B', {'type': 'Int', 'formula': '$A + 1', 'isFormula': True}],
      ['AddColumn', 'Table1', 'C', {'type': 'Int', 'formula': '$A + $B', 'isFormula': True}],
    ])

  vals = [i for i in range(count)]
  actions = ['BulkAddRecord', 'Table1', [None] * count, {'A': vals}]
  en.apply(actions)
  elapsed = start()

  for i in range(count):
    en.apply(['UpdateRecord', 'Table1', i + 1, {'A': i + 10}])

  return elapsed()

count = 30_000
run(lambda: update_test(get_old()), lambda: update_test(get_new()))


################################################################################

print("### Triggering update of 30k records by updating a single referenced record")

count = 30_000
def ref_test(en):
  en.apply([
    ['AddTable', 'Dict', []],
    ['AddColumn', 'Dict', 'Value', {'type': 'Int' }],

    ['AddTable', 'List', []],
    ['AddColumn', 'List', 'Dict', {'type': 'Ref:Dict' }],
    ['AddColumn', 'List', 'Value', {'type': 'Int', 'formula': '$Dict.Value', 'isFormula': True}],
  ])
  en.apply(['AddRecord', 'Dict', None, {'Value': 10}])
  actions = ['BulkAddRecord', 'List', [None] * count, {'Dict': [1] * count}]
  en.apply(actions)

  # Now update the price in the Price table, this should trigger a recalc of the Value column in Items
  elapsed = start()
  en.apply(['UpdateRecord', 'Dict', 1, {'Value': 20}])
  return elapsed()
  
run(lambda: ref_test(get_old()), lambda: ref_test(get_new()))

################################################################################

print("### Recalculate all formulas in a big file")

# Recalculate a big Grist File.
old = load_old("big.grist", calculate = False)
new = load_new("big.grist", calculate = False)


elapsed = start()
new.apply(['Calculate'])
print(f"New, Time: {elapsed():.3f}s")
new_time = elapsed()

elapsed = start()
old.apply(['Calculate'])
print(f"Old, Time: {elapsed():.3f}s")
old_time = elapsed()

print(f'Old is {new_time / old_time:.2f} times faster than new one.')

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

################################################################################

print("### Recalculate 20k rows with a previous formula")

count = 20_000
def parent_test(en):
  en.apply([
      ['AddTable', 'Orders', []],
      ['AddColumn', 'Orders', 'Value', {'type': 'Int' }],
      ['AddColumn', 'Orders', 'Previous', {'type': 'Ref:Orders', 'formula': 'Orders.lookupOne(id=($id - 1))', 'isFormula': True}],
      ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Value + ($Previous.Total if $id > 1 else 0)', 'isFormula': True}],
    ])
  elapsed = start()
  actions = ['BulkAddRecord', 'Orders', [None] * count, {'Value': [1] * count}]
  en.apply(actions)
  # Now update the first one
  en.apply(['UpdateRecord', 'Orders', 1, {'Value': 100}])
  return elapsed()
  
old = parent_test(get_old())
print(f'Old, Time: {old:.3f}s')

new = parent_test(get_new())
print(f'New, Time: {new:.3f}s')

print(f'Old is {new / old:.2f} times faster than new one.')

################################################################################


print('Finished')
