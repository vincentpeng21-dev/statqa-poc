# 新北市統計資料 AI 智慧問答 POC

**線上展示：https://ntpc-stat-ai.streamlit.app**

以新北市統計資訊網公開報表（人事處 7 表，民國114年）驗證「AI 問答＋程式取數＋數字驗證」架構可行性。

## 架構

```
問題 → ① 檢索統計表（關鍵字比對）
     → ② AI 解析問題：只能從表內既有列名／欄名挑選，輸出 JSON
     → ③ 程式查 SQLite 取數、計算比例／差距／加總
     → ④ AI 依查詢結果撰寫白話回答
     → ⑤ 程式驗證：回答中每個數字都須出現在查詢結果，否則攔截改用範本回答
```

| 檔案 | 用途 |
|---|---|
| `data/t*.ods` | 新北市統計資訊網下載之原始報表 |
| `build_db.py` | ODS → `stat.db`（cells：表×列×欄×值；tables：表名、期別、編製說明） |
| `llm.py` | 模型呼叫層，`LLM_BACKEND=gemini`（預設）或 `ollama`（地端） |
| `qa.py` | 問答引擎；`python qa.py 問題` 可單題測試 |
| `eval.py` | 50 題測試集，標準答案由程式自資料庫計算 |
| `app.py` | 展示介面 |

## 執行

```bash
python build_db.py                 # 重建資料庫
python qa.py 行政機關女性公務人員有多少人？
python eval.py                     # 跑 50 題，輸出 results_gemini.json
streamlit run app.py               # 開啟網頁介面
```

需先設定環境變數 `GEMINI_API_KEY`。改用地端模型：`LLM_BACKEND=ollama OLLAMA_MODEL=qwen3:4b`。

## 線上展示（Streamlit Community Cloud）

1. 至 https://share.streamlit.io 以 GitHub 帳號登入 → **Create app** → 選本 repo、分支 `main`、主程式 `app.py`。
2. **Advanced settings → Secrets** 貼上（金鑰勿寫進程式或 commit）：
   ```toml
   GEMINI_API_KEY = "你的金鑰"
   ```
3. Deploy 後取得 `https://<名稱>.streamlit.app` 網址，任何人可直接開啟。

公開版防護：每位訪客最多 20 題、問題長度 200 字；Gemini 免費額度每日 500 次請求（約 250 題），用完時顯示提示，約臺灣時間下午 4 點重置。
