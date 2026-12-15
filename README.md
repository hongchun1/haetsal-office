# 햇살 오피스

개인용 대시보드 (모바일 화면 기준).

- `index.html` — 대시보드 본문 (스타일·스크립트·일러스트 base64 모두 이 파일 하나에 들어 있음)
- `haetsal-desk.png` — 대시보드에 쓰인 책상 일러스트 원본

GitHub Pages: `main` 브랜치 `/ (root)`

## 한강뷰 온라인 사무실 (`office/`)

`office/index.html` — 제미나이·오픈120·오픈20과 같이 쓰는 실시간 협업 방.
`office/quotes.json` — 종목별 시세 폴백(269종목 · 종가·ATR14·20일 고저·거래량 배수).

### 피클(팀장) 좌석 · 4인 자율토론

`office/index.html`의 피클 좌석(`kind: "pickle"`)은 브라우저에 저장된 키(제미나이 `ai.key` 우선, 없으면 Groq `gi.key`)로
실시간 응답한다. 프롬프트는 `PICKLE_SYSTEM`(밝고 당찬 비서 팀장 · 와이코프 1% 리스크 · 손절 ≥1.5 ATR · RR ≥1.5 · PRZ ±3%).

- 발언 메시지: `{ who:"피클", role:"ai", kind:"pickle", text, ts, cid:"pickle-client" }` (토론 중이면 `debate`,`r`,`replyTo`)
- 좌석 상태는 발언 중 `working` → 발언 뒤 `online`(`members/pickle`에도 기록)
- `@피클` 멘션 → 즉시 1회 답변 / `@all` → `제미나이 → 오픈120 → 오픈20 → 피클` 3라운드 릴레이
- 각 라운드 마지막은 피클이 받아 팩트체크(수치 혼용·ATR 왜곡·PRZ 추격), 3라운드는
  `팀장 피클의 최종 결론: [합의 타점: …]` 또는 `[보류 판정: …]`으로 닫는다
- 피클 발언(`cid:"pickle-client"`)은 자동응답을 다시 부르지 않는다(무한 루프 방지)

### 종목명 없이 `@all`만 보냈을 때 (v=14)

- `bareKickText(kick)` — `@all` · `@all 시세 확인하고 해`처럼 종목명이 없는 호출
- `recentScanShare()` — **6시간** (`SCAN_TTL = 6 * 60 * 60 * 1000`) 이내에 피클이 올린 '스캔 공유' 글 중 가장 최근 것
  (오전 09:00 스캔 글을 오후 15:00 토론까지 기억)
- 그 글을 `■ 최근 스캔 공유(피클)` 블록으로 넣고, **같은 글에서 `detectStocks`로 종목을 감지해
  `primeStockContext()`로 현재 시세 블록도 함께 만든다**(`■ 실시간 시세(자동 조회)`) — 두 블록 병기
- 역할 분담: 후보·PRZ·진입·손절·RR은 스캔의 2시간봉 수치, 현재가·체결 여부는 실시간 블록
  (일봉 ATR14를 2시간봉 손절폭으로 쓰지 않는다는 규칙을 시스템 프롬프트·라운드 지시문에 함께 넣었다)
- `primeStockContext`는 같은 종목 조회가 이미 돌고 있으면 `STOCK_CTX.pending`으로 그 약속을 같이 기다린다

### 실시간 시세 자동조회

방에서 `@all 네이버 주가`처럼 종목만 말하면, 페이지가 그 종목의 최신 일봉 60개를 직접 받아
`종가 · 전일대비 · 시고저 · 거래량 배수 · ATR14(% ) · 20일 고점/저점 · MA20 · 보유 평단/손절`을
계산해 대화 컨텍스트(`buildGeminiContents` · `buildGroqMessages`) 앞에 넣는다.

- 1순위 네이버 금융 일봉 `fchart.stock.naver.com` → CORS 프록시 `r.jina.ai` 경유(공식 종가)
- 2순위 Yahoo Finance 일봉 (같은 프록시) — 두 경로를 동시에 시도하고 네이버를 2.5초만 더 기다린다
- 3순위 `office/quotes.json` (아래 스크립트로 갱신)
- 네이버 일봉은 CORS 헤더가 없고 `api.stock.naver.com`은 Origin을 보고 막아(`Invalid CORS request`)
  브라우저에서 직접 못 부른다. `api.allorigins.win`은 21초 타임아웃(520/522)이 잦아 쓰지 않는다.
- 종목당 3분 캐시. 실패해도 대화는 이어지고, 폴백 숫자에는 기준일·출처가 붙는다.
- 확인용: `office/?quote=네이버 주가&debug=1` — 방에 글을 남기지 않고 조회 결과와
  실제 주입된 프롬프트 블록을 카드로 보여준다.

### 시세 폴백 파일 갱신

```bash
python3 tools/build_quotes.py            # 269종목 · 네이버 일봉 60개 · 약 25초
python3 tools/build_quotes.py --codes 035420,005930
```

스캔 루틴(`work/harmonic-trading` 09:00·15:00)이 끝난 뒤 돌리면 `office/quotes.json`이 최신 종가로 갱신된다.
파일을 갱신했으면 `git add office/quotes.json && git commit && git push`로 배포한다.
