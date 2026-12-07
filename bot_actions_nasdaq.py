import os
import json
import urllib.request
from operator import itemgetter
from datetime import datetime, timedelta, timezone
import requests
import yfinance as yf
import pandas as pd

# ==============================================================================
# PARAMETRES IDENTIQUES A TON APPLICATION "NASDAQ MOMENTUM PRO V2"
# ==============================================================================
MODE_EXECUTION = os.environ.get("MODE_EXECUTION", "AUTO")  # "MATIN", "SOIR", ou "AUTO"
FICHIER_ETAT = "etat_actions.json"

PROFIL = "DYNAMIQUE"                 # "DYNAMIQUE" (levier 2.0x) ou "SECURISE" (0.8x - 2.0x)
CAPITAL = 10000.0                    # Capital de reference ($)
LEVIER_DYN = 2.0                     # Levier fixe si PROFIL == "DYNAMIQUE"
VOL_CIBLE_PCT = 22.0                 # Volatilite cible (%) si PROFIL == "SECURISE"
NB_ACTIONS = 4                       # Top N actions elues
TAILLE_PANIER = 30                   # Top 30 par capitalisation boursiere
STOP_PCT = 0.10                      # Trailing Stop : -10% depuis le sommet
JOURS_QUARANTAINE = 15               # 15 jours de quarantaine apres un stop
PRIX_MIN = 10.0                      # Cours minimum ($)
# ==============================================================================

VIVIER_SECOURS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "AVGO", "TSLA", "COST", "NFLX",
    "ASML", "AMD", "AZN", "LIN", "PEP", "ADBE", "CSCO", "TMUS", "QCOM", "INTU",
    "TXN", "AMAT", "ISRG", "AMGN", "HON", "BKNG", "VRTX", "PANW", "ADP", "ADI",
    "MU", "LRCX", "KLAC", "MELI", "SNPS", "CDNS", "CRWD", "REGN", "MDLZ", "PYPL",
    "PLTR", "APP", "ARM", "MRVL", "ORLY", "CTAS", "MAR", "CSX", "FTNT", "WDAY",
    "ABNB", "TEAM", "DDOG", "ROP", "NXPI", "STX", "WDC", "MSTR", "SHOP"
]

def obtenir_nasdaq_100_en_ligne():
    try:
        url = "https://" + "en.wikipedia.org/wiki/Nasdaq-100"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=8).read().decode("utf-8")
        tables = pd.read_html(html)
        for df in tables:
            for col in ("Ticker", "Symbol"):
                if col in df.columns and len(df) >= 80:
                    tickers = [str(t).strip().replace(".", "-") for t in df[col].dropna()]
                    return list(dict.fromkeys(tickers))
    except Exception:
        pass
    return VIVIER_SECOURS

def envoyer_telegram(message: str):
    print(message)
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if token.startswith("bot"):
        token = token[3:]
    token = token.lstrip(":/")
    if not token or not chat_id:
        print("Secret manquant")
        return
    hote = "api." + "telegram.org"
    url = "https://" + hote + "/bot" + token + "/sendMessage"
    r = requests.post(url, json={"chat_id": chat_id, "text": message}, timeout=15)
    print("Reponse Telegram :", r.status_code, r.text)

def charger_etat():
    if os.path.exists(FICHIER_ETAT):
        try:
            with open(FICHIER_ETAT, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"portefeuille": {}, "quarantaine": {}, "regime_haussier": True}

def sauvegarder_etat(etat):
    with open(FICHIER_ETAT, "w", encoding="utf-8") as f:
        json.dump(etat, f, indent=2)

def calculer_levier_securise(qqq_closes):
    hist = qqq_closes.tail(22)
    if len(hist) < 20:
        return 1.5
    rends = hist.pct_change().dropna()
    vol_ann = float(rends.std() * (252 ** 0.5))
    if vol_ann <= 0:
        return 2.0
    lev = (VOL_CIBLE_PCT / 100.0) / vol_ann
    return round(max(0.8, min(2.0, lev)), 2)

