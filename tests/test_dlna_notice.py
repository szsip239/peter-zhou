from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import subprocess
import sys
import threading
import unittest
import urllib.request
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "peter-zhou" / "scripts" / "dlna_notice.py"


class FakeRendererHandler(BaseHTTPRequestHandler):
    actions: list[str] = []
    notice_bytes = b""
    current_uri = "http://example.test/previous.mp4"
    transport_state = "PLAYING"
    reject_empty_uri = False
    fail_once_action: str | None = None
    apply_then_fail_once_action: str | None = None
    failed_action = False

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        if self.path != "/device.xml":
            self.send_error(404)
            return
        port = self.server.server_port
        payload = f"""<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
  <device>
    <deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>
    <friendlyName>Peter Zhou Test TV</friendlyName>
    <serviceList>
      <service>
        <serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType>
        <serviceId>urn:upnp-org:serviceId:AVTransport</serviceId>
        <controlURL>/avtransport</controlURL>
      </service>
      <service>
        <serviceType>urn:schemas-upnp-org:service:ConnectionManager:1</serviceType>
        <serviceId>urn:upnp-org:serviceId:ConnectionManager</serviceId>
        <controlURL>/connection</controlURL>
      </service>
    </serviceList>
  </device>
</root>""".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/xml")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self) -> None:
        action = self.headers.get("SOAPACTION", "").strip('"').rsplit("#", 1)[-1]
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        type(self).actions.append(action)
        if action == type(self).fail_once_action and not type(self).failed_action:
            type(self).failed_action = True
            self.send_error(500)
            return
        values = {
            element.tag.rsplit("}", 1)[-1]: element.text or ""
            for element in ET.fromstring(body).iter()
        }
        if action == "SetAVTransportURI":
            uri = values["CurrentURI"]
            if not uri and type(self).reject_empty_uri:
                self.send_error(500)
                return
            type(self).current_uri = uri
            if uri.endswith("peter-zhou-notice.png"):
                type(self).notice_bytes = urllib.request.urlopen(uri, timeout=2).read()
            if (
                action == type(self).apply_then_fail_once_action
                and not type(self).failed_action
            ):
                type(self).failed_action = True
                self.send_error(500)
                return
            response = ""
        elif action == "GetMediaInfo":
            response = (
                f"<NrTracks>1</NrTracks><MediaDuration>00:00:00</MediaDuration>"
                f"<CurrentURI>{type(self).current_uri}</CurrentURI>"
                "<CurrentURIMetaData></CurrentURIMetaData>"
            )
        elif action == "GetTransportInfo":
            response = (
                f"<CurrentTransportState>{type(self).transport_state}</CurrentTransportState>"
                "<CurrentTransportStatus>OK</CurrentTransportStatus>"
                "<CurrentSpeed>1</CurrentSpeed>"
            )
        elif action == "GetProtocolInfo":
            response = (
                "<Source></Source>"
                "<Sink>http-get:*:image/png:*,http-get:*:image/jpeg:*</Sink>"
            )
        else:
            response = ""
        service = (
            "urn:schemas-upnp-org:service:ConnectionManager:1"
            if self.path == "/connection"
            else "urn:schemas-upnp-org:service:AVTransport:1"
        )
        payload = (
            '<?xml version="1.0"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
            f'<s:Body><u:{action}Response xmlns:u="{service}">{response}'
            f"</u:{action}Response></s:Body></s:Envelope>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", 'text/xml; charset="utf-8"')
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class DlnaNoticeTests(unittest.TestCase):
    def setUp(self) -> None:
        FakeRendererHandler.actions = []
        FakeRendererHandler.notice_bytes = b""
        FakeRendererHandler.current_uri = "http://example.test/previous.mp4"
        FakeRendererHandler.transport_state = "PLAYING"
        FakeRendererHandler.reject_empty_uri = False
        FakeRendererHandler.fail_once_action = None
        FakeRendererHandler.apply_then_fail_once_action = None
        FakeRendererHandler.failed_action = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeRendererHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    @property
    def description_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/device.xml"

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args, "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_probe_reports_avtransport_and_image_protocol_support(self):
        result = self.run_cli(
            "probe",
            "--host",
            "127.0.0.1",
            "--description-url",
            self.description_url,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "ready")
        self.assertEqual(payload["friendly_name"], "Peter Zhou Test TV")
        self.assertEqual(payload["av_transport_version"], 1)
        self.assertIn("image/png", payload["sink_protocol_info"])

    def test_notify_displays_png_then_restores_previous_playback(self):
        result = self.run_cli(
            "notify",
            "--host",
            "127.0.0.1",
            "--description-url",
            self.description_url,
            "--state",
            "unlocked",
            "--display-seconds",
            "1",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "verified")
        self.assertTrue(payload["display_uri_verified"])
        self.assertTrue(payload["interrupted_current_playback"])
        self.assertEqual(payload["restore_status"], "restored_playing")
        self.assertTrue(FakeRendererHandler.notice_bytes.startswith(b"\x89PNG"))
        self.assertEqual(
            FakeRendererHandler.actions,
            [
                "GetMediaInfo",
                "GetTransportInfo",
                "SetAVTransportURI",
                "Play",
                "GetMediaInfo",
                "Stop",
                "SetAVTransportURI",
                "Play",
                "GetMediaInfo",
                "GetTransportInfo",
            ],
        )

    def test_notify_clears_temporary_uri_when_there_was_no_previous_media(self):
        FakeRendererHandler.current_uri = ""
        FakeRendererHandler.transport_state = "STOPPED"

        result = self.run_cli(
            "notify",
            "--host",
            "127.0.0.1",
            "--description-url",
            self.description_url,
            "--state",
            "locked",
            "--display-seconds",
            "1",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["restore_status"], "cleared_notice_uri")
        self.assertEqual(FakeRendererHandler.current_uri, "")

    def test_notify_discards_a_stale_peter_zhou_notice_uri(self):
        FakeRendererHandler.current_uri = (
            "http://127.0.0.1:9/peter-zhou-notice.png"
        )
        FakeRendererHandler.transport_state = "STOPPED"

        result = self.run_cli(
            "notify",
            "--host",
            "127.0.0.1",
            "--description-url",
            self.description_url,
            "--state",
            "unlocked",
            "--display-seconds",
            "1",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["interrupted_current_playback"])
        self.assertTrue(payload["stale_notice_uri_detected"])
        self.assertEqual(payload["restore_status"], "cleared_notice_uri")
        self.assertEqual(FakeRendererHandler.current_uri, "")

    def test_notify_keeps_success_when_renderer_rejects_empty_uri_cleanup(self):
        FakeRendererHandler.current_uri = ""
        FakeRendererHandler.transport_state = "STOPPED"
        FakeRendererHandler.reject_empty_uri = True

        result = self.run_cli(
            "notify",
            "--host",
            "127.0.0.1",
            "--description-url",
            self.description_url,
            "--state",
            "locked",
            "--display-seconds",
            "1",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "verified")
        self.assertFalse(payload["temporary_uri_cleared"])
        self.assertEqual(
            payload["restore_status"],
            "stopped_notice_uri_retained",
        )

    def test_notify_restores_previous_playback_when_display_fails(self):
        FakeRendererHandler.fail_once_action = "Play"

        result = self.run_cli(
            "notify",
            "--host",
            "127.0.0.1",
            "--description-url",
            self.description_url,
            "--state",
            "unlocked",
            "--display-seconds",
            "1",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["failure"]["phase"], "display")
        self.assertEqual(payload["restore_status"], "restored_playing")
        self.assertEqual(FakeRendererHandler.current_uri, "http://example.test/previous.mp4")
        self.assertIn("Stop", FakeRendererHandler.actions)
        self.assertEqual(FakeRendererHandler.actions.count("Play"), 2)

    def test_notify_restores_when_set_uri_applies_but_response_fails(self):
        FakeRendererHandler.apply_then_fail_once_action = "SetAVTransportURI"

        result = self.run_cli(
            "notify",
            "--host",
            "127.0.0.1",
            "--description-url",
            self.description_url,
            "--state",
            "unlocked",
            "--display-seconds",
            "1",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["restore_status"], "restored_playing")
        self.assertFalse(payload["temporary_uri_active"])
        self.assertEqual(FakeRendererHandler.current_uri, "http://example.test/previous.mp4")
        self.assertIn("Stop", FakeRendererHandler.actions)


if __name__ == "__main__":
    unittest.main()
