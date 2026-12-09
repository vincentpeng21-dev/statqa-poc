"""把新北市統計資訊網下載的 ODS 報表轉成可查詢的 SQLite 資料庫。

cells  ：每個儲存格一筆（表、列、欄、數值）
tables ：每張表的名稱、期別、單位、表號、編製說明
"""
import glob
import os
import re
import sqlite3
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
DB = os.path.join(BASE, 'stat.db')
SOURCE_URL = 'https://oas.bas.ntpc.gov.tw/NTPCTRWD/NewPage/DownloadHandler.aspx?ln=SDB_ReportStateDataF&uid={uid}'


def clean(s):
    """去掉 (1) 序號與全形/半形空白。"""
    if pd.isna(s):
        return None
    s = re.sub(r'^\(\d+\)', '', str(s))
    return re.sub(r'[\s　]+', '', s) or None


def is_num(v):
    return isinstance(v, (int, float)) and not pd.isna(v)


def parse(path):
    m = re.search(r't(\d+)\.ods$', os.path.basename(path))
    # 官網下載檔名為 t<uid>.ods；手動改過名的檔案以檔名當代號（此時沒有官網連結）
    uid = m.group(1) if m else os.path.splitext(os.path.basename(path))[0]
    sheets = pd.read_excel(path, engine='odf', header=None, sheet_name=None)
    d = next(iter(sheets.values()))  # 第一頁為報表本體

    # 表名、期別、單位、表號
    flat = [(r, c, str(v)) for r, row in d.iterrows() for c, v in row.items() if pd.notna(v)]
    title = next(v for r, c, v in flat if r < 6 and c == 0 and v.startswith('新北市'))
    year = int(re.search(r'中華民國(\d+)年', next(v for r, c, v in flat if '中華民國' in v)).group(1))
    unit = next((v.replace('單位：', '') for r, c, v in flat if v.startswith('單位')), '')
    code = next(v.strip() for r, c, v in flat if re.fullmatch(r'\s*\d{5}-\d{2}-\d{2}-\d', v))

    # 表頭：「項目別」所在列為上層表頭，與第一筆資料列之間若隔一列則為子表頭
    first = next(r for r in range(len(d)) if is_num(d.iat[r, 1]))
    head = next(r for r in range(first) if re.match(r'(項|.*年齡別)', clean(d.iat[r, 0]) or ''))
    top = d.iloc[head]
    sub = d.iloc[head + 1] if first - head == 2 else pd.Series([None] * d.shape[1])
    top_ff = top.ffill()
    cols = {}
    for c in range(1, d.shape[1]):
        t, s = clean(top_ff[c]), clean(sub[c])
        if t is None and s is None:
            continue
        if s:  # 有子表頭，如「研究所-博士」「20-29歲-女性」
            cols[c] = f'{t}-{s}' if t and t != s else s
        else:
            cols[c] = clean(top[c]) or t
    # 資料列
    rows = []
    for r in range(first, len(d)):
        lab = clean(d.iat[r, 0])
        if lab is None or lab.startswith('填表'):
            break
        rows.append((r, lab))
    # 重複列名（如男、女、簡任）前面加上最近一個不重複的上層列名
    counts = pd.Series([l for _, l in rows]).value_counts()
    cells, parent = [], None
    for r, lab in rows:
        if counts[lab] == 1:
            parent, name = lab, lab
        else:
            name = f'{parent}-{lab}'
        filled = [c for c in cols if is_num(d.iat[r, c])]
        # 只填在最前面幾格的列（如「參訓人次」只有計/男/女），不屬於上層表頭的分組
        partial = len(cols) > 3 and filled and max(filled) <= 3 and clean(sub[1])
        for c in filled:
            cn = clean(sub[c]) if partial else cols[c]
            cells.append((uid, name, cn, float(d.iat[r, c])))
        # 無「合計」欄的表（如請假表只有各年齡組），由程式加總出計／男性／女性全體數（衍生欄）
        if not partial and '合計' not in cols.values() and filled:
            for s in ('計', '男性', '女性'):
                parts = [d.iat[r, c] for c in filled if cols[c].endswith(f'-{s}')]
                if parts:
                    cells.append((uid, name, s, float(sum(parts))))

    # 編製說明
    note_sheet = next((s for n, s in sheets.items() if '說明' in n), None)
    if note_sheet is not None:
        notes = '\n'.join(''.join(str(v).strip() for v in row if pd.notna(v)) for row in note_sheet.itertuples(index=False))
    else:
        notes = ''
    return dict(uid=uid, code=code, title=title, year=year, unit=unit, notes=notes.strip(),
                url=SOURCE_URL.format(uid=uid) if m else ''), cells, [l for _, l in rows], list(cols.values())


def main():
    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)
    con.execute('create table tables(uid text primary key, code, title, year int, unit, notes, url)')
    con.execute('create table cells(uid, row, col, value real)')
    ok, failed, seen = 0, [], {}
    for f in sorted(glob.glob(os.path.join(DATA, '*.ods'))):  # t<uid>.ods 排序在前，重複時優先保留
        try:
            meta, cells, rows, cols = parse(f)
            if not cells:
                raise ValueError('沒有解析出任何數值')
            key = (meta['code'], meta['year'])
            if key in seen:
                print(f"  略過重複報表 {os.path.basename(f)}（與 {seen[key]} 相同表號與年度）")
                continue
            seen[key] = os.path.basename(f)
            con.execute('insert into tables values(:uid,:code,:title,:year,:unit,:notes,:url)', meta)
        except Exception as e:  # 單張格式不符就跳過，不讓整批失敗
            failed.append((os.path.basename(f), f'{type(e).__name__}：{e}'))
            continue
        con.executemany('insert into cells values(?,?,?,?)', cells)
        ok += 1
        print(f"{meta['title']}（{meta['year']}年）：{len(cells)} 格；欄：{cols}")
    con.execute('create index idx_cells on cells(uid, row, col)')  # 表多時查詢與啟動才不會變慢
    con.commit()
    print(f'\n成功 {ok} 張，失敗 {len(failed)} 張')
    if failed:
        with open(os.path.join(BASE, 'build_failed.txt'), 'w', encoding='utf-8') as fp:
            fp.writelines(f'{n}\t{e}\n' for n, e in failed)
        for n, e in failed:
            print(f'  ✘ {n}：{e}')
        print('失敗清單已存到 build_failed.txt')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