def verifier_actions(etat, moment="MATIN", est_lundi=False):
    aujourdhui_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    aujourdhui_dt = datetime.strptime(aujourdhui_str, "%Y-%m-%d")

    qqq = yf.download("QQQ", period="15mo", interval="1d", progress=False)
    if isinstance(qqq.columns, pd.MultiIndex):
        qqq.columns = qqq.columns.get_level_values(0)
    qqq_closes = qqq["Close"].dropna()
    sma200_series = qqq_closes.rolling(200).mean()

    prix_qqq = float(qqq_closes.iloc[-1])
    sma200_qqq = float(sma200_series.iloc[-1])
    ecart_pct = ((prix_qqq - sma200_qqq) / sma200_qqq) * 100

    ptf = etat.get("portefeuille", {})
    quarantaine = etat.get("quarantaine", {})

    # 1. Verification des Trailing Stops (-10%) sur les positions en cours
    stops_touches = []
    resume_positions = []
    if ptf:
        tickers_ptf = list(ptf.keys())
        df_ptf = yf.download(tickers_ptf, period="5d", interval="1d", progress=False)
        closes_p = df_ptf["Close"] if len(tickers_ptf) > 1 else df_ptf[["Close"]].rename(columns={"Close": tickers_ptf[0]})
        highs_p = df_ptf["High"] if len(tickers_ptf) > 1 else df_ptf[["High"]].rename(columns={"High": tickers_ptf[0]})
        lows_p = df_ptf["Low"] if len(tickers_ptf) > 1 else df_ptf[["Low"]].rename(columns={"Low": tickers_ptf[0]})

        for sym in list(ptf.keys()):
            if sym not in closes_p.columns:
                continue
            c_val = float(closes_p[sym].dropna().iloc[-1])
            h_val = float(highs_p[sym].dropna().iloc[-1])
            l_val = float(lows_p[sym].dropna().iloc[-1])

            if h_val > ptf[sym]["plus_haut"]:
                ptf[sym]["plus_haut"] = h_val

            seuil_stop = ptf[sym]["plus_haut"] * (1.0 - STOP_PCT)
            perf_achat = ((c_val - ptf[sym]["prix_achat"]) / ptf[sym]["prix_achat"]) * 100

            if c_val <= seuil_stop or l_val <= seuil_stop:
                fin_q = (aujourdhui_dt + timedelta(days=JOURS_QUARANTAINE)).strftime("%Y-%m-%d")
                quarantaine[sym] = fin_q
                stops_touches.append((sym, c_val, seuil_stop, perf_achat, fin_q))
                ptf.pop(sym)
            else:
                alerte = " ⚠️" if perf_achat <= -8.0 else ""
                resume_positions.append(f"• {sym} : {c_val:.2f}$ ({perf_achat:+.2f}%) | Stop -10% : {seuil_stop:.2f}${alerte}")

    if stops_touches:
        lignes_st = ["🚨 ALERTE TRAILING STOP (-10%) — ACTIONS NASDAQ\n"]
        for sym, px, st, perf, fq in stops_touches:
            lignes_st.append(f"🔴 VENDRE {sym} (Stop -10% touche a {st:.2f}$ | Cours {px:.2f}$ | Perf {perf:+.2f}% | Quarantaine jusqu'au {fq})")
        envoyer_telegram("\n".join(lignes_st))

    # 2. Filtre Anti-Krach (QQQ < SMA 200) -> Envoie systematiquement le point quotidien
    if prix_qqq < sma200_qqq:
        titre = f"🛑 POINT {moment} — BEAR MARKET (QQQ < SMA 200)"
        envoyer_telegram(
            f"{titre}\n\n"
            f"• QQQ : {prix_qqq:.2f}$ vs SMA 200 : {sma200_qqq:.2f}$ ({ecart_pct:+.2f}%)\n"
            f"• Position cible : 100 % sur SHV (Cash refuge) — Aucune action."
        )
        etat["regime_haussier"] = False
        etat["portefeuille"] = {}
        etat["quarantaine"] = quarantaine
        return

    # 3. En marche haussier (QQQ > SMA 200) :
    #    - Si Lundi Matin : Calcul complet du reequilibrage Top 4
    #    - Sinon (Mardi-Vendredi matin ou Tous les soirs) : Envoi du suivi quotidien du portefeuille
    if not (est_lundi and moment == "MATIN"):
        lignes_suivi = [
            f"📊 POINT {moment} — ACTIONS NASDAQ ({PROFIL})",
            f"• QQQ : {prix_qqq:.2f}$ > SMA 200 : {sma200_qqq:.2f}$ ({ecart_pct:+.2f}%)\n",
            "Positions en portefeuille :"
        ]
        if resume_positions:
            lignes_suivi.extend(resume_positions)
        else:
            lignes_suivi.append("• Aucune action en cours (prochain reequilibrage lundi matin).")
        envoyer_telegram("\n".join(lignes_suivi))
        etat["regime_haussier"] = True
        etat["portefeuille"] = ptf
        etat["quarantaine"] = quarantaine
        return

    # 4. Calcul complet du Lundi matin (Top 30 Cap -> Perf 65j -> Top 4)
    vivier = obtenir_nasdaq_100_en_ligne()
    infos_actions = []
    for t in vivier:
        try:
            info = yf.Ticker(t).fast_info
            mcap = info.get("marketCap", 0)
            last_p = info.get("lastPrice", 0)
            if mcap and last_p and last_p > PRIX_MIN:
                infos_actions.append((t, float(mcap)))
        except Exception:
            continue

    infos_tries = sorted(infos_actions, key=itemgetter(1), reverse=True)[:TAILLE_PANIER]
    tickers_retenus = [t for t, _ in infos_tries]

    closes = yf.download(tickers_retenus, period="5mo", interval="1d", progress=False)["Close"]
    if isinstance(closes.columns, pd.MultiIndex):
        closes.columns = closes.columns.get_level_values(0)

    scores = []
    for t in tickers_retenus:
        if t not in closes.columns:
            continue
        if t in quarantaine and aujourdhui_str < quarantaine[t]:
            continue
        ser = closes[t].dropna()
        if len(ser) >= 21:
            sub = ser.tail(65)
            p1 = float(sub.iloc[-1])
            p0 = float(sub.iloc[0])
            roc_65 = ((p1 - p0) / p0) * 100
            if roc_65 > 0 and p1 > PRIX_MIN:
                scores.append((t, roc_65, p1))

    scores_tries = sorted(scores, key=itemgetter(1), reverse=True)
    elus = scores_tries[:NB_ACTIONS]
    tickers_elus = [t for t, _, _ in elus]

    levier = LEVIER_DYN if PROFIL == "DYNAMIQUE" else calculer_levier_securise(qqq_closes)
    montant_par_action = (CAPITAL * levier) / max(1, len(elus))

    a_vendre = [s for s in list(ptf.keys()) if s not in tickers_elus]
    for s in a_vendre:
        ptf.pop(s)

    lignes = [
        f"🟢 FEUILLE DE ROUTE LUNDI — TOP {NB_ACTIONS} NASDAQ ({PROFIL})",
        f"• QQQ : {prix_qqq:.2f}$ > SMA 200 : {sma200_qqq:.2f}$ ({ecart_pct:+.2f}%)",
        f"• Levier actif : {levier:.2f}x | Montant/action : {montant_par_action:,.0f} $\n",
        "Portefeuille cible :"
    ]

    for idx, (sym, roc, px) in enumerate(elus, start=1):
        if sym not in ptf:
            ptf[sym] = {"date_achat": aujourdhui_str, "prix_achat": px, "plus_haut": px, "levier": levier}
            tag = "🆕 ACHETER"
        else:
            ptf[sym]["levier"] = levier
            tag = "✅ GARDER"
        stop_px = ptf[sym]["plus_haut"] * (1.0 - STOP_PCT)
        lignes.append(f"{idx}. {sym} ({tag}) — {px:.2f}$ | Perf 65j : {roc:+.1f}% | Stop -10% : {stop_px:.2f}$")

    if a_vendre:
        lignes.append(f"\n🔴 À VENDRE CE LUNDI : {', '.join(a_vendre)}")

    envoyer_telegram("\n".join(lignes))
    etat["regime_haussier"] = True
    etat["portefeuille"] = ptf
    etat["quarantaine"] = quarantaine

if __name__ == "__main__":
    etat = charger_etat()
    maintenant_utc = datetime.now(timezone.utc)
    est_lundi = (maintenant_utc.weekday() == 0)

    if MODE_EXECUTION == "LUNDI":
        verifier_actions(etat, est_lundi=True, moment="MATIN")
    elif MODE_EXECUTION == "SOIR":
        verifier_actions(etat, est_lundi=False, moment="SOIR")
    else:
        moment = "MATIN" if maintenant_utc.hour < 14 else "SOIR"
        verifier_actions(etat, est_lundi=est_lundi, moment=moment)

    sauvegarder_etat(etat)

