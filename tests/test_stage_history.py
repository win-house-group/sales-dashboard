"""Stage history comes from snapshot diffs, and 描述 is optional progress text."""

import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

import compute_cases

CASE_KEY = hashlib.sha1("甲客戶|案件甲|2026/11/01|0".encode()).hexdigest()[:16]


def build_db(path, with_progress):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE snapshots(id INTEGER PRIMARY KEY, export_date TEXT, export_time TEXT, source_file TEXT, sha256 TEXT, n_rows INTEGER, ingested_at TEXT);
        CREATE TABLE rep_map(name_key TEXT, name TEXT, region TEXT, unit TEXT, note TEXT, leaver_unit TEXT);
        CREATE TABLE grade_map(customer TEXT, grade TEXT);
        CREATE TABLE case_changes(from_date TEXT, to_date TEXT, case_key TEXT, kind TEXT, old_value TEXT, new_value TEXT, customer TEXT, title TEXT, sales TEXT);
        """
    )
    progress = ", progress TEXT" if with_progress else ""
    conn.execute(
        f"""CREATE TABLE cases(
            snapshot_id INTEGER, case_key TEXT, row_no INTEGER, owner_role TEXT, sales TEXT, customer TEXT,
            title TEXT, stage TEXT, fy_period TEXT, fcst_ccy TEXT, fcst_amt TEXT, prob TEXT, aging TEXT,
            followup TEXT, created TEXT, next_step TEXT, source TEXT, type TEXT, last_modified TEXT{progress}
        )"""
    )
    conn.execute("INSERT INTO rep_map VALUES('ada','Ada','台灣','一部','','')")
    conn.execute("INSERT INTO snapshots VALUES(1,'2026-11-01','09:00','','',1,'')")
    conn.execute("INSERT INTO snapshots VALUES(2,'2026-12-01','09:00','','',1,'')")
    base = [CASE_KEY, 1, "", "Ada", "甲客戶", "案件甲", "1 詢價報價", "", "", "", "", "", "", "2026/11/01", "", "", "", "2026/11/01"]
    later = [CASE_KEY, 1, "", "Ada", "甲客戶", "案件甲", "3 內部承認", "", "", "", "", "", "", "2026/11/01", "", "", "", "2026/12/01"]
    if with_progress:
        conn.execute(f"INSERT INTO cases VALUES(1,{','.join('?' * 19)})", (*base, ""))
        conn.execute(f"INSERT INTO cases VALUES(2,{','.join('?' * 19)})", (*later, "客戶確認規格"))
    else:
        conn.execute(f"INSERT INTO cases VALUES(1,{','.join('?' * 18)})", base)
        conn.execute(f"INSERT INTO cases VALUES(2,{','.join('?' * 18)})", later)
    conn.commit()
    conn.close()


class StageHistoryTest(unittest.TestCase):
    def test_snapshot_diff_and_description_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sf.db"
            build_db(path, True)
            full = compute_cases.snapshot_from_sqlite(path)
        case = full["cases"][0]
        self.assertEqual(case["progress"], "客戶確認規格")
        self.assertEqual([item["stage"] for item in case["stageHistory"]], ["1 詢價報價", "3 內部承認"])
        self.assertNotIn("fy_period", case)
        self.assertNotIn("nextStep", case)

    def test_csv_description_overlays_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sf.db"
            csv_path = Path(tmp) / "opportunities.csv"
            build_db(path, False)
            full = compute_cases.snapshot_from_sqlite(path)
            csv_path.write_text("客戶,案件名稱,建立日期,描述\n甲客戶,案件甲,2026/11/01,電話會議\n", encoding="utf-8")
            compute_cases.attach_progress_csv(full, csv_path)
        self.assertEqual(full["cases"][0]["progress"], "電話會議")

    def test_optional_panel_columns_from_sqlite_and_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sf.db"
            csv_path = Path(tmp) / "opportunities.csv"
            build_db(path, False)
            conn = sqlite3.connect(path)
            conn.execute('ALTER TABLE cases ADD COLUMN "聯絡人" TEXT')
            conn.execute('ALTER TABLE cases ADD COLUMN "Model Name" TEXT')
            conn.execute('UPDATE cases SET "聯絡人"=?, "Model Name"=? WHERE snapshot_id=2', ("王小姐", "WH-100"))
            conn.commit()
            conn.close()
            full = compute_cases.snapshot_from_sqlite(path)
            case = full["cases"][0]
            self.assertEqual(case["contact"], "王小姐")
            self.assertEqual(case["modelName"], "WH-100")
            self.assertNotIn("endCustomer", case)
            csv_path.write_text(
                "客戶,案件名稱,建立日期,終端客戶 End Customer,月需求 (K set/Month)\n甲客戶,案件甲,2026/11/01,某終端,12\n",
                encoding="utf-8",
            )
            compute_cases.attach_progress_csv(full, csv_path)
        self.assertEqual(full["cases"][0]["endCustomer"], "某終端")
        self.assertEqual(full["cases"][0]["monthlyDemand"], "12")

    def test_case_details_keeps_progress_line_breaks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sf.db"
            build_db(path, False)
            conn = sqlite3.connect(path)
            conn.execute(
                """CREATE TABLE case_details(
                    snapshot_id INTEGER, case_key TEXT, contact TEXT, application TEXT, progress TEXT,
                    monthly_demand_k TEXT
                )"""
            )
            conn.execute(
                "INSERT INTO case_details VALUES(2, ?, '', '電源', ?, '3')",
                (CASE_KEY, "第一行\r\n第二行"),
            )
            conn.commit()
            conn.close()
            full = compute_cases.snapshot_from_sqlite(path)
        case = full["cases"][0]
        self.assertEqual(case["progress"], "第一行\r\n第二行")
        self.assertEqual(case["application"], "電源")
        self.assertEqual(case["monthlyDemand"], "3")
        self.assertNotIn("contact", case)

    def test_single_snapshot_has_no_invented_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sf.db"
            build_db(path, False)
            conn = sqlite3.connect(path)
            conn.execute("DELETE FROM cases WHERE snapshot_id=1")
            conn.execute("DELETE FROM snapshots WHERE id=1")
            conn.commit()
            conn.close()
            full = compute_cases.snapshot_from_sqlite(path)
        self.assertEqual(full["cases"][0]["stageHistory"], [])
        self.assertEqual(full["cases"][0]["progress"], "")


if __name__ == "__main__":
    unittest.main()
