# 文浩實業案件儀表板

靜態網站。案件數字與明細在瀏覽器裡用 AES-256-GCM 解密，倉庫裡沒有可讀的案件內容。登入是公司信箱加個人通行碼。沒有伺服器，所以不能寄一次性驗證碼。

視覺依 Win-House Design System v3.18。字型（Antonio、Inter、Noto Sans TC/SC，OFL）、Logo 與 tokens 都在網站目錄裡，不會向 GitHub 以外的地方抓字型。不使用 WINGO。

GitHub Pages 的 `github.io` 從中國大陸連線可能偏慢，或偶爾打不開。這是公開靜態站的限制，不是程式錯誤。

## 本機預覽

```bash
python3 -m http.server 43123 --directory site
```

打開 http://127.0.0.1:43123 。通行碼在本機的 `users.json`，不要提交。

## 人員名單

`users.json` 只放在產生網站的那台 Linux 上，已列入 `.gitignore`。格式：

```json
{
  "users": [
    {"email": "person@tdk-winhouse.com.tw", "name": "姓名", "role": "user", "scope": "tw", "code": ""}
  ]
}
```

`scope` 可以是 `company`、`tw`、`cn`、`tw1`（台灣一部）、`tw2`、`tw3`、`sz`、`sh`、`cd`、`bj`、`hk`、`shcd`（上海與成都）。沒有信箱的人設 `"placeholder": true`，不會產生信封。

Calvin（台灣一部）、Jerry（台灣二部）、Alan（台灣三部）的信箱還沒有，名單裡留白。

還沒有通行碼的人：

```bash
python3 gen_codes.py --users users.json
```

通行碼至少 14 碼，不含 0、O、1、l、I。程式會把新碼印出來。請另外轉交，不要貼進 git。

換一個人的通行碼（沿用同一個範圍金鑰，其他人不用重設）：

```bash
python3 publish.py --rotate person@tdk-winhouse.com.tw
```

新碼會印在終端機，並寫回 `users.json`。

## 每週更新

1. 把本週 Salesforce 報表存成 CSV，用 `ingest_report.py` 併進資料庫。訂閱的「目前及上月」增量用 `--merge`（只更新這次出現的案件，其餘沿用最新快照）。完整匯出則不要加 `--merge`。

```bash
python3 t8/ingest_report.py ./report.csv --date YYYY-MM-DD --merge
```

2. 再用同一組通行碼發布。`publish.py` 以資料庫裡日期最新的那份快照為本期，不要重新產生通行碼。

```bash
python3 publish.py --sqlite ./db/salesforce.db --users ./users.json --csv ./opportunities-YYYY-MM-DD-full.csv --out site
```

展開面板不顯示中文簡稱、Customer(En.)、競爭對手品牌、單位用量。

## 每週發布

`weekly_update.py` 寫完 SQLite 之後，在同一台機器：

```bash
python3 publish.py --sqlite ./db/salesforce.db --users ./users.json --out site
```

`users.json` 和 `salesforce.db` 不要提交。通行碼沿用已經發給每個人的那一組，不要重新產生。

若匯出的 CSV（或寫進 `cases` 表的同名欄）帶了展開面板要用的欄位，`--csv` 或 SQLite 裡有的欄會寫進案件，沒有值的欄不列出。認這些表頭，也認 SQLite `case_details` 的同名欄（`progress` 即 `進展`）：`描述` / `Description` / `進展`、`聯絡人`、`機種名稱` / `Model Name`、`終端客戶` / `End Customer`、`種類`、`ODM/OEM`、`需求特定值`、`應用產品` / `Application`、`IC品牌/料號`、`EVT Date`、`DVT Date`、`PVT Date`、`MP Date`、`產品料號備註`、`Close理由`、`本案幣別`、`數量單位`、`月需求 (K set/Month)`、`Project Type`、`主要購買品牌/供應商`。`客戶`、`案件名稱`、`階段`、`下次追蹤日期提醒`、`Sales`、`建立日期`、`上次修改日期` 本來就有。展開時只列出有值的欄，`進展` 保留換行。

```bash
python3 publish.py --sqlite ./db/salesforce.db --users ./users.json --csv ./opportunities-YYYY-MM-DD.csv --out site
```

`stageHistory` 仍由每週快照的階段差異組成（`snapshots` / `cases`，以及 `case_changes` 裡 kind 為 stage 或 closed 的列），供之後使用。展開面板只顯示上面那些欄位。

這會：

1. 用與現有規則相同的方式計算各範圍的圖表與案件（近 2 年、2025/5/16 匯入排除、同人同日 20 筆以上的批次修改、大小寫不分的業務對照、Lixia 預設單位）。
2. 每個範圍一把 AES-256-GCM 金鑰，資料先 gzip 再加密。
3. 每個人用信箱加通行碼做 PBKDF2-SHA256（60 萬次）包住自己範圍的金鑰。信封檔名是信箱的加鹽雜湊，看不出信箱。

然後用 GitHub API 提交這些檔案（資料變了才需要）：

- `site/data/s/*.bin`
- `site/data/e/*.json`
- `site/data/manifest.json`

`site/` 裡的 HTML、JS、字型不要每週重傳，除非畫面有改。`.github/workflows/pages.yml` 只把 `site/` 發到 GitHub Pages，沒有在 GitHub 上建置。

種子資料（沒有 SQLite 時）：

```bash
python3 publish.py --seed ./seed --users ./users.json --out site
```

## 測試

```bash
python3 -m unittest tests/test_crypto_scope.py
```

台灣通行碼解得開台灣包，解不開中國包。

## 記住這台裝置

登入時勾「在這台裝置記住我」。解開的範圍金鑰放在這個瀏覽器的 IndexedDB，下次打開不用重輸。共用電腦不要勾。登出會清掉。
