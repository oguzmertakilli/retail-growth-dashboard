"""Rapor biçimlendirme: Türkçe sayı, sterlin, yüzde ve markdown tablo."""


def n(x) -> str:
    return f"{int(x):,}".replace(",", ".")


def gbp(x) -> str:
    return f"{'-' if round(x) < 0 else ''}£{abs(round(x)):,}".replace(",", ".")


def pct(x) -> str:
    text = f"{abs(100 * x):.1f}".replace(".", ",")
    return ("-" if x < 0 and text != "0,0" else "") + "%" + text


def table(header, rows) -> str:
    clean = [[str(c).replace("|", "/") for c in r] for r in rows]
    return "\n".join(
        ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
        + ["| " + " | ".join(r) + " |" for r in clean]
    )


def gbp2(x) -> str:
    """Kuruşlu tutar; mutabakat tabloları için."""
    x = round(x, 2) + 0.0
    text = f"{abs(x):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{'-' if x < 0 else ''}£{text}"
