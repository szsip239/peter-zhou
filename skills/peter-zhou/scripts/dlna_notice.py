#!/usr/bin/env python3
"""Display a temporary Peter Zhou notice on a DLNA MediaRenderer."""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import html
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from validate_record import ValidationError


DEVICE_NS = "urn:schemas-upnp-org:device-1-0"
AV_TRANSPORT_PREFIX = "urn:schemas-upnp-org:service:AVTransport:"
CONNECTION_MANAGER_PREFIX = "urn:schemas-upnp-org:service:ConnectionManager:"
NOTICE_FILE_NAME = "peter-zhou-notice.png"
FONT_CANDIDATES = (
    Path("/System/Library/Fonts/PingFang.ttc"),
    Path("/System/Library/Fonts/STHeiti Medium.ttc"),
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)


def fetch_bytes(url: str, timeout: float = 5.0) -> bytes:
    try:
        with urlopen(url, timeout=timeout) as response:
            return response.read()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise ValidationError(f"DLNA endpoint unavailable: {url}") from exc


def discover_description_url(host: str, timeout: float = 3.0) -> str:
    message = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 2\r\n"
        "ST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n"
    ).encode("ascii")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    sock.settimeout(0.25)
    try:
        sock.sendto(message, ("239.255.255.250", 1900))
        sock.sendto(message, (host, 1900))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                payload, address = sock.recvfrom(65535)
            except socket.timeout:
                continue
            if address[0] != host:
                continue
            headers: dict[str, str] = {}
            for line in payload.decode("utf-8", "replace").splitlines()[1:]:
                if ":" in line:
                    key, value = line.split(":", 1)
                    headers[key.strip().lower()] = value.strip()
            location = headers.get("location")
            if location and urlparse(location).hostname == host:
                return location
    finally:
        sock.close()
    raise ValidationError(f"no DLNA MediaRenderer discovered at {host}")


def service_version(service_type: str, prefix: str) -> int:
    try:
        return int(service_type.removeprefix(prefix))
    except ValueError:
        return 0


def parse_renderer(description_url: str) -> dict[str, Any]:
    try:
        root = ET.fromstring(fetch_bytes(description_url))
    except ET.ParseError as exc:
        raise ValidationError("DLNA device description is invalid XML") from exc
    friendly_name = root.findtext(f".//{{{DEVICE_NS}}}friendlyName", default="DLNA TV")
    services: dict[str, dict[str, str]] = {}
    for service in root.findall(f".//{{{DEVICE_NS}}}service"):
        service_type = service.findtext(f"{{{DEVICE_NS}}}serviceType", default="")
        control_url = service.findtext(f"{{{DEVICE_NS}}}controlURL", default="")
        if not service_type or not control_url:
            continue
        if service_type.startswith(AV_TRANSPORT_PREFIX):
            services["av_transport"] = {
                "service_type": service_type,
                "control_url": urljoin(description_url, control_url),
            }
        elif service_type.startswith(CONNECTION_MANAGER_PREFIX):
            services["connection_manager"] = {
                "service_type": service_type,
                "control_url": urljoin(description_url, control_url),
            }
    if "av_transport" not in services:
        raise ValidationError("DLNA MediaRenderer does not expose AVTransport")
    return {
        "description_url": description_url,
        "friendly_name": friendly_name,
        "services": services,
    }


def soap_call(service: dict[str, str], action: str, arguments: dict[str, Any]) -> dict[str, str]:
    argument_xml = "".join(
        f"<{key}>{html.escape(str(value), quote=False)}</{key}>"
        for key, value in arguments.items()
    )
    service_type = service["service_type"]
    envelope = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action} xmlns:u="{service_type}">{argument_xml}'
        f"</u:{action}></s:Body></s:Envelope>"
    ).encode("utf-8")
    request = Request(
        service["control_url"],
        data=envelope,
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"{service_type}#{action}"',
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=5) as response:
            payload = response.read()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise ValidationError(f"DLNA action failed: {action}") from exc
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise ValidationError(f"DLNA action returned invalid XML: {action}") from exc
    return {
        element.tag.rsplit("}", 1)[-1]: element.text or ""
        for element in root.iter()
        if element is not root
    }


def resolve_renderer(
    host: str,
    description_url: str | None = None,
    *,
    query_protocols: bool = False,
) -> dict[str, Any]:
    parsed = parse_renderer(description_url or discover_description_url(host))
    sink_protocol_info = ""
    connection_manager = parsed["services"].get("connection_manager")
    if query_protocols and connection_manager:
        protocol_info = soap_call(connection_manager, "GetProtocolInfo", {})
        sink_protocol_info = protocol_info.get("Sink", "")
    av_transport = parsed["services"]["av_transport"]
    return {
        **parsed,
        "status": "ready",
        "av_transport_version": service_version(
            av_transport["service_type"], AV_TRANSPORT_PREFIX
        ),
        "sink_protocol_info": sink_protocol_info,
    }


