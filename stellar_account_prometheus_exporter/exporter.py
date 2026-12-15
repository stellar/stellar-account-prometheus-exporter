#!/usr/bin/env python3
# vim: tabstop=4 expandtab shiftwidth=4

import argparse
import logging
import requests
import yaml
import threading
import time
from os import environ
from urllib.parse import urlsplit
import errno

# Prometheus client library
from prometheus_client import CollectorRegistry
from prometheus_client.core import Gauge
from prometheus_client.exposition import CONTENT_TYPE_LATEST, generate_latest


from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

# Initialize logger
logging.basicConfig(level=logging.ERROR)
logger = logging.getLogger("stellar-account-exporter")

parser = argparse.ArgumentParser(description='Exposes staller account balance to prometheus')
parser.add_argument('--port', type=int,
                    help='HTTP bind port. Defaults to PORT environment variable '
                         'or if not set to 9618',
                    default=int(environ.get('PORT', '9618')))
parser.add_argument('--bind', type=str,
                    help='HTTP bind address. Defaults to BIND_ADDRESS environment variable '
                         'or if not set to all interfaces',
                    default=environ.get('BIND_ADDRESS', ''))
parser.add_argument('--config', nargs='?',
                    help='Configuration file path',
                    default='/etc/prometheus/stellar-account-exporter.yaml',
                    type=argparse.FileType('r'))
args = parser.parse_args()
config = yaml.safe_load(args.config.read())

# Connect and read timeout for each Horizon request. If horizon_url resolves
# to several IPs, the connect timeout applies to each IP tried.
HORIZON_TIMEOUT = float(config.get("horizon_timeout", 10))
# Seconds to reuse the last result, so scrapes cannot fan out to Horizon
CACHE_SECONDS = float(config.get("cache_seconds", 10))


def redact_url(url):
    """Return only the scheme and host of a URL.

    Horizon provider URLs can carry an API key in the path, query or
    user:password part, so never log or return them in full.
    """
    try:
        parts = urlsplit(url)
        return "{}://{}".format(parts.scheme, parts.hostname or "")
    except ValueError:
        return "<invalid url>"


class _ThreadingSimpleServer(ThreadingMixIn, HTTPServer):
    """Thread per request HTTP server."""
    # Copied from prometheus client_python
    daemon_threads = True


class _Cache:
    lock = threading.Lock()
    expires = 0.0
    result = None


class StellarCoreHandler(BaseHTTPRequestHandler):
    # Drop clients that open a connection and never finish the request
    timeout = 10

    def log_message(self, format, *args):
        return

    def respond(self, code, body):
        self.send_response(code)
        self.send_header('Content-Type', CONTENT_TYPE_LATEST)
        self.end_headers()
        try:
            self.wfile.write(body)
        except IOError as e:
            if e.errno == errno.EPIPE:
                pass

    def do_GET(self):
        # One collection at a time, reused for CACHE_SECONDS, so the number
        # of Horizon requests does not grow with the number of scrapes.
        with _Cache.lock:
            if _Cache.result is None or time.monotonic() >= _Cache.expires:
                _Cache.result = self.collect()
                _Cache.expires = time.monotonic() + CACHE_SECONDS
            code, body = _Cache.result
        self.respond(code, body)

    def collect(self):
        """Query Horizon for every configured account.

        Returns (http status, response body). Error bodies never include
        horizon_url, which can hold a provider API key.
        """
        self.registry = CollectorRegistry()

        account_label_names = ["network", "account_id", "account_name"]
        m_num_sponsored = Gauge("stellar_account_num_sponsored", "Stellar core account number of sponsored entries",
                                account_label_names, registry=self.registry)
        m_num_sponsoring = Gauge("stellar_account_num_sponsoring", "Stellar core account number of sponsoring entries",
                                 account_label_names, registry=self.registry)

        m_account_exists = Gauge("stellar_account_scrape_success", "Indicates whether data was gathered successfully",
                                    account_label_names, registry=self.registry)

        balance_label_names = account_label_names + ["asset_type"]
        m_balance = Gauge("stellar_account_balance", "Stellar core account balance",
                          balance_label_names, registry=self.registry)
        m_buying_liabilities = Gauge("stellar_account_buying_liabilities", "Stellar core account buying liabilities",
                                     balance_label_names, registry=self.registry)
        m_selling_liabilities = Gauge("stellar_account_selling_liabilities", "Stellar core account selling liabilities",
                                      balance_label_names, registry=self.registry)
        m_available_balance = Gauge("stellar_account_available_balance", "Stellar core account available balance, i.e. the account balance exceding the minimum required balance of `(2 + subentry_count + num_sponsoring - num_sponsored) * 0.5 + liabilities.selling`",
                                    balance_label_names, registry=self.registry)

        for network in config["networks"]:
            missing = [k for k in ("name", "horizon_url", "accounts") if k not in network]
            if missing:
                return 500, 'Error - invalid network configuration: missing {}\n'.format(
                    ", ".join(missing)).encode('utf-8')
            headers = network.get("headers") or {}
            for account in network["accounts"]:
                missing = [k for k in ("account_id", "account_name") if k not in account]
                if missing:
                    return 500, 'Error - invalid account configuration in network {}: missing {}\n'.format(
                        network["name"], ", ".join(missing)).encode('utf-8')
                account_labels = [network["name"], account["account_id"], account["account_name"]]

                url = network["horizon_url"] + "/accounts/" + account["account_id"]
                try:
                    r = requests.get(url, headers=headers, timeout=HORIZON_TIMEOUT)
                except requests.RequestException as e:
                    logger.error("Error retrieving data for account {} from {}: {}".format(
                        account["account_id"], redact_url(url), type(e).__name__))
                    return 504, 'Error retrieving data for account {}\n'.format(
                        account["account_id"]).encode('utf-8')
                if not r.ok:
                    m_account_exists.labels(*account_labels).set(0)
                    logger.error("Error retrieving data for account {} from {}: HTTP {}".format(
                        account["account_id"], redact_url(url), r.status_code))
                    continue
                if "balances" not in r.json() or "subentry_count" not in r.json():
                    m_account_exists.labels(*account_labels).set(0)
                    logger.error("Error - no balances or subentry_count found for account {}".format(account["account_id"]))
                    continue

                m_num_sponsored.labels(*account_labels).set(r.json().get("num_sponsored", 0))
                m_num_sponsoring.labels(*account_labels).set(r.json().get("num_sponsoring", 0))

                m_account_exists.labels(*account_labels).set(1)

                for balance in r.json()["balances"]:
                    labels = [network["name"], account["account_id"], account["account_name"], balance["asset_type"]]

                    m_balance.labels(*labels).set(balance["balance"])
                    m_buying_liabilities.labels(*labels).set(balance["buying_liabilities"])
                    m_selling_liabilities.labels(*labels).set(balance["selling_liabilities"])

                    # ref: https://github.com/stellar/stellar-protocol/blob/a664806db12635ab4d49b3f006c8f1b578fba8d4/core/cap-0033.md#reserve-requirement
                    minimum_required_balance = float(balance["selling_liabilities"])
                    if balance["asset_type"] == "native":
                        minimum_required_balance += 0.5 * (2 + r.json()["subentry_count"] + r.json().get("num_sponsoring", 0) - r.json().get("num_sponsored", 0))
                    m_available_balance.labels(*labels).set(float(balance["balance"]) - minimum_required_balance)

        return 200, generate_latest(self.registry)


def main():
    httpd = _ThreadingSimpleServer((args.bind, args.port), StellarCoreHandler)
    t = threading.Thread(target=httpd.serve_forever)
    t.daemon = True
    t.start()
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
