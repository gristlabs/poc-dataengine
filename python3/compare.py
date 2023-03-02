# First compare a simple structure

import time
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
  start = time.time()
  actions = list(['AddRecord', 'Orders', None, {'Price': i % 100}] for i in range(count))
  en.apply(actions)
  print(f"simple_test for {msg}: {time.time() - start}")
  

simple_test(get_old(), "old")
simple_test(get_new(), "new")


def ref_test(en, msg=""):
  en.apply([
      ['AddTable', 'Price', []],
      ['AddColumn', 'Price', 'Value', {'type': 'Int' }],

      ['AddTable', 'Items', []],
      ['AddColumn', 'Items', 'Price', {'type': 'Ref:Price' }],
      ['AddColumn', 'Items', 'Value', {'type': 'Int', 'formula': '$Price.Value', 'isFormula': True}],
    ])
  en.apply(['AddRecord', 'Price', None, {'Price': 10}])
  actions = list(['AddRecord', 'Items', None, {'Price': 1}] for i in range(count))
  en.apply(actions)

  # Now update the price in the Price table, this should trigger a recalc of the Value column in Items
  start = time.time()
  en.apply(['UpdateRecord', 'Price', 1, {'Value': 20}])
  print(f"ref_test for {msg}: {time.time() - start}")
  

ref_test(get_old(), "old")
ref_test(get_new(), "new")