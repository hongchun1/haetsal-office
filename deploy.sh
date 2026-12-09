#!/usr/bin/env bash
# 저장소(hongchun1/haetsal-office)가 만들어진 뒤 이 폴더에서 실행하면 푸시까지 끝난다.
# 사용법: bash deploy.sh
set -euo pipefail

REPO="hongchun1/haetsal-office"
cd "$(dirname "$0")"

git config user.name "hongchun1"
git config user.email "362923620+hongchun1@users.noreply.github.com"

if [ ! -d .git ]; then
  git init -q -b main
fi

git add -A
git -c user.name="hongchun1" -c user.email="362923620+hongchun1@users.noreply.github.com" \
  commit -q -m "햇살 오피스 대시보드" || echo "변경 없음(이미 커밋됨)"

git remote remove origin 2>/dev/null || true
git remote add origin "https://github.com/${REPO}.git"
git push -u origin main

echo "--- Pages 활성화 시도 ---"
gh api -X POST "repos/${REPO}/pages" \
  -f build_type=legacy -f 'source[branch]=main' -f 'source[path]=/' 2>&1 || \
  echo "Pages API 실패(앱 권한 제한) → 사용자가 Settings > Pages 에서 main / (root) 선택 필요"
