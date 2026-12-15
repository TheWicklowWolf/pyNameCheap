import ipaddress
import logging
import os
import re
import signal
import sys
import threading
import time
from urllib.parse import quote, quote_plus

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logging.basicConfig(level=os.environ.get("log_level", "INFO").upper(), format="%(levelname)s: %(message)s")
logger = logging.getLogger()

app_name_text = os.path.basename(__file__).replace(".py", "")
release_version = os.environ.get("RELEASE_VERSION", "unknown")
logger.info(f"{'*' * 50}\n")
logger.info(f"{app_name_text} Version: {release_version}\n")
logger.info(f"{'*' * 50}")

api_endpoints = ["https://api.ipify.org", "https://wtfismyip.com/text"]
update_url = "https://dynamicdns.park-your-domain.com/update"
domain = os.environ.get("domain", "").strip()
hosts = [h.strip() for h in os.environ.get("hosts", "").split(",") if h.strip()]
ddns_password = os.environ.get("ddns_password", "").strip()
refresh_interval = float(os.environ.get("refresh_interval", 600))
force_update_interval = float(os.environ.get("force_update_interval", 86400))  # resend an unchanged IP after this long, 0 = every cycle
heartbeat_interval = float(os.environ.get("heartbeat_interval", 3600))  # seconds between "still checking" log lines, 0 = every check

session = requests.Session()  # retries transient Namecheap errors
session.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=0.5, status_forcelist=(500, 502, 503, 504))))
synced = {}  # host -> (ip, time.monotonic()) of its last successful update
stop = threading.Event()


class Redact(logging.Filter):
    """requests prints full URLs in errors and the DDNS password is in the URL, so hide it."""

    def __init__(self, secret):
        super().__init__()
        self.forms = sorted({secret, quote(secret), quote(secret, safe=""), quote_plus(secret)}, key=len, reverse=True)

    def filter(self, record):
        message = record.getMessage()
        for form in self.forms:
            message = message.replace(form, "***")
        record.msg, record.args = message, ()
        return True


def get_public_ip(api_endpoint):
    try:
        ip = ipaddress.IPv4Address(requests.get(api_endpoint, timeout=5).text.strip())  # Namecheap DDNS is IPv4 only
        if not ip.is_global:
            raise ValueError(f"{ip} is not a public address")
        logger.debug(f"Found IP Address: {ip} from {api_endpoint}")
        return str(ip)
    except Exception as e:
        logger.error(f"Error getting public IP from {api_endpoint}, Error: {e}")
        return None


def get_error(body):
    """Namecheap replies HTTP 200 even on failure, the verdict is in the XML. Returns None on success."""
    err_count = re.search(r"<ErrCount>\s*(\d+)\s*</ErrCount>", body)
    if not err_count:
        return "Unexpected response from Namecheap"
    if int(err_count.group(1)) == 0:
        return None
    message = re.search(r"<ResponseString>(.*?)</ResponseString>", body, re.S)
    message = message.group(1).lower() if message else ""
    for text, error in (("a record not found", "Wrong Sub Domain Name"), ("password", "Wrong DDNS Password"), ("domain name(s)", "Wrong Domain Name")):
        if text in message:
            return error
    return "Unknown Error"


def is_current(host, ip):
    last_ip, last_time = synced.get(host, (None, 0))
    return bool(ip) and ip == last_ip and time.monotonic() - last_time < force_update_interval


def update_dynamic_dns(ip):
    for host in hosts:
        if is_current(host, ip):
            continue
        synced.pop(host, None)  # unknown until this update succeeds
        try:
            params = {"host": host, "domain": domain, "password": ddns_password, "ip": ip or ""}
            req = session.get(update_url, params=params, timeout=5)

            if req.status_code != 200:
                logger.error(f"Failed to update Dynamic Address for {host}.{domain}, HTTP Status Code: {req.status_code}")
            elif error := get_error(req.text):
                logger.error(f"{error} for {host}.{domain}")
            else:
                logger.info(f"Dynamic Address update successful for {host}.{domain}")
                if ip:
                    synced[host] = (ip, time.monotonic())

        except Exception as e:
            logger.error(f"Error updating Dynamic Address for {host}.{domain}: {e}")


if __name__ == "__main__":
    missing = [name for name, value in (("domain", domain), ("hosts", hosts), ("ddns_password", ddns_password)) if not value]
    if missing:
        sys.exit(f"Missing required environment variable(s): {', '.join(missing)}")

    for handler in logging.getLogger().handlers:
        handler.addFilter(Redact(ddns_password))
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())  # lets `docker stop` exit immediately

    last_ip, last_report, checks = None, time.monotonic(), 0
    while not stop.is_set():
        logger.debug("Getting IP Address")
        ip = next((ip for api in api_endpoints if (ip := get_public_ip(api)) is not None), None)
        if not ip:
            logger.warning("No valid IP Address Found, letting it be obtained automatically")
        elif ip != last_ip:
            logger.info(f"Public IP is {ip}" + (f" (was {last_ip})" if last_ip else ""))
            last_ip = ip

        update_dynamic_dns(ip)

        checks += 1
        if time.monotonic() - last_report >= heartbeat_interval:
            logger.info(f"Still checking: {checks} checks since last report, current IP {last_ip or 'unknown'}")
            last_report, checks = time.monotonic(), 0
        logger.debug(f"Sleeping for {refresh_interval} seconds")
        stop.wait(refresh_interval)
