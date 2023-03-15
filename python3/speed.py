import time
from common import print_times

from common.common import clear_times
from database import Database
from eng import Engine

count = 30000

def main(file = None):
  with Database(file, True) as db:
    with Engine(db) as en:
      en.apply([
        ['AddTable', 'Orders'],
        ['AddColumn', 'Orders', 'Price', {'type': 'Int'}],
        ['AddColumn', 'Orders', 'Rate', {'type': 'Int', 'formula': '$Price + 1', 'isFormula': True}],
        ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Price * $Rate', 'isFormula': True}],
      ])


      # Add first record, to generate a graph.
      # en.apply(['AddRecord', 'Orders', None, {'Price': 0}])

      def add():
        # Generate many orders
        for i in range(count):
          # Applying action directly doesn't trigger recalculation
          en.apply(['AddRecord', 'Orders', None, {'Price': i}])
      
      start = time.time()
      db.tran(add)

      print(f'Added {count} records in {time.time() - start} seconds.')
      # print_times()

      def up():
        # Generate many orders
        for i in range(count):
          # Applying action directly doesn't trigger recalculation
          en.db.apply(['UpdateRecord', 'Orders', i + 1, {'Price': 10 + i}])
        en.recalculate()
      
      
      # Start measuring time
      print("Start....")
      clear_times()
      en.loop = 0
      start = time.time()

      # And now recalculate
      db.tran(up)

      # Stop measuring time
      end = time.time()


      # Print the time
      print('Total loops %s' % en.loop)
      print("Updated in: %fs %ims" % (end - start, (end - start) * 1000))



def recalc(file):
  with Database(file, False) as db:
    with Engine(db) as en:
      # Start measuring time
      print("Start....")
      start = time.time()

      # And now recalculate
      # db.tran(en.recalculate)

      en.apply(['Calculate'])

      # Stop measuring time
      end = time.time()

      # en.AddRecord(['AddRecord', 'Orders', None, {'Price': 999999}])

      # Print the time
      print("Time: %fs %ims" % (end - start, (end - start) * 1000))

if __name__ == "__main__":
  # os.unlink(file) if os.path.exists(file) else None
  # recalc("speed.db")
  # for cc in [100, 1000, 10000, 20000, 30000, 40000, 50000]:
  #   count = cc
  #   print(f'Count: {count}')
  main("speed.db") 
  print_times()
