"""自動要約文（設計書 7.6）と、詳細パネルの「比較の注意」。"""
from __future__ import annotations

from ..parsers.route import pretty_basis, pretty_method

MULT_NAME = {1: "一重項", 2: "二重項", 3: "三重項", 4: "四重項", 5: "五重項", 6: "六重項"}
SOLVENT_JA = {
    "benzene": "ベンゼン", "toluene": "トルエン", "water": "水", "thf": "THF", "tetrahydrofuran": "THF",
    "dichloromethane": "ジクロロメタン", "acetonitrile": "アセトニトリル", "chloroform": "クロロホルム",
    "methanol": "メタノール", "ethanol": "エタノール", "dmso": "DMSO", "dimethylsulfoxide": "DMSO",
    "hexane": "ヘキサン", "n-hexane": "ヘキサン", "diethylether": "ジエチルエーテル", "acetone": "アセトン",
    "dmf": "DMF", "n,n-dimethylformamide": "DMF", "pyridine": "ピリジン",
}
JOB_JA = {"opt": "構造最適化", "ts": "遷移状態探索", "freq": "振動計算", "nmr": "NMR", "scan": "スキャン",
          "sp": "一点計算", "td": "TD-DFT", "irc": "IRC", "neb": "NEB（反応経路）", "md": "分子動力学"}
EDGE_JA = {
    "oldchk": "{p} の続き（%oldchk）",
    "geom_check": "{p} と同じ chk から（geom=check）",
    "script_generated": "{p} の log から .sh 内のスクリプトで生成",
    "title_reference": "{p} のスキャン点から（タイトルからの推定）",
    "manual": "{p} の子（手動で設定）",
    "moinp": "{p} の続き（%moinp で .gbw を読む）",
    "xyzfile": "{p} の構造から（xyzfile）",
}


def mult_name(m: int | None) -> str:
    if m is None:
        return "多重度不明"
    return MULT_NAME.get(m, f"多重度 {m}")


def minus(v: float, digits: int) -> str:
    """画面の数値と同じ「−」（マイナス記号）で書く"""
    return f"{v:.{digits}f}".replace("-", "−")


def charge_text(c: int | None) -> str:
    if c is None:
        return "?"
    return f"{c:+d}".replace("-", "−") if c != 0 else "0"


def main_basis(basis_map: dict | None, ecp_map: dict | None) -> str | None:
    if not basis_map:
        return None
    if "*" in basis_map:
        return basis_map["*"]
    ecp = set((ecp_map or {}).keys())
    counts: dict[str, int] = {}
    for el, b in basis_map.items():
        if el in ecp:
            continue
        counts[b] = counts.get(b, 0) + 1
    if not counts:
        return next(iter(basis_map.values()))
    return max(counts.items(), key=lambda kv: kv[1])[0]


def ecp_text(ecp_map: dict | None) -> str | None:
    if not ecp_map:
        return None
    by: dict[str, list[str]] = {}
    for el, name in ecp_map.items():
        by.setdefault(pretty_basis(name), []).append(el)
    return "、".join(f"{'・'.join(els)}: {name}" for name, els in by.items())


def solvent_text(model: str | None, solvent: str | None) -> str:
    if not model:
        return "気相"
    s = SOLVENT_JA.get((solvent or "").lower(), solvent or "?")
    return f"{model}（{s}）"


def job_text(job_types: list[str], n_bq: int = 0) -> str:
    jt = [j for j in job_types if j in JOB_JA]
    if "ts" in jt and "opt" in jt:
        jt.remove("opt")
    names = []
    for j in jt:
        if j == "nmr" and n_bq:
            names.append("NMR（NICS）")
        else:
            names.append(JOB_JA[j])
    return "と".join(names) if names else "計算"


def status_text(status: str, error_link: int | None) -> str:
    return {
        "normal": "正常終了",
        "error": f"エラー終了（l{error_link}）" if error_link else "エラー終了",
        "incomplete": "終了行がなく未完了",
        "no_log": "log は手元にない",
        "fchk_only": "log はなく fchk のみ",
        "not_run": "未実行の可能性",
    }.get(status, status)


