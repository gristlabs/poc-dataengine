import time
from traceback import print_stack
from common import print_times
from database import Database
from engine import Engine

count = 150_000

def main(file):
  with Database("speed.db", True) as db:
    with Engine(db) as en:
      en.apply([
        ['AddTable', 'Orders'],
        ['AddColumn', 'Orders', 'Price', {'type': 'Int' }],
        ['AddColumn', 'Orders', 'Rate', {'type': 'Int', 'formula': '$Price + 1', 'isFormula': True}],
        ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Price * $Rate', 'isFormula': True}],
      ])

      en.apply(['AddRecord', 'Orders', None, {'Price': 3}])

      def add():
        # Generate many orders
        for i in range(count):
          db.apply(['AddRecord', 'Orders', None, {'Price': i % 100}])
      
      db.tran(add)

      print(f'Added {count} records')
      
      # Start measuring time
      start = time.time()

      def up():
        # Generate many orders
        for i in range(count):
          db.apply(['UpdateRecord', 'Orders', i + 1, {'Price':  100}])
      
      db.tran(up)

      # Stop measuring time
      end = time.time()

      # Print the time
      print("Time: %fs %ims" % (end - start, (end - start) * 1000))

if __name__ == "__main__":
  # os.unlink(file) if os.path.exists(file) else None
  main("speed.db")
  print_times()
