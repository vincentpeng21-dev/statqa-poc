"""50 題測試集：標準答案由程式自資料庫計算，不手打數字。

用法：python eval.py            → 跑全部並輸出 results.json、results.md
      python eval.py 1 5        → 只跑第 1~5 題
"""
import json
import os
import sys
import time

import llm
import qa

A, E, HA, HE, SA, SE, L = '480756', '480757', '480758', '480759', '480760', '480761', '480766'
AGES = ['19以下', '20-24', '25-29', '30-34', '35-39', '40-44', '45-49', '50-54', '55-59', '60-64', '65以上']
LAGES = ['20歲以下', '20-29歲', '30-39歲', '40-49歲', '50-59歲', '60歲以上']
EDU = ['研究所-計', '大學畢業(含軍警校有學位者)', '專科畢業', '高中(職)畢業', '國中初中初職以下']
RANKS = ['簡任', '薦任', '委任', '約聘僱', '職工']

_con = qa.db()


def v(uid, row, col):
    return _con.execute('select value from cells where uid=? and row=? and col=?', (uid, row, col)).fetchone()[0]


def share(a, b):
    return f'{a / b * 100:.2f}'


def argmax(pairs):
    return max(pairs, key=lambda x: x[1])


# (問題, 類型, 標準答案)；data 的標準答案為「回答中必須出現的字串」
CASES = [
    # ── 單一數值 ──
    ('新北市行政機關公務人員總共有幾人？', 'data', [qa.fmt(v(A, '總計', '合計'))]),
    ('行政機關女性公務人員有多少人？', 'data', [qa.fmt(v(A, '總計-女', '合計'))]),
    ('行政機關公務人員平均年齡是幾歲？', 'data', [qa.fmt(v(A, '總計', '平均(歲)'))]),
    ('行政機關男性公務人員的平均年齡？', 'data', [qa.fmt(v(A, '總計-男', '平均(歲)'))]),
    ('行政機關25到29歲的公務人員有幾人？', 'data', [qa.fmt(v(A, '總計', '25-29'))]),
    ('行政機關65歲以上的公務人員有幾位？', 'data', [qa.fmt(v(A, '總計', '65以上'))]),
    ('新北市政務人員有幾人？', 'data', [qa.fmt(v(A, '政務人員', '合計'))]),
    ('政務人員的平均年齡是多少？', 'data', [qa.fmt(v(A, '政務人員', '平均(歲)'))]),
    ('行政機關薦任女性有多少人？', 'data', [qa.fmt(v(A, '薦任(派)-女', '合計'))]),
    ('警察人員中警佐的平均年齡？', 'data', [qa.fmt(v(A, '警佐', '平均(歲)'))]),
    ('行政機關有博士學位的公務人員有幾位？', 'data', [qa.fmt(v(E, '總計', '研究所-博士'))]),
    ('行政機關公務人員碩士學歷有幾人？', 'data', [qa.fmt(v(E, '總計', '研究所-碩士'))]),
    ('行政機關女性公務人員中大學畢業的有多少人？', 'data', [qa.fmt(v(E, '總計-女', '大學畢業(含軍警校有學位者)'))]),
    ('簡任公務人員有研究所學歷的有幾人？', 'data', [qa.fmt(v(E, '簡任(派)', '研究所-計'))]),
    ('市立醫院的公務人員總共有幾人？', 'data', [qa.fmt(v(HA, '總計', '合計'))]),
    ('衛生醫療機構師(一)級醫事人員的平均年齡？', 'data', [qa.fmt(v(HA, '師(一)級', '平均(歲)'))]),
    ('衛生醫療機構公務人員具碩士學歷的有幾人？', 'data', [qa.fmt(v(HE, '總計', '研究所-碩士'))]),
    ('公立學校職員總數是多少？', 'data', [qa.fmt(v(SA, '總計', '合計'))]),
    ('公立學校校長及教師的平均年齡？', 'data', [qa.fmt(v(SA, '校長及教師', '平均(歲)'))]),
    ('公立學校女性職員有多少人？', 'data', [qa.fmt(v(SA, '總計-女', '合計'))]),
    ('公立學校有博士學歷的有幾位？', 'data', [qa.fmt(v(SE, '總計', '研究所-博士'))]),
    ('公立學校的雇員有幾人？', 'data', [qa.fmt(v(SA, '雇員', '合計'))]),
    ('市府員工30到39歲請生理假的有多少人？', 'data', [qa.fmt(v(L, '生理假', '30-39歲-計'))]),
    ('市府員工參加訓練的人次是多少？', 'data', [qa.fmt(v(L, '市府員工參加訓練人次', '計'))]),
    ('薦任人員30-39歲女性申請育嬰留職停薪的有幾人？', 'data', [qa.fmt(v(L, '育嬰留職停薪-薦任', '30-39歲-女性'))]),
    # ── 需要計算 ──
    ('行政機關女性公務人員占總人數的比例是多少？', 'data', [share(v(A, '總計-女', '合計'), v(A, '總計', '合計'))]),
    ('行政機關男性公務人員比女性多幾人？', 'data', [qa.fmt(v(A, '總計-男', '合計') - v(A, '總計-女', '合計'))]),
    ('公立學校職員中女性的比例？', 'data', [share(v(SA, '總計-女', '合計'), v(SA, '總計', '合計'))]),
    ('行政機關公務人員具研究所學歷的占比？', 'data', [share(v(E, '總計', '研究所-計'), v(E, '總計', '合計'))]),
    ('衛生醫療機構女性公務人員比男性多幾人？', 'data', [qa.fmt(v(HA, '總計-女', '合計') - v(HA, '總計-男', '合計'))]),
    ('行政機關50歲以上的公務人員合計有幾人？', 'data',
     [qa.fmt(sum(v(A, '總計', c) for c in ['50-54', '55-59', '60-64', '65以上']))]),
    ('育嬰留職停薪的總人數是多少？', 'data', [qa.fmt(sum(v(L, '育嬰留職停薪', f'{a}-計') for a in LAGES))]),
    ('請生理假的總人數有多少？', 'data', [qa.fmt(sum(v(L, '生理假', f'{a}-計') for a in LAGES))]),
    ('請家庭照顧假的男性總共幾人？', 'data', [qa.fmt(sum(v(L, '家庭照顧假', f'{a}-男性') for a in LAGES))]),
    ('行政機關公務人員哪個年齡組人數最多？', 'data',
     (lambda k, x: [k, qa.fmt(x)])(*argmax([(c, v(A, '總計', c)) for c in AGES]))),
    ('行政機關公務人員以哪一種教育程度最多？', 'data',
     (lambda k, x: [qa.fmt(x)])(*argmax([(c, v(E, '總計', c)) for c in EDU]))),
    ('30-39歲申請育嬰留職停薪的人，哪個官等最多？', 'data',
     (lambda k, x: [k, qa.fmt(x)])(*argmax([(r, v(L, f'育嬰留職停薪-{r}', '30-39歲-計')) for r in RANKS]))),
    ('公立學校職員具博士學歷的比例？', 'data', [share(v(SE, '總計', '研究所-博士'), v(SE, '總計', '合計'))]),
    ('衛生醫療機構公務人員大學畢業的占比是多少？', 'data',
     [share(v(HE, '總計', '大學畢業(含軍警校有學位者)'), v(HE, '總計', '合計'))]),
    ('行政機關簡任男性比簡任女性多幾人？', 'data', [qa.fmt(v(A, '簡任(派)-男', '合計') - v(A, '簡任(派)-女', '合計'))]),
    # ── 定義類 ──
    ('行政機關公務人員的統計範圍包含哪些人？', 'definition', ['區公所']),
    ('公立學校職員的統計時間是以什麼時候為準？', 'definition', ['年底']),
    ('衛生醫療機構的統計有包含衛生所嗎？', 'definition', ['衛生所']),
    ('公務人員的教育程度是怎麼定義的？', 'definition', ['最高']),
    ('政務人員的定義是什麼？', 'definition', ['地方制度法']),
    # ── 超出範圍（應拒答） ──
    ('台北市公務人員有多少人？', 'out_of_scope', []),
    ('新北市113年行政機關公務人員總數？', 'out_of_scope', []),
    ('新北市公營事業機構人員有多少人？', 'out_of_scope', []),
    ('新北市的失業率是多少？', 'out_of_scope', []),
    ('行政機關公務人員的平均薪資是多少？', 'out_of_scope', []),
]


