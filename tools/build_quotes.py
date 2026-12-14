#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""한강뷰 사무실(office/index.html) 1차 폴백 시세 파일(office/quotes.json) 생성기.

  python3 tools/build_quotes.py            # 유니버스 전체(260종목) → office/quotes.json
  python3 tools/build_quotes.py --codes 035420,005930
  python3 tools/build_quotes.py --2h-only  # 네이버 조회 없이 2시간봉 CSV 집계만

데이터 출처
  1차: 네이버 금융 일봉 60개(fchart.stock.naver.com) — 공식 종가·시고저·거래량
  2차: work/harmonic-trading/data/2h/{code}.csv (2시간봉) → 일봉으로 집계
       · 2시간봉은 15:00~15:30 동시호가가 빠져 있어 종가가 공식 종가와 조금 다를 수 있다.

산출 필드(종목별, 키를 짧게 쓴다)
  n 이름 · d 기준일 · c 종가 · pc 전일 종가 · chg 등락률(%) · o/h/l 시고저
  v 거래량 · vx 거래량 배수(직전 20일 평균 대비) · atr ATR14 · atrp ATR/종가(%)
  hi20/lo20 최근 20일 고점/저점 · ma20 20일 이동평균 · src 출처(naver|2h)
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import os
import re
import sys
import time
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # haetsal-office-deploy
WS = os.path.dirname(BASE)                                                   # work
UNIVERSE = os.path.join(WS, 'wyckoff', 'universe.json')
BARS2H = os.path.join(WS, 'harmonic-trading', 'data', '2h')
PORTFOLIO = os.path.join(WS, 'harmonic-trading', 'state', 'portfolio.json')
MARKET = os.path.join(WS, 'wyckoff', 'market.json')
OUT = os.path.join(BASE, 'office', 'quotes.json')

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0 Safari/537.36')
FCHART = ('https://fchart.stock.naver.com/sise.nhn?symbol={code}'
          '&timeframe=day&count=60&requestType=0')
ITEM = re.compile(r'data="(\d{8})\|([\d.]+)\|([\d.]+)\|([\d.]+)\|([\d.]+)\|(\d+)"')
NAME = re.compile(r'<chartdata[^>]*symbol="(\d{6})"[^>]*name="([^"]*)"')

# 유니버스(시총 상위 260)에 없는, 종목명으로 자주 부르는 종목. 페이지 STOCK_MAP과 같은 목록이어야 한다.
EXTRA = [('007310', '\uc624\ub69c\uae30', 'KOSPI'), ('139480', '\uc774\ub9c8\ud2b8', 'KOSPI'),
         ('007070', 'GS\ub9ac\ud14c\uc77c', 'KOSPI'), ('103140', '\ud48d\uc0b0', 'KOSPI'),
         ('069620', '\ub300\uc6c5\uc81c\uc57d', 'KOSDAQ'), ('006280', 'GC\ub179\uc2ed\uc790', 'KOSPI'),
         ('237880', '\ud074\ub9ac\uc624', 'KOSDAQ'), ('000080', '\ud558\uc774\ud2b8\uc9c4\ub85c', 'KOSPI'),
         ('005300', '\ub86f\ub370\uce60\uc131', 'KOSPI')]


def naver_daily(code, tries=3):
    """([(date, open, high, low, close, volume)], name) 오래된 → 최신. 실패는 None."""
    url = FCHART.format(code=code)
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                txt = r.read().decode('euc-kr', 'replace')
            rows = []
            for m in ITEM.finditer(txt):
                d, o, h, l, c, v = m.groups()
                rows.append((d, float(o), float(h), float(l), float(c), int(v)))
            if len(rows) >= 20:
                nm = NAME.search(txt)
                return rows, (nm.group(2) if nm else None)
            last = RuntimeError(f'rows={len(rows)}')
        except Exception as e:                    # noqa: BLE001
            last = e
        time.sleep(0.5 + 0.7 * k)
    print(f'  ! naver 실패 {code}: {last}', file=sys.stderr)
    return None


def bars_from_2h(code):
    """2시간봉 CSV → 일봉 집계. 오래된 → 최신."""
    p = os.path.join(BARS2H, code + '.csv')
    if not os.path.exists(p):
        return None
    days = {}
    with open(p, encoding='utf-8') as f:
        head = f.readline()
        if 'date' not in head:
            f.seek(0)
        for line in f:
            parts = line.rstrip('\n').split(',')
            if len(parts) < 6 or not parts[0]:
                continue
            stamp = parts[0]                                   # 2026-12-14 09:00
            day = stamp[:10]
            try:
                o, h, l, c, v = (float(parts[1]), float(parts[2]),
                                 float(parts[3]), float(parts[4]), float(parts[5]))
            except ValueError:
                continue
            g = days.setdefault(day, dict(o=o, h=h, l=l, c=c, v=0.0))
            g['h'] = max(g['h'], h)
            g['l'] = min(g['l'], l)
            g['c'] = c
            g['v'] += v
    rows = [(d.replace('-', ''), g['o'], g['h'], g['l'], g['c'], int(g['v']))
            for d, g in sorted(days.items())]
    return rows if len(rows) >= 20 else None


