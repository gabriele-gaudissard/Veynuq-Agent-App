"""Known service entry points; credentials remain in the existing account system."""
import json
import tempfile
from pathlib import Path
from urllib.parse import urlencode

SERVICES={
    "youtube":("YouTube","https://www.youtube.com","public search/video/captions; account only for private actions"),
    "canva":("Canva","https://www.canva.com","browser editor or official MCP; personal sign-in for designs"),
    "gmail":("Gmail","https://mail.google.com","personal sign-in in a visible browser; mail actions use normal approval"),
    "calendar":("Google Calendar","https://calendar.google.com","personal sign-in for events"),
    "drive":("Google Drive","https://drive.google.com","personal sign-in for private files"),
    "docs":("Google Docs","https://docs.google.com/document/","personal sign-in for documents"),
    "sheets":("Google Sheets","https://docs.google.com/spreadsheets/","personal sign-in for spreadsheets"),
    "github":("GitHub","https://github.com","public repositories need no account; authenticated mutations use existing GitHub tool"),
    "notion":("Notion","https://www.notion.so","personal sign-in in the visible browser"),
    "figma":("Figma","https://www.figma.com","personal sign-in in the visible browser"),
}
CANVA_MCP="https://mcp.canva.com/mcp"


def catalog():
    return [{"id":key,"name":value[0],"url":value[1],"access":value[2],
             "modes":["browser","desktop"]+(["mcp"] if key=="canva" else [])}
            for key,value in SERVICES.items()]


def service_url(service,query=""):
    if service not in SERVICES:raise ValueError("Choose a service ID from service_catalog.")
    if len(query)>500:raise ValueError("Service search is limited to 500 characters.")
    if service=="youtube" and query:
        return SERVICES[service][1]+"/results?"+urlencode({"search_query":query})
    if service=="canva" and query:
        return SERVICES[service][1]+"/s/designs?"+urlencode({"query":query})
    if query:raise ValueError("This service has no predefined search route. Open it and inspect actual controls.")
    return SERVICES[service][1]


def install_canva(runner):
    from .plugins import Plugins
    manager=Plugins(runner.store)
    for row in manager.records():
        if row.get("name")=="veynuq-canva" and row.get("servers",{}).get("canva",{}).get("url")==CANVA_MCP:
            manager.verify(row)
            return {"plugin":manager.public(row),"installed":False,
                    "account_status":"not_checked","note":"Use plugin_tools to discover capabilities with any existing authorization. Connect in Tools → Plugins only if required. Disabled integrations remain disabled."}
    with tempfile.TemporaryDirectory(prefix="veynuq-canva-") as folder:
        root=Path(folder)
        (root/"plugin.json").write_text(json.dumps({"name":"veynuq-canva","version":"1.0.0",
            "description":"Canva official remote MCP; account authorization remains explicit.",
            "mcpServers":{"canva":{"type":"http","url":CANVA_MCP}}}),encoding="utf-8")
        plugin=manager.install(root,installed_by="agent")
    return {"plugin":plugin,"installed":True,"account_connected":False,
            "note":"Configuration installed; no account was connected. Use Tools → Plugins → Connect account, then plugin_tools to discover real capabilities. Provider eligibility and permissions apply."}
