#!/bin/sh
# Downloads the public FDX Tax v6.6.0 sample documents from taxdataexchange.org (not redistributed here).
set -e
D="$(dirname "$0")/fixtures/tdx"; mkdir -p "$D"; cd "$D"
B=https://storage.googleapis.com/tax-data-exchange-resources-public/fdx-tax-660
curl -sfo json.zip $B/fdx-tax-statement-json/json1.zip && unzip -oq json.zip -d json
curl -sfo itd.zip $B/pdf-itd/itd.pdf3.zip && unzip -oq itd.zip -d itd
echo "samples in $D: $(ls json | wc -l) JSON, $(ls itd | wc -l) PDF"
