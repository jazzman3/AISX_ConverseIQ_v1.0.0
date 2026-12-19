import time
from .config import Settings
from .db import DB
from .engine import run_one
def main():
    s=Settings.env(); db=DB(s.db)
    while True:
        if not run_one(db,s): time.sleep(.5)
if __name__=='__main__': main()