def load_font(size: int) -> Any:
    try:
        from PIL import ImageFont
    except ImportError as exc:
        raise ValidationError("Pillow is required to generate the TV notice") from exc
    for candidate in FONT_CANDIDATES:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default()


def render_notice(path: Path, state: str, message: str) -> None:
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise ValidationError("Pillow is required to generate the TV notice") from exc
    unlocked = state == "unlocked"
    background = "#eef7df" if unlocked else "#fff1db"
    accent = "#26734d" if unlocked else "#9b3d2f"
    image = Image.new("RGB", (1920, 1080), background)
    draw = ImageDraw.Draw(image)
    for x in range(0, 1920, 96):
        draw.rectangle((x, 0, x + 48, 48), fill="#25352b")
        draw.rectangle((x + 48, 48, x + 96, 96), fill="#6b8f55")
    draw.rectangle((112, 170, 1808, 910), fill="#fffdf5", outline="#17251d", width=18)
    draw.rectangle((150, 210, 380, 440), fill=accent, outline="#17251d", width=12)
    draw.ellipse((205, 250, 325, 370), fill="#101612")
    draw.ellipse((238, 286, 256, 308), fill="white")
    draw.ellipse((276, 286, 294, 308), fill="white")
    draw.text((430, 240), "Peter Zhou", font=load_font(82), fill="#17251d")
    title = "闯关成功，网络已开放" if unlocked else "今日关卡重新开始"
    draw.text((430, 375), title, font=load_font(78), fill=accent)
    draw.multiline_text(
        (430, 535),
        message,
        font=load_font(46),
        fill="#29382f",
        spacing=18,
    )
    draw.text((430, 760), "继续修复知识世界。", font=load_font(42), fill="#53635a")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def local_address_for(host: str) -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((host, 1900))
        return sock.getsockname()[0]
    finally:
        sock.close()


def didl_metadata(uri: str, title: str) -> str:
    return (
        '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
        '<item id="peter-zhou-notice" parentID="0" restricted="1">'
        f"<dc:title>{html.escape(title)}</dc:title>"
        "<upnp:class>object.item.imageItem.photo</upnp:class>"
        f'<res protocolInfo="http-get:*:image/png:*">{html.escape(uri)}</res>'
        "</item></DIDL-Lite>"
    )


