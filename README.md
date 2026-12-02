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

## 每週發布

`weekly_update.py` 寫完 SQLite 之後，在同一台機器：

```bash
python3 publish.py --sqlite ./db/salesforce.db --users ./users.json --out site
```

`users.json` 和 `salesforce.db` 不要提交。通行碼沿用已經發給每個人的那一組，不要重新產生。

若匯出的 CSV 有 `描述` 或 `Description` 欄，把它帶上，內容會寫進案件的 `progress`（多行文字）。沒有這個欄就略過，不影響其他數字：

```bash
python3 publish.py --sqlite ./db/salesforce.db --users ./users.json --csv ./opportunities-YYYY-MM-DD.csv --out site
```

`stageHistory` 由資料庫裡每週快照的階段差異組成（`snapshots` / `cases`，以及 `case_changes` 裡 kind 為 stage 或 closed 的列）。只有一份快照、又沒有描述時，展開案件會顯示「尚無進展紀錄」。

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
