import sqlite3




# Connect to an SQLite database (or create a new one if it doesn't exist)
conn = sqlite3.connect('speed.db')

# Create a table to store JSON data
g = conn.execute('''

SELECT count(1) FROM (
 SELECT gg.lColumn as colRef, gg.lRow as rowId
 FROM (
  SELECT
    3 as lColumn,
    T1.id as lRow,
    1 as rColumn,
    T2.id as rRow
  FROM Orders as T1, Orders as T2
  WHERE (T2.id in (T1.id))
 ) gg, changes c
 WHERE c.colRef = gg.rColumn AND c.rowId = gg.rRow
 limit 1000
) test

''').fetchone()[0]

print(g)

# Close the connection to the database
conn.close()