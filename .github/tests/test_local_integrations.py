import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from veyq.computer import Computer
from veyq.browser import BrowserWorker, Browser
from veyq.desktop import DesktopAPI
from veyq.storage import Store
from veyq.tools import ToolRunner, TOOLS
from veyq.services import service_url, CANVA_MCP
from veyq.tool_routing import select_tools
from veyq.engine import action_intent
from veyq.youtube import video_id, CaptionHTTP


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.project=self.root/"project";self.project.mkdir()
        self.store=Store(self.root/"profile")
        self.settings=self.store.data["settings"]
        self.settings.update(permission="full",network=True,workspace=str(self.project),lang="en")
        self.cancel=threading.Event()
        self.runner=ToolRunner(self.store,self.settings,"test",self.cancel,lambda *a:None,lambda *a:True,self.root,{"id":"chat-one"})
        self.addCleanup(self.runner.close)

    def test_service_catalog_is_complete_without_account_or_network(self):
        self.settings["network"]=False
        result=self.runner.execute("service_catalog",{})
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["result"]),10)
        catalog=DesktopAPI(self.store).get_tool_catalog()
        names=[t["name"] for g in catalog["groups"] for t in g["tools"]]
        self.assertEqual(len(names),len(set(names)))
        self.assertEqual(set(names),{t["function"]["name"] for t in TOOLS})

    def test_service_urls_encode_untrusted_search(self):
        url=service_url("canva","Project & x=#fragment")
        self.assertIn("Project+%26+x%3D%23fragment",url)
        self.assertTrue(service_url("youtube","sample").startswith("https://www.youtube.com/results?"))
        for service in ("https://evil.example","canva/../","unknown"):
            with self.assertRaises(ValueError):service_url(service)

    def test_service_open_uses_normal_browser_and_disabled_gate(self):
        with patch.object(self.runner.browser,"call",return_value={"url":"observed"}) as call:
            self.assertTrue(self.runner.execute("service_open",{"service":"canva","query":"Exact project"})["ok"])
            self.assertEqual(call.call_args.kwargs["visible"],True)
            self.settings["disabled_tools"]=["browser_open"]
            self.assertFalse(self.runner.execute("service_open",{"service":"canva"})["ok"])
            self.assertEqual(call.call_count,1)

    def test_offline_service_and_captions_never_dispatch(self):
        self.settings["network"]=False
        with patch.object(self.runner,"tool_youtube_video") as youtube,patch.object(self.runner.browser,"call") as browser:
            for name,args in [("youtube_video",{"url":"dQw4w9WgXcQ"}),("service_open",{"service":"canva"}),
                              ("service_connect",{"service":"canva"}),("browser_tabs",{"action":"list"})]:
                self.assertFalse(self.runner.execute(name,args)["ok"])
            youtube.assert_not_called();browser.assert_not_called()

    def test_host_open_is_refused_in_sandbox_scope(self):
        self.settings["desktop_scope"]="sandbox"
        with patch("webbrowser.open") as opened:
            self.assertFalse(self.runner.execute("service_open",{"service":"gmail","mode":"desktop"})["ok"])
            opened.assert_not_called()

    def test_host_service_open_creates_pending_desktop_verification(self):
        from veyq.verification import Verification
        check=Verification(self.runner)
        with patch("webbrowser.open",return_value=True):
            result=self.runner.execute("service_open",{"service":"gmail","mode":"desktop"})
        self.assertTrue(result["ok"]);self.assertFalse(result["result"]["verified"])
        check.observe("service_open",{"service":"gmail","mode":"desktop"},result)
        self.assertIn({"kind":"desktop","target":None},check.pending)

    def test_canva_configuration_is_idempotent_and_does_not_authorize_an_account(self):
        first=self.runner.execute("service_connect",{"service":"canva"})
        self.assertTrue(first["ok"])
        value=first["result"]
        self.assertTrue(value["installed"]);self.assertFalse(value["account_connected"])
        self.assertEqual(value["plugin"]["servers"]["canva"]["url"],CANVA_MCP)
        from veyq.plugins import Plugins
        Plugins(self.store).set_enabled(value["plugin"]["id"],False)
        second=self.runner.execute("service_connect",{"service":"canva"})
        self.assertFalse(second["result"]["installed"])
        self.assertFalse(second["result"]["plugin"]["enabled"])
        self.assertEqual(len(self.store.data["plugins"]),1)

    def test_canva_setup_can_be_denied_and_never_uses_another_apps_tokens(self):
        self.settings["permission"]="auto"
        self.runner.approve=lambda *a:False
        result=self.runner.execute("service_connect",{"service":"canva"})
        self.assertFalse(result["ok"])
        self.assertEqual(self.store.data.get("plugins",[]),[])

    def test_service_routing_keeps_actual_execution_tools(self):
        for prompt in ("Apri YouTube e riproduci una ricerca","Leggi la presentazione Canva",
                       "Read my Gmail inbox","Trascrivi questo video https://youtu.be/dQw4w9WgXcQ"):
            tools,mode=select_tools(prompt,TOOLS,required=action_intent(prompt))
            names={t["function"]["name"] for t in tools}
            self.assertIn("service_open",names)
            self.assertIn("computer_read",names)
            self.assertIn("plugin_call",names)
        self.assertTrue(action_intent("Apri YouTube."))
        self.assertFalse(action_intent("Come posso aprire YouTube?"))
        self.assertFalse(action_intent("Is OpenUltron open source?"))
        self.assertTrue(action_intent("Can you open Canva?"))

    def test_all_new_native_actions_are_exposed_through_the_validated_tool_schema(self):
        for action in ("fill","select","toggle","expand","collapse"):
            with self.subTest(action=action),patch.object(self.runner.computer,"action",return_value={"performed":action,"window_id":42}) as method:
                result=self.runner.execute("computer_action",{"snapshot_id":"s","index":0,"action":action,"text":"on"})
                self.assertTrue(result["ok"]);method.assert_called_once()

    def test_uncertain_native_action_is_visible_to_the_agent(self):
        from veyq.computer import DesktopActionUncertain
        with patch.object(self.runner.computer,"action",side_effect=DesktopActionUncertain("inspect first")):
            result=self.runner.execute("computer_action",{"snapshot_id":"s","index":0,"action":"select"})
        self.assertFalse(result["ok"]);self.assertTrue(result["outcome_unknown"])

    def test_project_readonly_policy_cannot_be_bypassed_by_new_desktop_or_online_readers(self):
        self.settings["_read_only"]=True
        with patch.object(self.runner.computer,"read") as read:
            self.assertFalse(self.runner.execute("computer_read",{"window_id":42})["ok"])
            self.assertFalse(self.runner.execute("youtube_video",{"url":"dQw4w9WgXcQ"})["ok"])
            read.assert_not_called()

    def test_parallel_chat_profiles_are_separate_and_stable(self):
        other=ToolRunner(self.store,self.settings,"other-run",self.cancel,lambda *a:None,lambda *a:True,
                         self.root,{"id":"chat-two"})
        same=ToolRunner(self.store,self.settings,"new-run",self.cancel,lambda *a:None,lambda *a:True,
                        self.root,{"id":"chat-one"})
        try:
            self.assertNotEqual(self.runner.browser.profile,other.browser.profile)
            self.assertEqual(self.runner.browser.profile,same.browser.profile)
        finally:other.close();same.close()

    def test_video_links_reject_spoofing_and_accept_supported_formats(self):
        for value in ("dQw4w9WgXcQ","https://youtu.be/dQw4w9WgXcQ","https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10",
                      "https://youtube.com/shorts/dQw4w9WgXcQ"):
            self.assertEqual(video_id(value),"dQw4w9WgXcQ")
        for value in ("https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ",
                      "https://user@youtube.com/watch?v=dQw4w9WgXcQ","http://youtube.com/watch?v=dQw4w9WgXcQ",
                      "https://youtube.com:8080/watch?v=dQw4w9WgXcQ","https://youtube.com/playlist?list=x"):
            with self.assertRaises(ValueError):video_id(value)

    def test_caption_transport_preserves_json_body_and_strips_credentials_compression(self):
        client=CaptionHTTP(self.cancel)
        try:
            with patch("veyq.youtube.public_request",return_value={"url":"https://www.youtube.com/youtubei/v1/player",
                "status":200,"data":b'{"ok":true}'}) as request:
                response=client.post("https://www.youtube.com/youtubei/v1/player",json={"videoId":"dQw4w9WgXcQ"},
                                     headers={"Authorization":"secret","Cookie":"private","Accept-Encoding":"gzip"})
            self.assertTrue(response.json()["ok"])
            sent=request.call_args.kwargs
            self.assertEqual(sent["body"],{"videoId":"dQw4w9WgXcQ"})
            self.assertFalse(any(k.lower() in {"authorization","cookie","accept-encoding","host"} for k in sent["headers"]))
            self.assertFalse(sent["allow_redirects"])
        finally:client.close()

    def test_caption_transport_rejects_unexpected_domains(self):
        with CaptionHTTP(self.cancel) as client,patch("veyq.youtube.public_request") as request:
            with self.assertRaises(PermissionError):client.get("https://127.0.0.1/transcript")
            request.assert_not_called()

    def test_captions_paginate_cache_and_keep_actual_provenance(self):
        rows=[types.SimpleNamespace(start=n,duration=1,text="caption &amp; "+str(n)) for n in range(250)]
        track=Mock(language_code="en",is_generated=True);track.fetch.return_value=rows
        with patch("youtube_transcript_api.YouTubeTranscriptApi") as api:
            api.return_value.list.return_value=[track]
            first=self.runner.execute("youtube_video",{"url":"dQw4w9WgXcQ","limit":100})
            last=self.runner.execute("youtube_video",{"url":"dQw4w9WgXcQ","offset":200,"limit":100})
        self.assertTrue(first["ok"]);self.assertEqual(first["result"]["next_offset"],100)
        self.assertFalse(first["result"]["complete"])
        self.assertEqual(first["result"]["segments"][0]["text"],"caption & 0")
        self.assertIsNone(last["result"]["next_offset"]);self.assertEqual(len(last["result"]["segments"]),50)
        track.fetch.assert_called_once();self.assertTrue(last["result"]["generated"])

    def test_unavailable_captions_are_not_reported_as_a_summary(self):
        with patch("youtube_transcript_api.YouTubeTranscriptApi") as api:
            api.return_value.list.side_effect=ValueError("captions not available")
            result=self.runner.execute("youtube_video",{"url":"dQw4w9WgXcQ"})
        self.assertFalse(result["ok"]);self.assertIn("captions unavailable",result["error"])
        self.assertFalse(hasattr(self.runner,"_youtube_captions"))

    def test_cancelled_video_request_does_not_fetch(self):
        self.cancel.set()
        with patch("youtube_transcript_api.YouTubeTranscriptApi") as api:
            self.assertFalse(self.runner.execute("youtube_video",{"url":"dQw4w9WgXcQ"})["ok"])
            api.assert_not_called()


