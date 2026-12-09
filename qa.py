"""統計資料 AI 智慧問答引擎（POC）。

流程：① 檢索相關統計表 → ② AI 解析問題（只能從表內既有列名/欄名挑選）
      → ③ 程式查詢與計算數值 → ④ AI 撰寫回答 → ⑤ 程式驗證回答中每個數字皆有來源
"""
import os
import re
import sqlite3
import sys
import time

import llm

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stat.db')
CONTACT = '新北市政府主計處（電話 (02)2960-3456）'
SYNONYMS = {'女性': '女', '男性': '男', '公務員': '公務人員', '醫院': '衛生醫療機構', '學校': '公立學校',
            '老師': '教師', '育嬰假': '育嬰留職停薪', '學歷': '教育程度', '歲數': '年齡'}


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def catalog():
    con = db()
    out = []
    for t in con.execute('select * from tables'):
        rows = [r[0] for r in con.execute('select distinct row from cells where uid=? order by rowid', (t['uid'],))]
        cols = [r[0] for r in con.execute('select distinct col from cells where uid=? order by rowid', (t['uid'],))]
        out.append({**dict(t), 'rows': rows, 'cols': cols, 'scope': scope_of(t['notes'])})
    return out


def scope_of(notes):
    """自編製說明擷取類別定義（如「衛生醫療機構類別含市立聯合醫院…」），供 AI 將口語名稱對應到表名。
    不放「統計範圍及對象」整句：其「正式職員」等字眼會讓 AI 誤把表內既有列（如政務人員）判為範圍外。"""
    lines = [re.sub(r'^（[一二三四五六七八九十]+）', '', l.strip()) for l in (notes or '').splitlines()]
    return '；'.join(l for l in lines if '類別含' in l)


CATALOG = catalog()


# ① 檢索：以字元二元組重疊度為表打分（表數增加時可換成向量檢索）
def bigrams(s):
    return {s[i:i + 2] for i in range(len(s) - 1)}


def retrieve(q, k=3):
    for a, b in SYNONYMS.items():
        q = q.replace(a, b)
    qb = bigrams(q)
    scored = []
    for t in CATALOG:
        title_hit = len(qb & bigrams(t['title']))
        label_hit = len(qb & bigrams(''.join(t['rows'] + t['cols'])))
        scored.append((title_hit * 3 + label_hit, t))
    scored.sort(key=lambda x: -x[0])
    return [t for s, t in scored[:k] if s > 0]


# ② AI 解析
PLAN_SYS = """你是新北市政府統計資料查詢助理的「問題解析」模組。
根據使用者問題與候選統計表，輸出 JSON，不得自行產生任何統計數值。
格式：
{"type": "data" | "definition" | "out_of_scope",
 "uid": "表的 uid（type=data 或 definition 時必填）",
 "items": [{"row": "列名，必須逐字取自該表 rows", "col": "欄名，必須逐字取自該表 cols", "label": "給人看的簡短名稱"}],
 "calc": "none" | "sum" | "diff" | "share" | "max" | "min",
 "reason": "一句話說明判斷理由"}
規則：
- data：問數字。items 列出需要查的儲存格。全體人數用「合計」欄；沒有合計欄的表用「計」「男性」「女性」欄（已是各年齡組加總）。label 用口語名稱，如「女性公務人員」。
- calc：sum=加總 items；diff=第1項減第2項；share=第1項占第2項的百分比（第2項放分母，如總計）；max/min=找出 items 中最大/最小者；只查單一數值用 none。
- 問「比例、占多少%」用 share；問「哪一個最多」把所有候選列入 items 並用 max。
- definition：問統計範圍、定義、包含哪些對象、資料來源、統計時間等。每張表都附有編製說明（含統計範圍、統計時間、分類標準及 rows/cols 中各項目的名詞定義），雖未列在上方，問到表中項目的定義時仍應判為 definition 並填 uid，不可判為 out_of_scope。
- out_of_scope：候選表都無法回答（例如其他縣市、其他年度、表中沒有的項目），不要勉強對應。
- 問題中提到的機關名稱與表名不同時，參考各表「類別定義」：若該機關包含在某表類別定義內，即用該表回答；類別定義明載「不含」的機關才判為 out_of_scope。rows 中已有的項目一律可查，不受類別定義限制。
- 本資料庫所有表都只有民國114年資料。"""


