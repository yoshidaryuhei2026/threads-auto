"""F7. 学習ループ：伸びた投稿の抽出と、投稿タイプ比率の提案（自動では変えない）。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple

from .config import LABEL_TO_TYPE, TYPE_LABELS
from .timeutil import parse_sheet_datetime


def _num(v: Any) -> float:
    try:
        return float(str(v).replace(",", "").replace("%", "") or 0)
    except ValueError:
        return 0.0


def engagement_rate(m: Dict[str, Any]) -> float:
    views = _num(m.get("views"))
    if views <= 0:
        return 0.0
    eng = sum(_num(m.get(k)) for k in ("likes", "replies", "reposts", "quotes"))
    return eng / views


def latest_per_post(daily_rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """日次数値シートから、投稿ごとの最新の記録だけを取り出す。"""
    out: Dict[str, Dict[str, Any]] = {}
    for r in daily_rows:
        pid = r.get("投稿ID")
        if not pid:
            continue
        if pid not in out or (r.get("記録日") or "") >= (out[pid].get("記録日") or ""):
            out[pid] = r
    return out


def type_key(label: str) -> str:
    return LABEL_TO_TYPE.get(label, label)


def top_posts(daily_rows, queue_rows, *, since: datetime, tzname: str, n: int, min_views: int
              ) -> List[Dict[str, Any]]:
    bodies = {r.get("投稿ID"): r for r in queue_rows if r.get("投稿ID")}
    cands = []
    for pid, m in latest_per_post(daily_rows).items():
        posted = parse_sheet_datetime(m.get("投稿日時", ""), tzname)
        if posted and posted < since:
            continue
        if _num(m.get("views")) < min_views:
            continue
        q = bodies.get(pid, {})
        cands.append({
            "post_id": pid,
            "type": m.get("タイプ") or q.get("タイプ") or "",
            "body": q.get("本文") or m.get("本文冒頭") or "",
            "views": int(_num(m.get("views"))),
            "er": engagement_rate(m),
        })
    cands.sort(key=lambda x: x["er"], reverse=True)
    return cands[:n]


def type_stats(daily_rows, *, since: datetime, tzname: str) -> Dict[str, Tuple[float, int]]:
    acc: Dict[str, List[float]] = {}
    for m in latest_per_post(daily_rows).values():
        posted = parse_sheet_datetime(m.get("投稿日時", ""), tzname)
        if posted and posted < since:
            continue
        t = m.get("タイプ") or "不明"
        acc.setdefault(t, []).append(engagement_rate(m))
    return {t: (sum(v) / len(v), len(v)) for t, v in acc.items() if v}


def ratio_suggestion(stats: Dict[str, Tuple[float, int]], current: Dict[str, int]) -> str:
    rows = [(t, er, n) for t, (er, n) in stats.items() if t in LABEL_TO_TYPE and n >= 2]
    if len(rows) < 2:
        return "データがまだ少ないため、比率の提案はありません（各タイプ2投稿以上で提案します）"
    rows.sort(key=lambda x: x[1], reverse=True)
    best, worst = rows[0], rows[-1]
    lines = ["タイプ別の平均エンゲージメント率（直近）:"]
    for t, er, n in rows:
        lines.append(f"・{t}: {er:.1%}（{n}投稿）")
    bk, wk = type_key(best[0]), type_key(worst[0])
    if best[1] > worst[1] * 1.3 and current.get(wk, 0) > 1:
        lines.append(f"💡提案: 「{best[0]}」を+1、「{worst[0]}」を-1 にしてみては？ "
                     f"（config.yaml の type_ratio: {bk} {current.get(bk, 0)}→{current.get(bk, 0) + 1}, "
                     f"{wk} {current.get(wk, 0)}→{current.get(wk, 0) - 1}）")
    else:
        lines.append("💡提案: 大きな差はないので、今の比率のままでOKです")
    lines.append("※自動では変更しません。変える場合は config.yaml を編集してください")
    return "\n".join(lines)


def label(type_key_: str) -> str:
    return TYPE_LABELS.get(type_key_, type_key_)


def weeks_ago(now: datetime, weeks: int) -> datetime:
    return now - timedelta(weeks=weeks)