def element(name,kind="Text",visible=True,children=()):
    result=Mock()
    result.window_text.return_value=name
    result.is_visible.return_value=visible
    result.is_enabled.return_value=True
    result.children.return_value=list(children)
    result.element_info.control_type=kind
    result.element_info.runtime_id=[id(result)]
    result.element_info.name=name
    result.rectangle.return_value=types.SimpleNamespace(left=10,top=20,right=110,bottom=70)
    return result


class DesktopReadTests(unittest.TestCase):
    def setUp(self):
        self.computer=Computer(Path(tempfile.gettempdir()))
        self.window=element("Test application","Window");self.window.process_id.return_value=123

    def test_read_preserves_layout_and_separates_offscreen_text_from_targets(self):
        shown=element("Visible heading");hidden=element("Canva hidden accessibility text",visible=False)
        self.window.children.return_value=[shown,hidden]
        with patch.object(self.computer,"target",return_value=self.window),patch.object(self.computer,"password",return_value=False):
            visible=self.computer.read(42)
            complete=self.computer.read(42,include_offscreen=True)
        self.assertEqual([r["text"] for r in visible["entries"]],["Visible heading"])
        self.assertEqual(len(complete["entries"]),2)
        self.assertFalse(complete["entries"][1]["visible"])
        self.assertEqual(complete["entries"][0]["rect"],[10,20,110,70])
        self.assertFalse(self.computer.snapshots)

    def test_password_subtree_is_not_traversed(self):
        secret=element("private","Edit",[element("hidden secret")])
        self.window.children.return_value=[secret]
        with patch.object(self.computer,"target",return_value=self.window), \
             patch.object(self.computer,"password",side_effect=lambda e:e is secret):
            result=self.computer.read(42,include_offscreen=True)
        self.assertEqual(result["entries"],[])
        secret.children.assert_not_called()

    def test_scoped_inspection_excludes_unrelated_controls_and_filters_literal_labels(self):
        scope=element("Target panel","Pane",children=[element("Save","Button"),element("Other","Button")])
        outside=element("Unrelated","Button")
        self.window.children.return_value=[scope,outside]
        saved={"window_id":42}
        with patch.object(self.computer,"target",return_value=self.window),patch.object(self.computer,"password",return_value=False), \
             patch.object(self.computer,"checked_element",return_value=(saved,self.window,scope,False)):
            result=self.computer.inspect(42,snapshot_id="old",index=1,query="Save")
        self.assertEqual([r["name"] for r in result["elements"]],["Save"])
        outside.children.assert_not_called()

    def test_read_paginates_without_silently_claiming_full_coverage(self):
        self.window.children.return_value=[element("line "+str(n)) for n in range(120)]
        with patch.object(self.computer,"target",return_value=self.window),patch.object(self.computer,"password",return_value=False):
            first=self.computer.read(42);second=self.computer.read(42,offset=first["next_offset"])
        self.assertEqual(len(first["entries"]),100);self.assertEqual(len(second["entries"]),20)
        self.assertIsNone(second["next_offset"])

    def test_native_selection_consumes_snapshot_and_requires_followup_inspection(self):
        target=element("Second tab","TabItem");saved={"window_id":42}
        self.computer.snapshots["s"]=saved
        with patch.object(self.computer,"checked_element",return_value=(saved,self.window,target,False)):
            result=self.computer.action("s",0,"select")
        target.select.assert_called_once()
        self.assertEqual(result["performed"],"select")
        self.assertNotIn("s",self.computer.snapshots)

    def test_interrupted_native_action_reports_uncertain_outcome(self):
        from veyq.computer import DesktopActionUncertain
        target=element("Tab","TabItem");target.select.side_effect=RuntimeError("disconnected")
        with patch.object(self.computer,"checked_element",return_value=({"window_id":42},self.window,target,False)):
            with self.assertRaises(DesktopActionUncertain):self.computer.action("s",0,"select")

    def test_toggle_requires_desired_state_and_is_idempotent(self):
        target=element("Choice","CheckBox");target.get_toggle_state.return_value=1
        with patch.object(self.computer,"checked_element",return_value=({"window_id":42},self.window,target,False)):
            with self.assertRaises(ValueError):self.computer.action("s",0,"toggle")
            result=self.computer.action("s",0,"toggle","on")
            self.assertEqual(result["performed"],"unchanged");target.toggle.assert_not_called()
            self.computer.action("s",0,"toggle","off")
            target.toggle.assert_called_once()

    def test_fill_uses_literal_native_value_and_allows_clearing(self):
        target=element("Test field","Edit");target.iface_value.CurrentIsReadOnly=False
        with patch.object(self.computer,"checked_element",return_value=({"window_id":42},self.window,target,False)):
            self.computer.action("s",0,"fill","literal +^%{text}")
            target.iface_value.SetValue.assert_called_with("literal +^%{text}")
            self.computer.action("s",0,"fill","")
            target.iface_value.SetValue.assert_called_with("")

    def test_foreign_window_scope_is_rejected(self):
        with patch.object(self.computer,"target",return_value=self.window), \
             patch.object(self.computer,"checked_element",return_value=({"window_id":99},self.window,self.window,False)):
            with self.assertRaises(ValueError):self.computer.read(42,snapshot_id="s",index=0)


