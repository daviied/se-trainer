#!/bin/sh
# Downloads front-end libraries into public/vendor (run at Docker build or locally).
set -e
D="${1:-public/vendor}"
mkdir -p "$D"
J=https://cdn.jsdelivr.net/npm
get() { curl -fsSL "$1" -o "$D/$2"; }
get $J/chart.js@4.4.7/dist/chart.umd.js chart.umd.js
get $J/jspreadsheet-ce@4.13.4/dist/index.js jspreadsheet.js
get $J/jspreadsheet-ce@4.13.4/dist/jspreadsheet.css jspreadsheet.css
get $J/jsuites@4.17.7/dist/jsuites.js jsuites.js
get $J/jsuites@4.17.7/dist/jsuites.css jsuites.css
get $J/jodit@4.2.47/es2021/jodit.fat.min.js jodit.min.js
get $J/jodit@4.2.47/es2021/jodit.fat.min.css jodit.min.css
get $J/marked@15.0.6/marked.min.js marked.min.js
get $J/dompurify@3.2.4/dist/purify.min.js purify.min.js
get $J/mammoth@1.9.0/mammoth.browser.min.js mammoth.browser.min.js
get https://cdn.sheetjs.com/xlsx-0.20.3/package/dist/xlsx.full.min.js xlsx.full.min.js
echo "vendor files in $D"
