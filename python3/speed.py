import time
from common import print_times
from database import Database
from eng import Engine

count = 100_000

def main(file):
  with Database(file, True) as db:
    with Engine(db) as en:
      en.apply([
        ['AddTable', 'Orders'],
        ['AddColumn', 'Orders', 'Price', {'type': 'Int'}],
        ['AddColumn', 'Orders', 'Rate', {'type': 'Int', 'formula': '$Price + 1', 'isFormula': True}],
        ['AddColumn', 'Orders', 'Total', {'type': 'Int', 'formula': '$Price * $Rate', 'isFormula': True}],
      ])

      # Add first record, to generate a graph.
      en.apply(['AddRecord', 'Orders', None, {'Price': 0}])

      def add():
        # Generate many orders
        for i in range(count):
          # Applying action directly doesn't trigger recalculation
          en.AddRecord(['AddRecord', 'Orders', None, {'Price': i % 100}])
      
      db.tran(add)

      print(f'Added {count} records')
      
      # Start measuring time
      print("Start....")
      start = time.time()

      # And now recalculate
      en.recalculate()

      # Stop measuring time
      end = time.time()

      en.AddRecord(['AddRecord', 'Orders', None, {'Price': 999999}])

      # Print the time
      print("Time: %fs %ims" % (end - start, (end - start) * 1000))

if __name__ == "__main__":
  # os.unlink(file) if os.path.exists(file) else None
  main("speed.db")
  print_times()
