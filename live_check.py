"""Demo va backtest o'quv mezonlarini baholaydi; savdo amallarini bajarmaydi."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo


TASHKENT = ZoneInfo("Asia/Tashkent")
KONFIGSIZ_MEZONLAR = {
    "strategy_document_source": None,
    "min_backtest_count": None,
    "min_demo_period_days": None,
    "min_demo_profit_factor": None,
    "min_risk_compliance_percent": None,
    "min_discipline_percent": None,
    "observation_window_days": None,
}


def hisobla_live_check(entries, config=None, today=None):
    """Jurnal dalillari va egasi tasdiqlagan chegaralar bo'yicha besh holatni chiqaradi."""
    if not isinstance(entries, (list, tuple)):
        raise ValueError("Savdo jurnali yozuvlari ro'yxat bo'lishi kerak.")
    if config is None:
        config = KONFIGSIZ_MEZONLAR.copy()
    if not isinstance(config, dict) or set(config) != set(KONFIGSIZ_MEZONLAR):
        raise ValueError("Tasdiqlangan o'quv mezonlari sozlamasi noto'g'ri.")
    if today is None:
        today = datetime.now(TASHKENT).date()
    if not isinstance(today, date):
        raise ValueError("Baholash sanasi sana turida bo'lishi kerak.")

    window_days = config["observation_window_days"]
    window_start = today - timedelta(days=window_days - 1) if window_days else None
    dated = [(entry, _mahalliy_sana(entry.get("created_at"))) for entry in entries]
    if window_start is None:
        window_entries = []
    else:
        window_entries = [
            entry for entry, local_date in dated
            if local_date is not None and window_start <= local_date <= today
        ]
    backtests = [entry for entry in window_entries if entry.get("mode") == "backtest"]
    demos = [entry for entry in window_entries if entry.get("mode") == "demo"]
    source_window = (
        f"{window_start.isoformat()} dan {today.isoformat()} gacha, Toshkent sanasi"
        if window_start is not None
        else "kuzatuv oynasi belgilanmagan"
    )

    strategy_source = config["strategy_document_source"]
    strategy = _criterion(
        "strategy_document",
        "Strategiya hujjati",
        "Hujjat manbasi egasi tomonidan kiritilib tasdiqlanishi kerak",
        "Manba egasi kiritib tasdiqlagan: " + strategy_source if strategy_source else "Manba kiritilmagan",
        "Egasi bergan manba: " + strategy_source if strategy_source else "Hujjat manbasi yo'q",
        "met" if strategy_source else "not_configured",
        "Hujjat mavjudligi egasining tasdig'iga asoslanadi; fayl mazmuni mustaqil tekshirilmaydi.",
    )

    backtest_threshold = config["min_backtest_count"]
    backtest_observed = len(backtests) if window_days is not None else None
    backtest_source = _manba("trade_journal backtest", backtests, source_window)
    backtest_status = _threshold_status(
        backtest_threshold,
        backtest_observed,
        enough_data=window_days is not None,
        met=(backtest_observed is not None and backtest_observed >= backtest_threshold)
        if backtest_threshold is not None else False,
    )
    backtest = _criterion(
        "backtest_count",
        "Backtest mashqlari soni",
        f"Eng kami {backtest_threshold}" if backtest_threshold is not None else None,
        backtest_observed,
        backtest_source,
        backtest_status,
        _status_reason(backtest_status, "Backtest mashqlari soni belgilangan chegaraga yetdi."),
    )

    demo_dates = [
        local_date for entry, local_date in dated
        if entry in demos and local_date is not None
    ]
    demo_span = (max(demo_dates) - min(demo_dates)).days + 1 if demo_dates else None
    profit_sum = sum(float(entry["result_r"]) for entry in demos if float(entry["result_r"]) > 0)
    loss_sum = sum(abs(float(entry["result_r"])) for entry in demos if float(entry["result_r"]) < 0)
    demo_pf = round(profit_sum / loss_sum, 4) if demos and loss_sum > 0 else None
    demo_thresholds_set = (
        config["min_demo_period_days"] is not None
        and config["min_demo_profit_factor"] is not None
    )
    if not demo_thresholds_set:
        demo_status = "not_configured"
    elif window_days is None or not demos or demo_span is None or demo_pf is None:
        demo_status = "insufficient_data"
    elif (
        demo_span < config["min_demo_period_days"]
        or demo_pf < config["min_demo_profit_factor"]
    ):
        demo_status = "below_threshold"
    else:
        demo_status = "met"
    demo = _criterion(
        "demo_period_and_profit_factor",
        "Demo kuzatuv muddati va foyda omili",
        {
            "min_period_days": config["min_demo_period_days"],
            "min_profit_factor": config["min_demo_profit_factor"],
        },
        {"observed_period_days": demo_span, "profit_factor": demo_pf},
        _manba("trade_journal demo", demos, source_window),
        demo_status,
        _demo_reason(demo_status, demo_span, demo_pf, config),
    )

    risk = _percent_criterion(
        key="risk_rule_compliance",
        name="Risk qoidalariga rioya",
        entries=window_entries,
        field="risk_rules_followed",
        threshold=config["min_risk_compliance_percent"],
        source_window=source_window,
        yes_value=1,
    )
    discipline = _percent_criterion(
        key="discipline_score",
        name="Intizom bahosi",
        entries=window_entries,
        field="discipline",
        threshold=config["min_discipline_percent"],
        source_window=source_window,
        yes_value=1,
    )

    criteria = [strategy, backtest, demo, risk, discipline]
    met_count = sum(item["status"] == "met" for item in criteria)
    return {
        "report_type": "training_only",
        "evaluated_on": today.isoformat(),
        "observation_window_days": window_days,
        "window_start": window_start.isoformat() if window_start else None,
        "window_end": today.isoformat() if window_start else None,
        "criteria": criteria,
        "met_count": met_count,
        "summary": (
            f"5 mezondan {met_count} tasi belgilangan chegaraga yetdi. "
            "Bu faqat demo va backtest o'quv hisoboti; real savdoga ruxsat yoki tavsiya emas."
        ),
    }