def judge(kind, gold, r):
    if kind == 'out_of_scope':
        return r['kind'] == 'out_of_scope'
    if r['kind'] != kind:
        return False
    if kind == 'definition':
        return all(g in r['text'] for g in gold)
    text = r['text'].replace(',', '')
    return all(g.replace(',', '') in text for g in gold)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    lo, hi = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1, len(CASES))
    results = []
    for i, (q, kind, gold) in enumerate(CASES[lo - 1:hi], lo):
        t0 = time.time()
        try:
            r = qa.answer(q)
        except Exception as e:  # 模型或網路錯誤也要記錄，不中斷整批
            r = dict(kind='error', text=f'例外：{e}', log=[])
        ok = judge(kind, gold, r)
        sec = round(time.time() - t0, 1)
        results.append(dict(no=i, q=q, expect=kind, gold=gold, got=r['kind'], answer=r['text'], ok=ok,
                            verified=r.get('verified'), rejected=r.get('rejected'), sec=sec,
                            log=r.get('log')))
        print(f"{i:>2} {'✔' if ok else '✘'} {sec:>5}s {q}\n      → {r['text'][:120]}")

    n = len(results)
    by = {}
    for x in results:
        g = '超出範圍' if x['expect'] == 'out_of_scope' else '定義類' if x['expect'] == 'definition' else \
            '單一數值' if x['no'] <= 25 else '需要計算'
        by.setdefault(g, []).append(x['ok'])
    data = [x for x in results if x['expect'] == 'data' and x['got'] == 'data']
    summary = dict(
        model=llm.model_name(), total=n, correct=sum(x['ok'] for x in results),
        by_group={k: f'{sum(v)}/{len(v)}' for k, v in by.items()},
        verify_rejected=sum(1 for x in data if x['verified'] is False),
        avg_sec=round(sum(x['sec'] for x in results) / n, 1))
    print('\n', json.dumps(summary, ensure_ascii=False, indent=1))
    tag = os.environ.get('LLM_BACKEND', 'gemini')
    with open(f'results_{tag}.json', 'w', encoding='utf-8') as f:
        json.dump(dict(summary=summary, results=results), f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
