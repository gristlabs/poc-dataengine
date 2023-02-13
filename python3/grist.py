import os
from database import Database
import sys

from engine import Engine

def main(file):
  with Database(file) as db:
    with Engine(db) as en:
      en.apply(['Calculate'])
      en.apply(["UpdateRecord", "Table1", 1, {"A": 99}])

if __name__ == "__main__":
  file = sys.argv[1] if len(sys.argv) >= 2 else "/home/berhalak/dev/grist/samples/q12jcxN31vmyzK23oegbxr.grist"
  file = os.path.abspath(file)
  print(f'Using file {file} for database')
  main(file)
