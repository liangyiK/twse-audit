# twse-audit · TWSE 日線資料檢查器

用本機 CSV 確認哪天應該有交易、哪天的日線缺漏、哪些資料不符合格式。
產生可重現的 JSON 問題清單及待回補日期。Python 3.10+，標準函式庫，
無執行期依賴，離線執行。

[English](README.md) · [參與開發](CONTRIBUTING.md) · [更新紀錄](CHANGELOG.md)

## 安裝

```sh
python -m pip install twse-audit
```

或從本機專案目錄安裝：

```sh
python -m pip install .
```

套件發行名稱為 `twse-audit`，Python 套件名稱為 `twse_audit`。

## 一分鐘範例

安裝後，在本專案根目錄執行：

```sh
twse-audit --csv examples/daily.csv --calendar examples/calendar.csv --start 2018-12-21 --end 2018-12-23 --output audit.json
```

也可執行等效的模組指令：

```sh
python -m twse_audit --csv examples/daily.csv --calendar examples/calendar.csv --start 2018-12-21 --end 2018-12-23 --output audit.json
```

內附日線列是合成測資。結果會指出 12 月 21 日同股同日重複、
12 月 22 日週六有交易但缺可用資料、12 月 23 日休市卻有資料。
**預期結束碼是 1**；輸出與 `examples/expected-report.json` 逐位元組相同。
不指定 `--output` 時，會將相同的 UTF-8/LF JSON 寫至 stdout。
檔案輸出先寫同目錄暫存檔再 replace；輸出目錄必須存在，
輸出路徑解析後不可等於任一輸入路徑。報告內容不含輸入檔路徑。

## 輸入格式

兩個檔案都使用含標頭的 UTF-8 CSV，可含 UTF-8 BOM。
必要欄名區分大小寫，可有額外欄位。日期使用 ISO `YYYY-MM-DD`。
`--start` 與 `--end` 的日期範圍含頭尾兩天。

日線：

```csv
date,symbol,open,high,low,close,volume
2018-12-21,0050,30,33,29,32,1000
```

股票代號保留為字串，包括前綴零。OHLC 須為有限正數，
最低價與最高價須涵蓋開盤價、收盤價；成交股數須為非負整數。
重複鍵為日期與代號；適用於每檔每天一列的日線。
需要千分位或民國日期的原始檔，先轉成此格式。

日曆：

```csv
date,status,source
2018-12-21,open,synthetic
```

日期不可重複，`source` 不可空白，用於記錄日曆證據來源；
工具不會下載或查證該來源。

| 狀態 | 意義與行為 |
| --- | --- |
| `open` | 開市；沒有合格日線列時回報異常並列入待回補日期。 |
| `closed` | 休市；有日線列時回報異常。 |
| `settlement_only` | 僅交割、不交易；有日線列時回報異常。 |
| `unknown` | 未知；一律回報異常，不列入回補。 |

日曆沒列到的日期視為 `unknown`，來源為 null。
週末、颱風與僅交割以提供的日曆為準，不依星期推斷。

## 結束碼

| 結束碼 | 意義 |
| --- | --- |
| 0 | 通過，沒有異常。 |
| 1 | 有異常或未知日期，仍產生報告。 |
| 2 | 輸入、參數或執行錯誤，未成功產生報告。 |

輸入驗證失敗時保留既有報告；成功寫檔時在目的檔案系統以 replace
原子替換報告。

## 轉換官方 STOCK_DAY 下載檔

先從證交所「個股日成交資訊」（STOCK_DAY）下載各代號的月檔，再在本機轉換。
假設下載檔涵蓋 2018 年 12 月，完整流程如下：

```sh
twse-audit convert STOCK_DAY_0050_201812.csv STOCK_DAY_00632R_201812.json --output daily.csv
twse-audit calendar --start 2018-12-01 --end 2018-12-31 --output calendar.csv
twse-audit --csv daily.csv --calendar calendar.csv --start 2018-12-01 --end 2018-12-31 --output audit.json
```

請換成自己的檔名與日期範圍。只有 calendar 步驟會連網，convert 與 audit 都是離線執行；
若已有日曆檔，整個流程可完全離線。也可用模組指令：
`python -m twse_audit convert FILE ...`。

convert 依內容判斷 JSON 或 CSV，不看副檔名。JSON 使用 UTF-8；
CSV 先試 UTF-8（可含 BOM），失敗再用 cp950。依欄名取值，
支援沒有「註記」欄的舊檔與行尾多餘逗號，遇到「說明:」即停止讀取資料列。
從標題取得民國年月及代號，資料列日期須與該年月一致。
代號保留前導零及英文字尾；價格去除逗號並保留小數位，成交股數去除逗號，
OHLC 是否合理交由 audit 檢查。

官方成交股數包含零股、盤後定價及鉅額交易，不限於一般交易時段的整股成交。
價格含 `--` 的無成交列會略過，並在 stderr 列出代號與日期。
略過後，若該日開市且沒有其他合格列，audit 可能把該日列為缺資料；
目前覆蓋檢查以市場交易日為單位。