class BrowserTabsTests(unittest.TestCase):
    def fixture(self):
        browser=BrowserWorker.__new__(BrowserWorker)
        a=Mock(url="https://example.com/a");b=Mock(url="https://example.com/b")
        a.is_closed.return_value=b.is_closed.return_value=False
        a.title.return_value="A";b.title.return_value="B"
        browser.context=Mock(pages=[a,b]);browser.page=a
        browser.tabs={};browser.snapshot={"id":"old"};browser.local_origin=None
        browser.allowed_url=Mock();browser.inspect=Mock(return_value={"observed":True})
        return browser,a,b

    def test_only_observed_tab_ids_are_accepted_and_switch_invalidates_snapshot(self):
        browser,a,b=self.fixture()
        with self.assertRaises(ValueError):browser.tab("switch","guessed")
        tabs=browser.tab()["tabs"]
        destination=next(t["tab_id"] for t in tabs if t["url"].endswith("/b"))
        browser.tab("switch",destination)
        self.assertIs(browser.page,b);self.assertIsNone(browser.snapshot)
        b.bring_to_front.assert_called_once()

    def test_new_tab_checks_url_before_opening(self):
        browser,a,b=self.fixture();browser.allowed_url.side_effect=PermissionError("blocked")
        with self.assertRaises(PermissionError):browser.tab("new",url="http://127.0.0.1")
        browser.context.new_page.assert_not_called()

    def test_back_forward_reload_invalidate_snapshot(self):
        for action,method in [("back","go_back"),("forward","go_forward"),("reload","reload")]:
            browser,a,b=self.fixture();browser.tab(action)
            getattr(a,method).assert_called_once_with(wait_until="domcontentloaded")
            self.assertIsNone(browser.snapshot)

    def test_visible_signin_relaunches_a_headless_context_in_the_same_profile(self):
        browser,a,b=self.fixture()
        old=browser.context;browser.visible=False
        browser.profile=Path(tempfile.gettempdir())/"controlled-profile"
        new=Mock();new.pages=[a]
        browser.playwright=Mock();browser.playwright.chromium.launch_persistent_context.return_value=new
        with patch("veyq.browser.edge_available",return_value=False):
            browser.open("https://example.com/a",visible=True)
        old.close.assert_called_once()
        launch=browser.playwright.chromium.launch_persistent_context
        self.assertFalse(launch.call_args.kwargs["headless"])
        self.assertEqual(launch.call_args.args[0],str(browser.profile))

    def test_action_cannot_use_another_tabs_snapshot_even_at_same_url(self):
        browser,a,b=self.fixture();b.url=a.url;browser.page=b
        browser.snapshot={"id":"s","url":a.url,"page":a,"targets":[(Mock(),())]}
        with self.assertRaises(ValueError):browser.action("s",0,"click")



