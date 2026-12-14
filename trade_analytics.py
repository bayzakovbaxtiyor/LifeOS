"""Demo va backtest savdo jurnalining sodda statistik hisoblari."""

from collections import Counter
import math


def hisobla_trade_stats(entries, mode="all"):
    """Faqat berilgan jurnal yozuvlaridan ko'rsatkichlarni hisoblaydi."""
    if mode not in {"all", "demo", "backtest"}:
        raise ValueError("Filtr all, demo yoki backtest bo'lishi kerak.")
    if not isinstance(entries, (list, tuple)):
        raise ValueError("Jurnal yozuvlari ro'yxat bo'lishi kerak.")

    filtered = [entry for entry in entries if mode == "all" or entry.get("mode") == mode]
    count = len(filtered)
    if not count:
        sabab = "Jurnal bo'sh; bu ko'rsatkichni hisoblash uchun yozuv yo'q."
        return {
            "mode": mode,
            "total_entries": 0,
            "wins": 0,
            "losses": 0,
            "breakeven": 0,
            "gross_profit_r": 0.0,
            "gross_loss_r": 0.0,
            "win_rate_percent": None,
            "average_planned_rr": None,
            "profit_factor": None,
            "longest_losing_streak": None,
            "mistake_tag_counts": {},
            "unavailable_reasons": {
                "win_rate_percent": sabab,
                "average_planned_rr": sabab,
                "profit_factor": sabab,
                "longest_losing_streak": sabab,
            },
        }

    results = [_cheklangan_son(entry.get("result_r"), "Natija R") for entry in filtered]
    ratios = [
        _cheklangan_son(entry.get("planned_rr"), "Rejalangan nisbat")
        for entry in filtered
    ]
    wins = sum(result > 0 for result in results)
    losses = sum(result < 0 for result in results)
    gross_profit = sum(result for result in results if result > 0)
    gross_loss = sum(abs(result) for result in results if result < 0)

    longest_streak = 0
    current_streak = 0
    for result in results:
        if result < 0:
            current_streak += 1
            longest_streak = max(longest_streak, current_streak)
        else:
            current_streak = 0

    mistake_counts = Counter()
    for entry in filtered:
        tags = entry.get("mistake_tags", [])
        if not isinstance(tags, (list, tuple)):
            continue
        for tag in tags:
            if isinstance(tag, str) and tag.strip():
                mistake_counts[tag.strip()] += 1

    reasons = {}
    if gross_loss == 0:
        profit_factor = None
        reasons["profit_factor"] = (
            "Zararli R yig'indisi nol; bo'luvchi bo'lmagani uchun foyda omili hisoblanmaydi."
        )
    else:
        profit_factor = round(gross_profit / gross_loss, 4)

    return {
        "mode": mode,
        "total_entries": count,
        "wins": wins,
        "losses": losses,
        "breakeven": count - wins - losses,
        "gross_profit_r": round(gross_profit, 4),
        "gross_loss_r": round(gross_loss, 4),
        "win_rate_percent": round(wins / count * 100, 1),
        "average_planned_rr": round(sum(ratios) / count, 4),
        "profit_factor": profit_factor,
        "longest_losing_streak": longest_streak,
        "mistake_tag_counts": dict(sorted(mistake_counts.items(), key=lambda item: item[0].casefold())),
        "unavailable_reasons": reasons,
    }


def _cheklangan_son(qiymat, nom):
    if isinstance(qiymat, bool) or not isinstance(qiymat, (int, float)):
        raise ValueError(f"{nom} son bo'lishi kerak.")
    natija = float(qiymat)
    if not math.isfinite(natija):
        raise ValueError(f"{nom} chekli son bo'lishi kerak.")
    return natija


def format_trade_stats(stats):
    """Statistik lug'atni Telegram uchun tushunarli o'zbekcha matnga aylantiradi."""
    if not isinstance(stats, dict):
        raise ValueError("Savdo statistikasi lug'at bo'lishi kerak.")
    nomlar = {"all": "Barcha mashqlar", "demo": "Demo", "backtest": "Backtest"}
    qatorlar = [f"Savdo o'quv jurnali — {nomlar.get(stats.get('mode'), 'Barcha mashqlar')}"]
    qatorlar.append(f"Yozuvlar: {stats.get('total_entries', 0)}")
    if not stats.get("total_entries"):
        qatorlar.append("Jurnal bo'sh. Hisoblanmaydigan ko'rsatkichlarning sababi:")
        sabablar = stats.get("unavailable_reasons", {})
        for kalit, nom in (
            ("win_rate_percent", "Yutuqlar ulushi"),
            ("average_planned_rr", "O'rtacha rejalangan foyda va risk nisbati"),
            ("profit_factor", "Foyda omili"),
            ("longest_losing_streak", "Eng uzun zararlar ketma-ketligi"),
        ):
            sabab = sabablar.get(kalit)
            if not sabab:
                sabab = "Jurnal bo'sh."
            qatorlar.append(f"{nom}: hisoblanmaydi — {sabab}")
        qatorlar.append("Mashq qo'shish uchun /trade_log buyrug'idan foydalaning.")
        return "\n".join(qatorlar)

    sabablar = stats.get("unavailable_reasons", {})

    def korsat(kalit, nom, qiymat, birlik=""):
        if qiymat is None:
            sabab = sabablar.get(kalit) or "ma'lumot yetarli emas."
            return f"{nom}: hisoblanmaydi — {sabab}"
        matn = str(qiymat).replace(".", ",")
        return f"{nom}: {matn}{birlik}"

    qatorlar.extend(
        [
            f"Yutuqlar: {stats['wins']} / {stats['total_entries']}",
            korsat("win_rate_percent", "Yutuqlar ulushi", stats["win_rate_percent"], "%"),
            korsat(
                "average_planned_rr",
                "O'rtacha rejalangan foyda va risk nisbati",
                stats["average_planned_rr"],
            ),
            korsat("profit_factor", "Foyda omili", stats["profit_factor"]),
            korsat(
                "longest_losing_streak",
                "Eng uzun zararlar ketma-ketligi",
                stats["longest_losing_streak"],
            ),
            f"Foydali R yig'indisi: {str(stats['gross_profit_r']).replace('.', ',')}",
            f"Zararli R modullari yig'indisi: {str(stats['gross_loss_r']).replace('.', ',')}",
        ]
    )
    xatolar = stats.get("mistake_tag_counts", {})
    if xatolar:
        tartiblangan = list(xatolar.items())
        qatorlar.append("Egasi belgilagan xatolar: " + ", ".join(
            f"{nom} ({son})" for nom, son in tartiblangan[:20]
        ))
        if len(tartiblangan) > 20:
            qatorlar.append(f"Yana {len(tartiblangan) - 20} xil xato belgisi mavjud.")
    else:
        qatorlar.append("Egasi xato belgisi kiritmagan.")
    return "\n".join(qatorlar)
