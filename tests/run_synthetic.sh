#!/usr/bin/env bash
# Smoke test on synthetic data: every script must run end to end.
set -euo pipefail
cd "$(dirname "$0")"
python3 make_synthetic_data.py
CFG="$(pwd)/config_synthetic.json"
cd ../scripts
python3 calibration.py --config "$CFG" --bootstrap 200
python3 calibration.py --config "$CFG" --bootstrap 200 --endpoint-mode latent
python3 out_of_domain_sensitivity.py --config "$CFG" --bootstrap 200
python3 recall_audit.py --config "$CFG"
python3 figure3.py --config "$CFG" > /dev/null
echo "synthetic run OK"