def notify(
    host: str,
    state: str,
    display_seconds: int,
    message: str,
    description_url: str | None = None,
) -> dict[str, Any]:
    if state not in {"locked", "unlocked"}:
        raise ValidationError("DLNA notice state must be locked or unlocked")
    if not 1 <= display_seconds <= 30:
        raise ValidationError("DLNA display seconds must be between 1 and 30")
    renderer = resolve_renderer(host, description_url)
    av_transport = renderer["services"]["av_transport"]
    media_info = soap_call(av_transport, "GetMediaInfo", {"InstanceID": 0})
    transport_info = soap_call(av_transport, "GetTransportInfo", {"InstanceID": 0})
    previous_uri = media_info.get("CurrentURI", "")
    previous_metadata = media_info.get("CurrentURIMetaData", "")
    previous_state = transport_info.get("CurrentTransportState", "UNKNOWN")
    stale_notice_uri_detected = (
        Path(urlparse(previous_uri).path).name == NOTICE_FILE_NAME
        if previous_uri
        else False
    )
    restorable_previous_uri = "" if stale_notice_uri_detected else previous_uri
    interrupted = bool(restorable_previous_uri) or previous_state in {
        "PLAYING",
        "PAUSED_PLAYBACK",
        "TRANSITIONING",
    }

    with tempfile.TemporaryDirectory(prefix="peter-zhou-dlna-") as temp_dir:
        notice_path = Path(temp_dir) / NOTICE_FILE_NAME
        render_notice(notice_path, state, message)
        handler = partial(QuietHandler, directory=temp_dir)
        server = ThreadingHTTPServer(("", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        restore_status = "not_attempted"
        temporary_uri_cleared = False
        cleanup_reason = ""
        display_uri_verified = False
        notice_uri_assigned = False
        temporary_uri_active: bool | None = None
        failure: dict[str, str] | None = None
        cleanup_failures: list[dict[str, str]] = []
        try:
            notice_uri = (
                f"http://{local_address_for(host)}:{server.server_port}/{NOTICE_FILE_NAME}"
            )
            notice_uri_assigned = True
            soap_call(
                av_transport,
                "SetAVTransportURI",
                {
                    "InstanceID": 0,
                    "CurrentURI": notice_uri,
                    "CurrentURIMetaData": didl_metadata(notice_uri, "Peter Zhou"),
                },
            )
            soap_call(av_transport, "Play", {"InstanceID": 0, "Speed": 1})
            displayed_media = soap_call(
                av_transport, "GetMediaInfo", {"InstanceID": 0}
            )
            display_uri_verified = displayed_media.get("CurrentURI") == notice_uri
            if not display_uri_verified:
                raise ValidationError(
                    "DLNA renderer did not activate the Peter Zhou notice URI"
                )
            time.sleep(display_seconds)
        except ValidationError:
            failure = {"phase": "display", "code": "dlna_display_failed"}
        finally:
            if notice_uri_assigned:
                try:
                    soap_call(av_transport, "Stop", {"InstanceID": 0})
                except ValidationError:
                    cleanup_failures.append(
                        {"phase": "stop", "code": "dlna_stop_failed"}
                    )
                if restorable_previous_uri:
                    try:
                        soap_call(
                            av_transport,
                            "SetAVTransportURI",
                            {
                                "InstanceID": 0,
                                "CurrentURI": restorable_previous_uri,
                                "CurrentURIMetaData": previous_metadata,
                            },
                        )
                        if previous_state == "PLAYING":
                            soap_call(
                                av_transport,
                                "Play",
                                {"InstanceID": 0, "Speed": 1},
                            )
                            restore_status = "restored_playing"
                        else:
                            restore_status = "restored_uri"
                        temporary_uri_cleared = True
                    except ValidationError:
                        restore_status = "restore_failed"
                        cleanup_failures.append(
                            {"phase": "restore", "code": "dlna_restore_failed"}
                        )
                else:
                    try:
                        soap_call(
                            av_transport,
                            "SetAVTransportURI",
                            {
                                "InstanceID": 0,
                                "CurrentURI": "",
                                "CurrentURIMetaData": "",
                            },
                        )
                        cleared_media = soap_call(
                            av_transport, "GetMediaInfo", {"InstanceID": 0}
                        )
                        temporary_uri_cleared = not cleared_media.get("CurrentURI", "")
                    except ValidationError:
                        temporary_uri_cleared = False
                    if temporary_uri_cleared:
                        restore_status = "cleared_notice_uri"
                    else:
                        restore_status = "stopped_notice_uri_retained"
                        cleanup_reason = "renderer_rejects_empty_uri"
                try:
                    final_media = soap_call(
                        av_transport, "GetMediaInfo", {"InstanceID": 0}
                    )
                    final_transport = soap_call(
                        av_transport, "GetTransportInfo", {"InstanceID": 0}
                    )
                    temporary_uri_active = (
                        Path(urlparse(final_media.get("CurrentURI", "")).path).name
                        == NOTICE_FILE_NAME
                        and final_transport.get("CurrentTransportState")
                        in {"PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING"}
                    )
                    if temporary_uri_active:
                        soap_call(av_transport, "Stop", {"InstanceID": 0})
                        final_transport = soap_call(
                            av_transport, "GetTransportInfo", {"InstanceID": 0}
                        )
                        temporary_uri_active = final_transport.get(
                            "CurrentTransportState"
                        ) in {"PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING"}
                        if temporary_uri_active:
                            cleanup_failures.append(
                                {
                                    "phase": "final_verify",
                                    "code": "temporary_notice_still_active",
                                }
                            )
                except ValidationError:
                    cleanup_failures.append(
                        {"phase": "final_verify", "code": "dlna_final_verify_failed"}
                    )
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
    if failure is None and cleanup_failures:
        failure = {"phase": "cleanup", "code": "dlna_cleanup_failed"}
    result = {
        "schema_version": "dlna_notice_result.v1",
        "status": "failed" if failure else "verified",
        "friendly_name": renderer["friendly_name"],
        "state": state,
        "display_seconds": display_seconds,
        "display_uri_verified": display_uri_verified,
        "temporary_uri_cleared": temporary_uri_cleared,
        "temporary_uri_active": temporary_uri_active,
        "cleanup_reason": cleanup_reason,
        "cleanup_failures": cleanup_failures,
        "interrupted_current_playback": interrupted,
        "stale_notice_uri_detected": stale_notice_uri_detected,
        "previous_transport_state": previous_state,
        "restore_status": restore_status,
    }
    if failure is not None:
        result["failure"] = failure
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Probe or notify a DLNA television.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    probe = subparsers.add_parser("probe")
    probe.add_argument("--host", required=True)
    probe.add_argument("--description-url")
    probe.add_argument("--json", action="store_true")
    notify_parser = subparsers.add_parser("notify")
    notify_parser.add_argument("--host", required=True)
    notify_parser.add_argument("--description-url")
    notify_parser.add_argument("--state", choices=("locked", "unlocked"), required=True)
    notify_parser.add_argument("--display-seconds", type=int, required=True)
    notify_parser.add_argument(
        "--message",
        default="今天新增掌握分已达标，休息一下也别忘了回来继续挑战。",
    )
    notify_parser.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "probe":
            payload = resolve_renderer(
                args.host,
                args.description_url,
                query_protocols=True,
            )
        else:
            payload = notify(
                args.host,
                args.state,
                args.display_seconds,
                args.message,
                args.description_url,
            )
    except ValidationError as exc:
        print(f"dlna-notice: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
