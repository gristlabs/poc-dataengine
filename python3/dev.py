import sqlite3

# Connect to an SQLite database (or create a new one if it doesn't exist)
conn = sqlite3.connect('example.db')

# Create a table to store JSON data
conn.execute('''CREATE TABLE IF NOT EXISTS users (
                  name Text,
                  phone JSON
              )''')

# Insert some sample data
conn.execute("INSERT INTO users (name, phone) VALUES (\"A\", '[\"name\", \"age\"]')")

# Use the json_extract function to retrieve specific values from the JSON data
cursor = conn.execute("SELECT * FROM users, json_each(user.phone)")

# Iterate over the rows of the result set and print the values
for row in cursor:
    print(row)

# Close the connection to the database
conn.close()