class ActualBrowserTests(unittest.TestCase):
    def test_controlled_local_tabs_scoped_profiles_and_stale_target_rejection(self):
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                page="A" if self.path=="/a" else "B"
                payload=('<html><title>'+page+'</title><body><h1>Page '+page+'</h1><input aria-label="Test input"><button>Safe button</button></body></html>').encode()
                self.send_response(200);self.send_header("Content-Type","text/html");self.end_headers();self.wfile.write(payload)
            def log_message(self,*a):pass
        http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
        self.addCleanup(http.server_close);self.addCleanup(http.shutdown)
        with tempfile.TemporaryDirectory() as root:
            a=Browser(root,threading.Event(),"1"*32);b=Browser(root,threading.Event(),"2"*32)
            try:
                base="http://127.0.0.1:"+str(http.server_port)
                original=a.call("open",url=base+"/a")
                self.assertEqual(original["title"],"A")
                a.call("tabs",action="new",url=base+"/b")
                tabs=a.call("tabs",action="list")["tabs"]
                self.assertEqual(len(tabs),2)
                ident=next(t["tab_id"] for t in tabs if t["url"].endswith("/a"))
                state=a.call("tabs",action="switch",tab_id=ident)
                self.assertEqual(state["title"],"A")
                with self.assertRaises(RuntimeError):a.call("action",snapshot_id=original["snapshot_id"],index=0,action="click")
                typed=next(row["index"] for row in state["elements"] if row["name"]=="Test input")
                after=a.call("action",snapshot_id=state["snapshot_id"],index=typed,action="type",text="Only temporary test data")
                self.assertIn("Page A",after["text"])
                self.assertEqual(b.call("open",url=base+"/b")["title"],"B")
                self.assertNotEqual(a.profile,b.profile)
            finally:a.stop();b.stop()

if __name__=="__main__":unittest.main()