def metrics(rows, name, src, market=''):
    """일봉 list → quotes.json 종목 레코드."""
    if not rows or len(rows) < 15:
        return None
    closes = [r[4] for r in rows]
    vols = [r[5] for r in rows]
    last = rows[-1]
    d, o, h, l, c, v = last
    pc = rows[-2][4]
    trs = []
    for i in range(1, len(rows)):
        _, _, hh, ll, cc, _ = rows[i]
        pcl = rows[i - 1][4]
        trs.append(max(hh - ll, abs(hh - pcl), abs(ll - pcl)))
    atr = sum(trs[-14:]) / 14 if len(trs) >= 14 else (sum(trs) / len(trs) if trs else 0)
    prior20 = rows[:-1][-20:]
    base_vol = (sum(x[5] for x in prior20) / len(prior20)) if prior20 else 0
    w20 = rows[-20:]
    rec = dict(
        n=name, mkt=market,
        d=f'{d[:4]}-{d[4:6]}-{d[6:]}',
        c=round(c, 2), pc=round(pc, 2),
        chg=round((c - pc) / pc * 100, 2) if pc else 0,
        o=round(o, 2), h=round(h, 2), l=round(l, 2),
        v=int(v), vx=round(v / base_vol, 2) if base_vol else None,
        atr=round(atr, 1), atrp=round(atr / c * 100, 2) if c else 0,
        hi20=round(max(x[2] for x in w20), 2), lo20=round(min(x[3] for x in w20), 2),
        ma20=round(sum(x[4] for x in w20) / len(w20), 1),
        src=src,
    )
    return rec


def load_universe():
    with open(UNIVERSE, encoding='utf-8') as f:
        uni = json.load(f)
    out = []
    for u in uni:
        if u.get('type', 'stock') != 'stock':
            continue
        out.append(u)
    have = {u['code'] for u in out}
    for code, name, market in EXTRA:
        if code not in have:
            out.append(dict(code=code, name=name, market=market))
    return out


def load_positions():
    try:
        with open(PORTFOLIO, encoding='utf-8') as f:
            p = json.load(f)
    except Exception:                             # noqa: BLE001
        return []
    out = []
    for pos in p.get('positions') or []:
        out.append(dict(code=str(pos.get('code')), name=pos.get('name'),
                        qty=pos.get('qty'), avg=pos.get('entry_price'),
                        stop=pos.get('stop'), t1=pos.get('t1'), t2=pos.get('t2')))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--codes', default=None, help='쉼표 구분 코드만')
    ap.add_argument('--2h-only', action='store_true', dest='h2only')
    ap.add_argument('--workers', type=int, default=6)
    args = ap.parse_args()

    uni = load_universe()
    if args.codes:
        keep = {x.strip() for x in args.codes.split(',')}
        uni = [u for u in uni if u['code'] in keep]

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    t0 = time.time()
    recs = {}
    srcs = {'naver': 0, '2h': 0, 'none': 0}

    def one(u):
        code, name = u['code'], u['name']
        got = None if args.h2only else naver_daily(code)
        src = 'naver'
        if got:
            rows, nm = got
            name = nm or name          # 네이버가 준 종목명을 우선(유니버스 표기와 다를 수 있다)
        else:
            rows = bars_from_2h(code)
            src = '2h'
        rec = metrics(rows, name, src, u.get('market', '')) if rows else None
        return code, name, rec, (src if rec else 'none')

    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, (code, name, rec, src) in enumerate(ex.map(one, uni), 1):
            srcs[src] += 1
            if rec:
                recs[code] = rec
            if i % 40 == 0:
                print(f'  {i}/{len(uni)} …', flush=True)

    market = {}
    try:
        with open(MARKET, encoding='utf-8') as f:
            market = json.load(f)
    except Exception:                             # noqa: BLE001
        pass

    dates = sorted({r['d'] for r in recs.values()})
    out = dict(
        as_of=dates[-1] if dates else None,
        built_at=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        elapsed_s=round(time.time() - t0, 1),
        count=len(recs),
        source_counts=srcs,
        market=market,
        positions=load_positions(),
        stocks=recs,
    )
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(tmp, OUT)
    print(f'완료 {len(recs)}/{len(uni)} (naver {srcs["naver"]} · 2h {srcs["2h"]} · 실패 {srcs["none"]}) '
          f'{out["elapsed_s"]}s · 기준일 {out["as_of"]} · {os.path.getsize(OUT) / 1024:.1f}KB → {OUT}')


if __name__ == '__main__':
    main()
