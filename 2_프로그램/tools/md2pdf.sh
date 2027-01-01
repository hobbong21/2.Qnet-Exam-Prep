#!/bin/bash
# 1_기획문서/*.md 를 같은 이름의 PDF로 만든다. md가 기준이고 PDF는 사본.
# 사용: md2pdf.sh          → md가 PDF보다 새로우면(또는 PDF가 없으면) 다시 만든다
#       md2pdf.sh --all    → 모두 다시 만든다
# 필요: pandoc, Google Chrome
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DOCS="$(cd "$HERE/../../1_기획문서" && pwd)"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
ALL="${1:-}"
n=0
for md in "$DOCS"/[0-9][0-9]_*.md; do
  pdf="${md%.md}.pdf"
  if [[ "$ALL" != "--all" && -f "$pdf" && "$pdf" -nt "$md" ]]; then continue; fi
  name="$(basename "${md%.md}")"
  html="$TMP/$name.html"
  (cd "$DOCS" && pandoc "$md" -f gfm -t html5 -s --metadata title="$name" --metadata pagetitle="$name" \
    -V title= --css "$HERE/pdf.css" --resource-path="$DOCS" --embed-resources -o "$html")
  # 문서끼리 링크는 PDF를 가리키게 (NN_제목.md → NN_제목.pdf)
  sed -E -i '' 's#href="([0-9][0-9]_[^"]*)\.md(\#[^"]*)?"#href="\1.pdf\2"#g' "$html"
  stamp="원본: $(basename "$md") · 변환 $(date '+%Y-%m-%d %H:%M')"
  sed -i '' "s#</body>#<div class=\"pdf-footer\">$stamp</div></body>#" "$html"
  "$CHROME" --headless=new --disable-gpu --no-pdf-header-footer --print-to-pdf="$pdf" "file://$html" >/dev/null 2>&1
  echo "PDF: $(basename "$pdf")"; n=$((n+1))
done
echo "만든 PDF ${n}건"
