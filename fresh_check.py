import json,sys,re,urllib.request
import os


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
cases=[("ASANA_UPDATE_ENUM_OPTION","data.color"),("GMAIL_CREATE_LABEL","text_color"),("GMAIL_CREATE_LABEL","background_color"),("LINEAR_CREATE_PROJECT_UPDATE","health"),("OUTLOOK_LIST_PLACES","placeType"),("MICROSOFT_365_LIST_PLACES","placeType"),("ZENDESK_CREATE_TICKET_FIELD","type"),("ZOOM_ADD_WHITEBOARD_COLLABORATOR","collaborators[].role"),("BITBUCKET_CREATE_PULL_REQUEST","reviewers[].uuid"),("CONFLUENCE_UPDATE_SPACE_PROPERTY","propertyId")]
out=[]
for slug,path in cases:
    req=urllib.request.Request(f"{BASE}/tools/{slug}?toolkit_versions=latest",headers={"x-api-key":KEY})
    t=json.load(urllib.request.urlopen(req,timeout=60))
    node=t["input_parameters"]
    for part in path.split("."):
        arr=part.endswith("[]"); part=part.rstrip("[]")
        node=node["properties"][part]
        if arr: node=node["items"]
    ex=node.get("examples"); en=node.get("enum"); pat=node.get("pattern")
    bad=[e for e in (ex or []) if (en and e not in en) or (pat and isinstance(e,str) and not re.search(pat,e))]
    out.append({"tool":slug,"param":path,"version":t.get("version"),"examples":ex,"enum":en,"pattern":pat,"still_broken":bool(bad),"bad_examples":bad,"description":(node.get("description") or "")[:200]})
    print(slug,path,"v",t.get("version"),"STILL" if bad else "fixed",bad)
json.dump(out,open("fresh_check.json","w",encoding="utf-8"),indent=1)