def plan(q, cands):
    desc = '\n\n'.join(
        f"uid={t['uid']}｜{t['title']}（{t['year']}年，單位：{t['unit']}）\n"
        + (f"類別定義: {t['scope']}\n" if t['scope'] else '') + f"rows: {t['rows']}\ncols: {t['cols']}"
        for t in cands)
    return llm.chat(PLAN_SYS, f'候選統計表：\n{desc}\n\n使用者問題：{q}', as_json=True)


# ③ 程式取數與計算
def fmt(v):
    if abs(v - round(v)) < 1e-9:
        return f'{int(round(v)):,}'
    return f'{v:,.2f}'.rstrip('0').rstrip('.')


def compute(p):
    t = next((t for t in CATALOG if t['uid'] == p.get('uid')), None)
    if t is None:
        raise ValueError(f"AI 選了不存在的表：{p.get('uid')}")
    con = db()
    facts, vals = [], []
    for it in p.get('items', []):
        if it['row'] not in t['rows'] or it['col'] not in t['cols']:
            raise ValueError(f"AI 選了表內不存在的列/欄：{it['row']} / {it['col']}")
        r = con.execute('select value from cells where uid=? and row=? and col=?',
                        (t['uid'], it['row'], it['col'])).fetchone()
        if r is None:
            raise ValueError(f"查無儲存格：{it['row']} / {it['col']}")
        label = it.get('label') or f"{it['row']}／{it['col']}"
        unit = '歲' if '平均(歲)' in it['col'] else t['unit']
        vals.append((label, r[0]))
        facts.append((label, fmt(r[0]), unit))
    calc = p.get('calc', 'none')
    # 防呆：計算所需的項目數不足（如問比例卻只選了分子）時，不硬給答案
    # 差距、比例一定要兩項；加總、最大／最小只選一項時就是該值本身，照常回答
    need = {'diff': 2, 'share': 2}.get(calc, 1)
    if len(vals) < need:
        raise ValueError(f'計算「{calc}」需要至少 {need} 個項目，AI 只選了 {len(vals)} 個')
    if calc == 'share' and not vals[1][1]:
        raise ValueError(f'比例的分母「{vals[1][0]}」為 0，無法計算')
    if calc == 'sum' and len(vals) > 1:
        facts.append(('加總', fmt(sum(v for _, v in vals)), t['unit']))
    elif calc == 'diff' and len(vals) >= 2:
        facts.append((f'{vals[0][0]} 減 {vals[1][0]}', fmt(vals[0][1] - vals[1][1]), t['unit']))
    elif calc == 'share' and len(vals) >= 2 and vals[1][1]:
        facts.append((f'{vals[0][0]} 占 {vals[1][0]} 比例', f'{vals[0][1] / vals[1][1] * 100:.2f}', '%'))
    elif calc in ('max', 'min') and vals:
        lab, v = (max if calc == 'max' else min)(vals, key=lambda x: x[1])
        facts.append(('最大者' if calc == 'max' else '最小者', f'{lab}（{fmt(v)}）', t['unit']))
    return t, facts


# ④ AI 撰寫回答
WRITE_SYS = """你是新北市政府統計資料查詢助理。請依「查詢結果」用繁體中文回答使用者，2~3句即可。
嚴格規則：
- 只能使用查詢結果中出現的數字，必須逐字照抄（含千分位逗號與小數），不得自行計算、四捨五入或補充其他數字。
- 用一般民眾看得懂的說法，不要照抄「總計-女／合計」這類資料表內部欄名。
- 不要寫資料來源，系統會自動附上。
- 不要加入推測、評論或政策建議。"""


def write(q, t, facts):
    lines = '\n'.join(f'- {k}：{v} {u}' for k, v, u in facts)
    return llm.chat(WRITE_SYS, f"統計表：{t['title']}（民國{t['year']}年底）\n查詢結果：\n{lines}\n\n使用者問題：{q}")


