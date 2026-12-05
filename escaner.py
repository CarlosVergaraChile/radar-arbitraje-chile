import os
import json
import requests
from datetime import datetime, timezone, timedelta

API_KEY = os.environ.get("ODDS_API_KEY")
PRESUPUESTO_CLP = 90000
DEPORTES = ["soccer_chile_campeonato", "soccer_epl", "soccer_spain_la_liga", "tennis_atp_french_open", "basketball_nba"]

def redondear_500(valor):
    return int(round(valor / 500.0) * 500)

def consultar_cuotas():
    oportunidades = []
    if not API_KEY:
        return oportunidades

    for deporte in DEPORTES:
        url = f"https://the-odds-api.com{deporte}/odds/"
        params = {
            "apiKey": API_KEY,
            "regions": "eu,uk",
            "markets": "h2h",
            "oddsFormat": "decimal"
        }
        try:
            resp = requests.get(url, params=params, timeout=15)
            if resp.status_code != 200:
                continue
            eventos = resp.json()
        except Exception:
            continue

        for ev in eventos:
            home = ev.get("home_team")
            away = ev.get("away_team")
            commence = ev.get("commence_time")
            mejores = {}

            for bookie in ev.get("bookmakers", []):
                casa = bookie.get("title")
                for m in bookie.get("markets", []):
                    if m.get("key") != "h2h":
                        continue
                    for out in m.get("outcomes", []):
                        nombre = out.get("name")
                        precio = float(out.get("price", 0))
                        if nombre not in mejores or precio > mejores[nombre]["cuota"]:
                            mejores[nombre] = {"cuota": precio, "casa": casa}

            if len(mejores) < 2:
                continue

            inv_sum = sum(1.0 / v["cuota"] for v in mejores.values())

            # 1. Detección de Surebet pura (inv_sum < 0.995 para cubrir redondeos)
            if inv_sum < 0.995:
                roi = ((1.0 / inv_sum) - 1.0) * 100
                detalles = []
                total_real = 0
                for resultado, info in mejores.items():
                    stake = redondear_500((PRESUPUESTO_CLP * (1.0 / info["cuota"])) / inv_sum)
                    total_real += stake
                    detalles.append({
                        "resultado": resultado,
                        "casa": info["casa"],
                        "cuota": info["cuota"],
                        "apuesta_clp": stake,
                        "retorno_clp": int(stake * info["cuota"])
                    })
                min_retorno = min(d["retorno_clp"] for d in detalles)
                ganancia = min_retorno - total_real
                if ganancia > 0:
                    oportunidades.append({
                        "tipo": "SUREBET",
                        "deporte": deporte,
                        "evento": f"{home} vs {away}",
                        "fecha_utc": commence,
                        "rentabilidad_pct": round(roi, 2),
                        "inversion_clp": total_real,
                        "ganancia_neta_clp": ganancia,
                        "apuestas": detalles
                    })

            # 2. Detección de cruce Matched Betting (2 vías con cuotas altas y baja pérdida)
            elif len(mejores) == 2 and inv_sum <= 1.03:
                items = list(mejores.items())
                (res_a, info_a), (res_b, info_b) = items[0], items[1]
                if info_a["cuota"] >= 1.85 and info_b["cuota"] >= 1.85:
                    stake_a = redondear_500(PRESUPUESTO_CLP / 2)
                    stake_b = redondear_500((stake_a * info_a["cuota"]) / info_b["cuota"])
                    perdida_calif = (stake_a + stake_b) - int(stake_a * info_a["cuota"])
                    oportunidades.append({
                        "tipo": "MATCHED_BETTING",
                        "deporte": deporte,
                        "evento": f"{home} vs {away}",
                        "fecha_utc": commence,
                        "rentabilidad_pct": round((1.0 - inv_sum) * 100, 2),
                        "inversion_clp": stake_a + stake_b,
                        "ganancia_neta_clp": -abs(perdida_calif),
                        "apuestas": [
                            {"resultado": res_a, "casa": info_a["casa"], "cuota": info_a["cuota"], "apuesta_clp": stake_a, "retorno_clp": int(stake_a * info_a["cuota"])},
                            {"resultado": res_b, "casa": info_b["casa"], "cuota": info_b["cuota"], "apuesta_clp": stake_b, "retorno_clp": int(stake_b * info_b["cuota"])}
                        ]
                    })

    tz_chile = timezone(timedelta(hours=-3))
    salida = {
        "actualizado_chile": datetime.now(tz_chile).strftime("%Y-%m-%d %H:%M:%S"),
        "presupuesto_base_clp": PRESUPUESTO_CLP,
        "total_oportunidades": len(oportunidades),
        "oportunidades": sorted(oportunidades, key=lambda x: x["rentabilidad_pct"], reverse=True)
    }
    with open("oportunidades.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    consultar_cuotas()