def format_live_check_report(report):
    """Besh mezonning chegarasi, kuzatilgan qiymati, manbasi va holatini chiqaradi."""
    if not isinstance(report, dict) or len(report.get("criteria", [])) != 5:
        raise ValueError("O'quv hisoboti beshta mezondan iborat bo'lishi kerak.")
    status_names = {
        "met": "Bajarildi",
        "below_threshold": "Chegaradan past",
        "insufficient_data": "Ma'lumot yetarli emas",
        "not_configured": "Chegara belgilanmagan",
    }
    lines = ["Demo va backtest o'quv intizomi hisoboti"]
    if report.get("window_start") and report.get("window_end"):
        lines.append(
            f"Kuzatuv oynasi: {report['window_start']} — {report['window_end']} (Toshkent sanasi)"
        )
    else:
        lines.append("Kuzatuv oynasi: belgilanmagan")
    for number, item in enumerate(report["criteria"], 1):
        lines.append(f"\n{number}. {item['name']} — {status_names[item['status']]}")
        lines.append("Chegara: " + _matnli_qiymat(item.get("threshold")))
        lines.append("Kuzatilgan qiymat: " + _matnli_qiymat(item.get("observed_value")))
        lines.append("Manba: " + _matnli_qiymat(item.get("source")))
        if item.get("explanation"):
            lines.append("Izoh: " + item["explanation"])
    lines.append("\n" + report["summary"])
    lines.append("Broker ulanishi va buyurtma yuborish yo'q. Bu hisobot savdo ruxsati bermaydi.")
    return "\n".join(lines)


