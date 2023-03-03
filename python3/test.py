import sqlite3
import os

from common import start
from common.common import print_times
from database import Database

COUNT = 200_000

if os.path.exists('test.db'):
  os.remove('test.db')

# conn = sqlite3.connect('speed.db')
conn = Database('speed.db', False)
# Make it asynch
# conn.execute("CREATE TABLE IF NOT EXISTS test (id INTEGER PRIMARY KEY, val INTEGER)")


# for i in range(COUNT):
#   conn.execute("INSERT INTO test (val) VALUES (?)", (0,))
# conn.commit()

elapsed = start()

def main():
  # Now read all ids, then get the value and update it by one
  ids = conn.execute("SELECT id FROM Orders", ()).fetchall()
  for id in ids:
    val = conn.execute("SELECT Price, Rate, Total FROM Orders WHERE id = ?", (id[0],)).fetchone()[0]
    conn.execute("UPDATE Orders SET Price = ? WHERE id = ?", (val + 1, id[0]))

conn.tran(main)
# main()
conn.commit()

print(f'insert: {elapsed():.3f}')

conn.close()
print_times()