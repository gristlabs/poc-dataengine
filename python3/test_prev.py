import unittest
from common import print_times, clear_times, start

from database import Database
from eng import Engine

count = 1000

class PrevTest(unittest.TestCase):

  def test_backward(self):
    with Database("prev.db", True) as db:
      with Engine(db) as en:
        en.apply([
          ['AddTable', 'Orders', []],
          ['AddColumn', 'Orders', 'Value', {'type': 'Int' }],
          ['AddColumn', 'Orders', 'Previous', {'type': 'Ref:Orders', 'formula': 'Orders.lookupOne(id=($id - 1))', 'isFormula': True}],
          ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Value + ($Previous.Total if $Previous.id else 0)', 'isFormula': True}],
        ])
        actions = ['BulkAddRecord', 'Orders', [None] * count, {'Value': [1] * count}]
        en.apply(actions)
        clear_times()
        print('Triggering cascade')
        elapsed = start()
        en.apply(['UpdateRecord', 'Orders', 1, {'Value': 100}])
        print(f"New, Time: {elapsed():.3f}s")
        print_times()


  def test_forward(self):
    with Database("prev.db", True) as db:
      with Engine(db) as en:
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
        print(f"New, Time: {elapsed():.3f}s")
        print_times()

if __name__ == '__main__':
  unittest.main()