# ⑤ 數字驗證：回答中的每個數字都必須出現在查詢結果、表名或期別中
NUM = re.compile(r'\d[\d,]*(?:\.\d+)?')


def nums(s):
    return {n.replace(',', '').rstrip('.') for n in NUM.findall(s)}


def verify(answer, t, facts):
    allowed = nums(' '.join(f'{k} {v}' for k, v, _ in facts)) | nums(t['title']) | {str(t['year'])}
    bad = sorted(nums(answer) - allowed)
    return not bad, bad


def template(t, facts):
    return '；'.join(f'{k}為 {v} {u}'.strip() for k, v, u in facts) + '。'


def answer(q):
    log, t0 = [], time.time()

    def step(name, detail):
        log.append((name, detail, round(time.time() - t0, 1)))

    cands = retrieve(q)
    step('檢索統計表', '、'.join(t['title'] for t in cands) or '無相關統計表')
    if not cands:
        return dict(kind='out_of_scope', text=f'目前資料庫中查無相關統計資料，請洽{CONTACT}。', log=log)
    p = plan(q, cands)
    if p.get('type') == 'out_of_scope':
        # 輕量模型偶爾把查得到的題目誤判為查無資料；拒答前再獨立解析一次，兩次都拒答才拒答
        step('AI 解析問題', f"第 1 次判為查無資料（{p.get('reason', '')}），再確認一次")
        p2 = plan(q, cands)
        if p2.get('type') != 'out_of_scope':
            p = p2
    step('AI 解析問題', f"類型={p.get('type')}；{p.get('reason', '')}")

    if p.get('type') == 'out_of_scope':
        return dict(kind='out_of_scope', text=f'目前資料庫中查無可回答此問題的統計資料，請洽{CONTACT}。', log=log, plan=p)

    if p.get('type') == 'definition':
        t = next((t for t in CATALOG if t['uid'] == p.get('uid')), cands[0])
        res = llm.chat('你是新北市政府統計資料查詢助理。只能依據提供的「編製說明」用繁體中文回答。'
                       '先逐條檢查說明中每一項（含括號內的補充文字），再作答。輸出 JSON：'
                       '{"quote": "說明中支持答案的原文，逐字照抄；找不到則為空字串", "answer": "2~3句回答"}',
                       f"編製說明（{t['title']}）：\n{t['notes']}\n\n使用者問題：{q}", as_json=True)
        quote, text = res.get('quote', '').strip(), res.get('answer', '').strip()
        # 引用驗證：原文須真的出現在編製說明中，否則不採信
        found = bool(quote) and re.sub(r'\s', '', quote) in re.sub(r'\s', '', t['notes'])
        step('AI 依編製說明回答', f"{t['title']}；引用原文{'已核對' if found else '未找到'}")
        if not found:
            text = f'編製說明未載明此項內容，請洽{CONTACT}。'
        else:
            text += f'\n\n（編製說明原文：「{quote}」）'
        return dict(kind='definition', text=text, table=t, log=log, plan=p)

    try:
        t, facts = compute(p)
    except ValueError as e:
        step('程式查詢', f'失敗：{e}')
        return dict(kind='error', text=f'系統無法確定要查詢的資料（{e}），請換個方式提問或洽{CONTACT}。', log=log, plan=p)
    step('程式查詢與計算', '；'.join(f'{k}={v}' for k, v, _ in facts))

    text = write(q, t, facts)
    ok, bad = verify(text, t, facts)
    step('數字驗證', '通過' if ok else f'未通過，出現無來源數字 {bad}，改用範本回答')
    if not ok:
        text = template(t, facts)
    return dict(kind='data', text=text, table=t, facts=facts, verified=ok, rejected=None if ok else bad, log=log, plan=p)


def source_line(t):
    return f"資料來源：{t['title']}（民國{t['year']}年底，表號 {t['code']}），新北市政府人事處；{t['url']}"


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    q = ' '.join(sys.argv[1:]) or '新北市行政機關女性公務人員有多少人？'
    r = answer(q)
    for name, detail, sec in r['log']:
        print(f'[{sec:>5}s] {name}：{detail}')
    print('\n' + r['text'])
    if r.get('table'):
        print(source_line(r['table']))