def _mahalliy_sana(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        timestamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(TASHKENT).date()


def _criterion(key, name, threshold, observed, source, status, explanation):
    return {
        "key": key,
        "name": name,
        "threshold": threshold,
        "observed_value": observed,
        "source": source,
        "status": status,
        "explanation": explanation,
    }


def _threshold_status(threshold, observed, enough_data, met):
    if threshold is None:
        return "not_configured"
    if not enough_data or observed is None:
        return "insufficient_data"
    return "met" if met else "below_threshold"


def _status_reason(status, met_text):
    if status == "met":
        return met_text
    if status == "below_threshold":
        return "Kuzatilgan qiymat tasdiqlangan eng kam chegaraga yetmadi."
    if status == "not_configured":
        return "Chegara egasi tomonidan kiritilmagan; mezon bajarildi deb hisoblanmaydi."
    return "Kuzatuv oynasi yoki jurnal yozuvlari yetarli emas."


def _demo_reason(status, period, profit_factor, config):
    if status == "met":
        return "Demo davri va foyda omili tasdiqlangan chegaralarga yetdi."
    if status == "below_threshold":
        return "Demo davri yoki foyda omili tasdiqlangan chegaraga yetmadi."
    if status == "not_configured":
        return "Demo davri va foyda omilining ikkala chegarasi ham kiritilishi kerak."
    if not period:
        return "Kuzatuv oynasida demo yozuvlari yo'q yoki sanasi yetishmaydi."
    if profit_factor is None:
        return "Demo yozuvlarida zarar yo'q; foyda omilining maxraji aniqlanmaydi."
    return "Demo ko'rsatkichlarini baholash uchun ma'lumot yetarli emas."


def _percent_criterion(*, key, name, entries, field, threshold, source_window, yes_value):
    known = [entry for entry in entries if entry.get(field) is not None]
    missing = len(entries) - len(known)
    value = round(sum(entry[field] == yes_value for entry in known) / len(known) * 100, 1) if known else None
    observed = {
        "percent": value,
        "known_entries": len(known),
        "missing_entries": missing,
        "total_entries": len(entries),
    }
    source = _manba("trade_journal", entries, source_window)
    if threshold is None:
        status = "not_configured"
        explanation = "Chegara egasi tomonidan kiritilmagan; mezon bajarildi deb hisoblanmaydi."
    elif not entries or missing:
        status = "insufficient_data"
        explanation = (
            f"{missing} ta yozuvda {field} belgisi yo'q; barcha tegishli yozuvlar to'ldirilishi kerak."
            if entries else "Kuzatuv oynasida savdo mashqlari yo'q."
        )
    else:
        status = "met" if value >= threshold else "below_threshold"
        explanation = (
            f"Kuzatilgan foiz {threshold} foizlik chegaraga yetdi."
            if status == "met"
            else f"Kuzatilgan foiz {threshold} foizlik chegaradan past."
        )
    return _criterion(
        key,
        name,
        f"Eng kami {threshold}%" if threshold is not None else None,
        observed,
        source,
        status,
        explanation,
    )


def _manba(label, entries, source_window):
    ids = [f"#{entry['id']}" for entry in entries if isinstance(entry.get("id"), int)]
    if len(ids) > 20:
        shown = ", ".join(ids[:20]) + f" va yana {len(ids) - 20} ta"
    else:
        shown = ", ".join(ids) if ids else "yozuv yo'q"
    return f"{label}; {source_window}; {shown}"


def _matnli_qiymat(value):
    if value is None:
        return "ma'lumot yetarli emas"
    if isinstance(value, dict):
        if "percent" in value:
            percent = value["percent"]
            percent_text = "ma'lumot yetarli emas" if percent is None else f"{str(percent).replace('.', ',')}%"
            return (
                f"{percent_text}; belgilangan {value['known_entries']} / "
                f"{value['total_entries']}; noma'lum {value['missing_entries']}"
            )
        if "observed_period_days" in value:
            period = value["observed_period_days"]
            factor = value["profit_factor"]
            period_text = "aniqlanmagan" if period is None else f"{period} kun"
            factor_text = "aniqlanmagan" if factor is None else str(factor).replace(".", ",")
            return f"davr {period_text}; foyda omili {factor_text}"
        return "; ".join(f"{key}: {_matnli_qiymat(item)}" for key, item in value.items())
    return str(value).replace(".", ",") if isinstance(value, float) else str(value)
