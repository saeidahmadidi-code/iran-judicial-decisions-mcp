import os
from dotenv import load_dotenv
load_dotenv()
DATABASE_PATH=os.getenv("DATABASE_PATH","./data/decisions.sqlite3")
USER_AGENT=os.getenv("USER_AGENT","IranJudicialDecisionsResearchBot/0.1")
REQUEST_TIMEOUT=int(os.getenv("REQUEST_TIMEOUT","25"))

API_KEY=os.getenv("API_KEY", "")
ALLOWED_SOURCE_HOSTS={"ara.jri.ac.ir"}
