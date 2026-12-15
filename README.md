# Overview

The Stellar Account Prometheus Exporter retrieves account(s)
balance and exposes it in prometheus format.

# Configuration

Configuration file path must be provided using the --config option.

The config file is yaml formatted file:
```
networks:
- name: pubnet                              # Human readable name
  horizon_url: https://horizon.example.com  # Horizon URL
  accounts:
  - account_id: ABC123XYZ     # Account ID
    account_name: Account one # Human readable description
  - account_id: DEF456ABC
    account_name: Account two
- name: testnet
  horizon_url: https://horizon-testnet.example.com
  accounts:
  - account_id: QWE789DEF
    account_name: Testnet test account
```

Optional settings:
```
cache_seconds: 10        # reuse the last result for this long (default 10), so
                         # scrapes cannot multiply requests to Horizon
horizon_timeout: 10      # connect and read timeout for each Horizon request
                         # (default 10)
networks:
- name: pubnet
  horizon_url: https://horizon.example.com
  headers:               # extra HTTP headers sent to Horizon, e.g. a provider API key
    x-token: YOUR_API_KEY
  accounts:
  - account_id: ABC123XYZ
    account_name: Account one
```

If your Horizon provider needs an API key, prefer `headers` over putting the
key in `horizon_url`. The exporter never returns or logs the full
`horizon_url`, but it is still safer to keep secrets out of URLs.

By default the exporter listens on port 9618 on all interfaces. This can be
changed using the --port and --bind switches or the "PORT" and "BIND_ADDRESS"
environment variables. Only Prometheus needs to reach this port.

# Exported data

For each account the following metrics are exported:
 * *stellar_account_balance*
 * *stellar_account_available_balance*
 * *stellar_account_buying_liabilities*
 * *stellar_account_selling_liabilities*
 * *stellar_account_num_sponsored*
 * *stellar_account_num_sponsoring*
 * *stellar_account_scrape_success*

Each metric has the following labels:
 * *network* - network name from the configuration file
 * *account_id* - account ID from the configuration file
 * *account_name* - account name, as per configuration file
 * *asset_type* - asset type

# Installing from pypi

To download/test package in pypi you can use venv:
```
python3 -m venv venv
. venv/bin/activate
```

Install:
```
python3 -m pip install stellar_account_prometheus_exporter
```

Run:
```
./venv/bin/stellar-account-prometheus-exporter --config /path/to/config.yaml
```

# Releasing new version

* ensure you bumped version number in setup.py. PyPi does not allow version reuse
* build new package:
```
python3 setup.py sdist bdist_wheel
```
* push to testpypi:
```
python3 -m twine upload --repository-url https://test.pypi.org/legacy/ dist/*
```
* test by installing the package (see above). If all good release:
```
python3 -m twine upload dist/*
```

# Docker and K8s version
Docker images are published to Docker Hub as `stellar/stellar-account-prometheus-exporter`.

The image installs the exporter from PyPI. To build it, give the PyPI version:
```
docker build --pull --build-arg VERSION=0.0.10 -t <your tag> .
```