def build_summary(c: dict, group_name: str | None, parents: list[tuple[str, str]]) -> str:
    """group_name はユーザーが確定したグループの名前（分子名）。なければ None"""
    who = c["name"]
    mol = f"{group_name}、" if group_name and group_name != who else ""
    method = pretty_method(c.get("method"))
    mb = main_basis(c.get("basis_map"), c.get("ecp_map"))
    level = f"{method}/{pretty_basis(mb) if mb else '?'}"
    et = ecp_text(c.get("ecp_map"))
    if et:
        level += f"（{et}）"
    disp = c.get("dispersion") or "分散補正なし"
    s = (f"{who}（{mol}電荷 {charge_text(c.get('charge'))}・{mult_name(c.get('multiplicity'))}）を {level}、"
         f"{solvent_text(c.get('solvent_model'), c.get('solvent'))}、{disp} で{job_text(c.get('job_types') or [], c.get('n_bq', 0))}。")
    if parents:
        s += "、".join(EDGE_JA.get(kind, "{p} の子").format(p=p) for p, kind in parents) + "。"
    else:
        s += "親の計算なし（初期構造から）。"
    s += status_text(c.get("status"), c.get("error_link")) + "。"
    jt = c.get("job_types") or []
    if "freq" in jt and c.get("n_imag") is not None:
        if c["n_imag"] == 0:
            s += "虚振動なし。"
        else:
            low = c.get("lowest_freq")
            s += f"虚振動 {c['n_imag']}" + (f"（最小 {minus(low, 2)} cm⁻¹）。" if low is not None else "。")
            if "ts" not in jt:
                s += "安定構造としては要確認。"
    elif "freq" in jt:
        s += "振動計算の結果は未確認。"
    elif any(j in jt for j in ("opt", "ts")):
        s += "振動計算はしていないため、虚振動と G は未確認。"
    return s


def force_not_converged(fc: dict | None) -> bool:
    """振動計算の収束の表で、力（Maximum Force・RMS Force）が基準に届いていないか。変位だけの NO は、やわらかい分子では
    最適化が正常に終わっていてもよく出る（最適化は近似の、振動計算は正確な二次微分で変位を見積もるため）ので数えない。"""
    return bool(fc) and not all((fc.get("flags") or [])[:2])


def force_text(fc: dict) -> str:
    s = f"Maximum Force {fc['max_force']:.6f}、基準 0.000450" if fc.get("max_force") is not None else "Maximum Force が NO"
    p = fc.get("predicted")
    return s + (f"。収束まで最適化したときの E の変化は {abs(p) * 627.5095:.2f} kcal/mol くらいの見込み" if p is not None else "")


def cautions(c: dict, siblings: list[dict]) -> list[str]:
    """比較の注意：同じグループの他の計算と見比べるときに気をつけること。"""
    out: list[str] = []
    jt = c.get("job_types") or []
    if "ts" in jt and c.get("n_imag") is not None and c["n_imag"] != 1:
        out.append(f"TS 探索ですが虚振動が {c['n_imag']} 本です（TS なら 1 本）。")
    if "ts" not in jt and "freq" in jt and c.get("n_imag"):
        out.append(f"安定構造のはずですが虚振動が {c['n_imag']} 本あります。")
    # 混入は消去前の値で見る（消去後は、いちばん近い混入を除いたあとの値なので小さく出る）
    s2 = c["s2_before"] if c.get("s2_before") is not None else c.get("s2_after")
    if s2 is not None and c.get("multiplicity"):
        s = (c["multiplicity"] - 1) / 2
        ideal = s * (s + 1)
        if s2 - ideal > 0.1:
            out.append(f"〈S²〉= {s2:.4f}（理想値 {ideal:.2f}）でスピン混入があります。")
    fc = (c.get("detail") or {}).get("freq_conv")
    if force_not_converged(fc):
        out.append(f"振動計算で求め直した力が、収束の基準に届いていません（{force_text(fc)}）。")
    mb = main_basis(c.get("basis_map"), c.get("ecp_map"))
    seen_mult = set()
    for o in sorted(siblings, key=lambda o: -(o.get("sort_time") or 0)):
        if o["key"] == c["key"] or o.get("e_scf") is None:
            continue
        if o.get("formula") and c.get("formula") and o["formula"] != c["formula"]:
            continue
        if o.get("charge") == c.get("charge") and o.get("multiplicity") != c.get("multiplicity"):
            ob = main_basis(o.get("basis_map"), o.get("ecp_map"))
            if ob == mb and o.get("method") == c.get("method") and o.get("multiplicity") not in seen_mult:
                seen_mult.add(o.get("multiplicity"))
                st = "" if o["status"] == "normal" else f"（{status_text(o['status'], o.get('error_link'))}）"
                out.append(f"同じ条件の{mult_name(o.get('multiplicity'))}は {o['display_name']}{st}。")
    reps = [o for o in siblings if o.get("is_representative") and o["key"] != c["key"]
            and o.get("charge") == c.get("charge") and o.get("multiplicity") == c.get("multiplicity")
            and o.get("formula") == c.get("formula")]
    for o in reps[:1]:
        ob = main_basis(o.get("basis_map"), o.get("ecp_map"))
        if (o.get("method") or "").endswith(" (orca)") != (c.get("method") or "").endswith(" (orca)"):
            out.append(f"代表結果の {o['display_name']} とは計算プログラムが違います（Gaussian と ORCA）。"
                       "同じ汎関数名でも定義や数値設定が違うので、エネルギーを直接比べないでください。")
        elif ob != mb:
            out.append(f"代表結果の {o['display_name']} とは基底が違います（{pretty_basis(ob)} と {pretty_basis(mb)}）。"
                       "エネルギーを直接比べないでください。")
    seen = set()
    uniq = []
    for x in out:
        if x not in seen:
            uniq.append(x)
            seen.add(x)
    return uniq
