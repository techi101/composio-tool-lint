"""Fetch every Composio tool definition (latest versions), read-only. Key never printed."""
import json,os,sys,time,urllib.request,urllib.error,urllib.parse
def _key():
    """API key from COMPOSIO_API_KEY or a composio.env file (COMPOSIO_ENV_FILE). Never printed."""
    if os.environ.get("COMPOSIO_API_KEY"):
        return os.environ["COMPOSIO_API_KEY"]
    for line in open(os.environ.get("COMPOSIO_ENV_FILE", "composio.env"), encoding="utf-8"):
        if line.startswith("COMPOSIO_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    sys.exit("set COMPOSIO_API_KEY")
KEY = _key()
BASE = "https://backend.composio.dev/api/v3"
os.makedirs("raw",exist_ok=True)
def get(url):
    for i in range(5):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(url,headers={"x-api-key":KEY}),timeout=120))
        except urllib.error.HTTPError as e:
            if e.code in (429,500,502,503,504): time.sleep(5*(i+1)); continue
            raise
        except Exception: time.sleep(5*(i+1))
st=json.load(open("raw/_state.json")) if os.path.exists("raw/_state.json") else {"cursor":None,"page":0,"n":0}
cursor=st["cursor"]; n=st["n"]; page=st["page"]
while True:
    q={"toolkit_versions":"latest","limit":"1000"}
    if cursor: q["cursor"]=cursor
    d=get(BASE+"/tools?"+urllib.parse.urlencode(q))
    items=d.get("items",[]); n+=len(items)
    json.dump(items,open(f"raw/tools_p{page:03}.json","w",encoding="utf-8"))
    page+=1; cursor=d.get("next_cursor")
    json.dump({"cursor":cursor,"page":page,"n":n},open("raw/_state.json","w"))
    print(page,len(items),n,d.get("total_items"),flush=True)
    if not cursor or not items: break
    time.sleep(0.6)
