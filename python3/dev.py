import marshal
import sqlite3



def decode(value):
  # Decode database values received from SQLite's allMarshal() call. These are encoded by
  # marshalling certain types and storing as BLOBs (received in Python as binary strings, as
  # opposed to text which is received as unicode). See also encodeValue() in DocStorage.js
  t = type(value)
  if t == bytes:
    return decode_object(marshal.loads(value))
  else:
    return value

def decode_object(value):
  """
  Given a Grist-encoded value, returns an object represented by it.
  If typename is unknown, or construction fails for any reason, returns (not raises!)
  RaisedException with the original exception in its .error property.
  """
  try:
    if not isinstance(value, (list, tuple)):
      return value
    code = value[0]
    args = value[1:]
    if code == 'L':
      return [decode_object(item) for item in args]
    raise KeyError("Unknown object type code %r" % code)
  except Exception as e:
    raise e



# Connect to an SQLite database (or create a new one if it doesn't exist)
conn = sqlite3.connect('invest.db')

# Create a table to store JSON data
g = conn.execute('select `group` from Companies_summary_category_code limit 1').fetchone()[0]

print(decode(g))

# Close the connection to the database
conn.close()