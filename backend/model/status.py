"""終了状態の判定と、失敗理由のヒント（設計書 7.3）。"""
from __future__ import annotations

import time

STATUS_LABEL = {
    "normal": "正常終了",
    "error": "エラー終了",
    "incomplete": "終了行なし",
    "no_log": "log未取得",
    "fchk_only": "fchkのみ",
    "not_run": "未実行？",
}

LINK_HINTS = {
    9999: "最適化サイクルの上限に達した可能性",
    103: "最適化座標の扱いで停止した可能性",
    502: "SCF が収束しなかった可能性",
    508: "SCF（二次収束）が収束しなかった可能性",
    101: "入力（route や分子指定）の書き方に問題がある可能性",
    202: "原子が近すぎる・座標が壊れている可能性",
    301: "基底関数の指定（gen ブロック）に問題がある可能性",
    1: "入力ファイルやメモリ・ディスクの指定に問題がある可能性",
}


def fmt_hms(seconds: float | None) -> str:
    if not seconds:
        return "?"
    s = int(seconds)
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def decide(log: dict | None, fchk: dict | None, has_com: bool, has_sh: bool) -> str:
    if log:
        return log.get("status") or "incomplete"
    if fchk:
        return "fchk_only"
    if has_sh:
        return "no_log"
    if has_com:
        return "not_run"
    return "no_log"


def hint(status: str, log: dict | None, log_mtime: float | None, sh_mtime: float | None,
         elapstim_req_s: int | None, now: float | None = None) -> str | None:
    now = now or time.time()
    if status == "error" and log and log.get("program") == "orca":
        from ..parsers.orca import MODULE_HINTS
        mod = log.get("error_module")
        base = MODULE_HINTS.get((mod or "").lower(), f"{mod} で停止。.out の末尾を確認してください" if mod
                                else "ORCA がエラーで止まりました。.out の末尾を確認してください")
        msgs = [m for m in log.get("messages", []) if "error termination" not in m]
        return base + ("（out：" + " / ".join(m.strip() for m in msgs[:2]) + "）" if msgs else "")
    if status == "error" and log:
        link = log.get("error_link")
        base = LINK_HINTS.get(link, f"l{link} で停止。log の末尾を確認してください")
        msgs = [m for m in log.get("messages", []) if "Optimization stopped" not in m]
        detail = ""
        if msgs:
            detail = "（log：" + " / ".join(m.split("  ")[0].strip() for m in msgs[:2]) + "）"
        return base + detail
    if status == "incomplete":
        limit = elapstim_req_s
        if log_mtime is not None and limit and now - log_mtime < limit:
            return "実行中に取得した可能性（log の更新が新しい）。後でもう一度取得してください"
        parts = []
        if limit:
            parts.append(f"時間切れの疑い（elapstim_req={fmt_hms(limit)}）")
            if log_mtime and sh_mtime and log_mtime - sh_mtime >= 0.9 * limit:
                parts.append(f"投入から log 最終更新まで {fmt_hms(log_mtime - sh_mtime)}")
        else:
            parts.append("終了行がありません。時間切れか、実行中に取得した可能性")
        if log and log.get("n_steps", 1) > 1 and log.get("n_normal", 0) > 0:
            parts.append(f"{log['n_steps']} ステップ中 {log['n_normal']} ステップは正常終了")
        return "。".join(parts)
    if status == "no_log":
        return "log が手元にありません。SQUID から取得すると結果が見られます"
    if status == "fchk_only":
        return "log はなく fchk だけがあります（エネルギーと構造は fchk から表示）"
    if status == "not_run":
        return "入力（.com / .inp）だけがあり、.sh も出力も見つかりません（未実行の可能性）"
    return None
