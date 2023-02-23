import sqlite3
import time


conn = sqlite3.connect('s50.grist')


# Start measuring time
start = time.time()

# And now recalculate

# conn.execute('''

# SELECT
#         g.lColumn as lColumn,
#         g.lRow as lRow,
#         g.rColumn as rColumn,
#         g.rRow as rRow
#       FROM changes as c
#       JOIN graph as g on g.rRow = c.rowId and c.colRef = g.rColumn

# ''').fetchall()

conn.execute('''

SELECT *
      FROM changes as c
      JOIN graph as g on g.rRow = c.rowId and c.colRef = g.rColumn

''').fetchall()


# Stop measuring time
end = time.time()

# Print the time
print("Time: %fs %ims" % (end - start, (end - start) * 1000))

conn.close()