多檔依 `(date, symbol)` 合併排序；轉換後內容相同的重複列只保留一列，
同鍵內容不同則報錯並指出兩個來源檔名。
萬用字元建議加引號，例如
`twse-audit convert "downloads/STOCK_DAY_*.csv" --output daily.csv`，
PowerShell 也能使用；沒有符合檔案時報錯。

不指定 `--output` 時輸出 UTF-8/LF CSV 至 stdout。
結束碼 0 表示成功（含略過無成交列），2 表示輸入、參數或寫檔錯誤。
錯誤指出來源檔名，資料列錯誤另標示 CSV 行數或從 1 起算的 JSON `data[n]`。
輸出路徑不可等於輸入路徑；全部輸入驗證成功後才原子替換輸出，
錯誤時保留既有輸出檔，輸出目錄須已存在。

## 建立交易日曆

`twse-audit calendar` 讀取證交所市場成交月表（FMTQIK），產生可直接給檢查使用的
`calendar.csv`：

```sh
twse-audit calendar --start 2018-12-01 --end 2018-12-31 --output calendar.csv
```

範圍內每一天（含週末）各一列，欄位 `date,status,source,detail`，`source` 為該月
FMTQIK 網址。每個月只請求一次，月與月之間預設間隔 3 秒（`--delay` 秒數，不得小於 0）。
判定規則：

- 月表有該日且成交筆數大於 0：`open`；有該日但筆數為 0：`unknown`。
- 月表沒有該日：若該月已有更晚的回報日，或整個月已過完（以台北時間為準）→ `closed`；
  否則 `unknown`（月表尚未涵蓋）。
- 該月抓取失敗（網路或 HTTP 錯誤重試後仍失敗、JSON 壞、`stat` 不是 `OK`、日期不符、
  欄位找不到、數字無法解析、資料列重複或沒有資料列）：該月每一天都是 `unknown`，
  原因寫在 `detail`。
- 還沒開始的月份（以台北時間為準）不會送出查詢，該月每一天都是 `unknown`。

月表只列有交易的日子，所以只交割不交易的日子會標成 `closed`；檢查時這兩種狀態的處理方式相同。

不用星期推算交易日：補班的週六只要月表有列就是 `open`。結束碼 0 表示沒有 `unknown`，
1 表示至少一天 `unknown`，2 表示參數或 I/O 錯誤。資料使用須遵守證交所
[使用條款](https://www.twse.com.tw/zh/terms/use.html)；本 repo 不附任何真實證交所資料。

## 報告欄位

結構版本 1 保留以下頂層欄位順序：

| 欄位 | 內容 |
| --- | --- |
| `schema_version` | 整數 `1`。 |
| `dataset` | `TWSE daily OHLCV`。 |
| `range` | 含頭尾的 `start`、`end`。 |
| `input_sha256` | `daily_csv`、`calendar_csv` 原始位元組的 SHA-256。 |
| `calendar_days` | 各狀態天數，依狀態名稱排序。 |
| `input_rows_in_range` | 必要欄位完整且日期可解析、落在範圍內的觀察列數。 |
| `issue_counts` | 各問題代碼的數量，依代碼排序。 |
| `issues` | 先依輸入順序列出資料列問題，再依日期列出日曆問題。 |
| `backfill` | 開市但沒有可用日線列的日期、日曆狀態、來源與中文原因。 |

問題代碼包括 `invalid_row`、`duplicate_key`、`calendar_unknown`、
`missing_daily_data`、`unexpected_daily_data`。
依問題類型包含 CSV 行數 `line`、日期 `date`、代號 `symbol`、
說明 `detail`、日曆狀態 `calendar_status`、來源 `source`、
觀察列數 `rows`。說明與待回補原因沿用中文。
相同輸入位元組與參數重跑會得到相同 JSON 位元組。

Python 呼叫端可使用
`twse_audit.core.audit(data_path, calendar_path, start, end)`；
檔案參數為 `pathlib.Path`，日期為 `datetime.date`，回傳 dict。
核心只讀檔與驗證，不印出結果、不寫報告。

## 限制

單一市場交易日只要有一筆合格日線即視為當天有資料；
個股覆蓋率需另有每日上市名單才能驗證，目前尚未實作。
重複列會回報異常，但數值合格時仍可計入可用資料。
無法解析日期或欄位數錯誤的資料列，即使無法歸入查詢範圍也可能回報。
檔案會完整讀入記憶體。這版的回補是**列出待補日期**；
不會自動抓取或修復資料、查證日曆來源、更新正式儀表板或回放公告時點。

## 路線圖（尚未實作）

- 其他官方格式：MI_INDEX 全市場檔、櫃買中心檔案。
- 可續跑回補。
- 搭配每日上市名單的逐股覆蓋檢查。

## 開發與授權

離線標準函式庫測試與 CI 說明見 [CONTRIBUTING.md](CONTRIBUTING.md)。
專案只收合成測資，採用 [MIT 授權](LICENSE)。
