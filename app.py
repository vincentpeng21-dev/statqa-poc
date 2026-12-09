"""展示介面：streamlit run app.py"""
import pandas as pd
import streamlit as st

import llm
import qa

st.set_page_config(page_title='新北市統計資料 AI 智慧問答', page_icon='📊', layout='wide')
st.title('📊 新北市統計資料 AI 智慧問答（POC）')
st.caption(f'模型：{llm.model_name()}｜資料：新北市統計資訊網公開報表 {len(qa.CATALOG)} 表（民國114年）｜'
           '數字一律由程式查詢，AI 僅負責理解問題與撰寫說明')

with st.sidebar:
    st.subheader('目前收錄的統計表')
    for t in qa.CATALOG:
        st.markdown(f"- [{t['title']}]({t['url']})")
    st.subheader('試試看')
    examples = ['行政機關女性公務人員占總人數的比例是多少？', '行政機關公務人員哪個年齡組人數最多？',
                '衛生醫療機構的統計有包含衛生所嗎？', '台北市公務人員有多少人？']
    for e in examples:
        if st.button(e, use_container_width=True):
            st.session_state.q = e

    st.caption('AI 生成內容僅供參考，以正式統計表為準。')

# 公開網站防護：每位訪客每次連線最多 MAX_Q 題、問題長度上限，避免免費額度被少數人用完
MAX_Q, MAX_LEN = 20, 200
st.session_state.setdefault('n', 0)

q = st.chat_input('請輸入問題，例如：公立學校有博士學歷的有幾位？', max_chars=MAX_LEN) or st.session_state.pop('q', None)
if q:
    st.chat_message('user').write(q)
    with st.chat_message('assistant'):
        if st.session_state.n >= MAX_Q:
            st.info(f'展示版每位訪客最多可問 {MAX_Q} 題，感謝試用！')
            st.stop()
        st.session_state.n += 1
        with st.spinner('分析中…'):
            try:
                r = qa.answer(q[:MAX_LEN])
            except Exception as e:
                if '429' in str(e):
                    st.warning('今日免費 AI 額度已用完（約臺灣時間下午 4 點重置），請稍後再試。')
                else:
                    st.error('系統暫時無法回答，請稍後再試。')
                st.stop()
        with st.expander(f"分析過程（{len(r['log'])} 步）", expanded=False):
            for name, detail, sec in r['log']:
                st.markdown(f'✅ **{name}**　<span style="color:gray">{sec}s</span><br>{detail}', unsafe_allow_html=True)
        st.write(r['text'])
        if r['kind'] == 'data':
            if r['verified']:
                st.success('數字驗證通過：回答中的每個數字都能在查詢結果中找到來源')
            else:
                st.warning(f"AI 回答出現無來源數字 {r['rejected']}，已攔截並改用範本回答")
            st.dataframe(pd.DataFrame(r['facts'], columns=['項目', '數值', '單位']), hide_index=True)
        if r.get('table'):
            st.caption(qa.source_line(r['table']))
