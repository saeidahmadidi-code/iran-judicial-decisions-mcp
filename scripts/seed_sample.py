from app.ingest import ingest_url
if __name__=="__main__":
 for url in ["https://ara.jri.ac.ir/Judge/Text/44090"]:
  try: print(ingest_url(url)[0],url)
  except Exception as exc: print("FAILED",url,exc)
