import os
import json
from datetime import datetime, timezone
import requests
import yfinance as yf

# ==============================================================================
# PARAMETRES STRATEGIE CONTANGO VIX (+0.25 -> +3.00 + STOP BACKWARDATION < 0)
# ==============================================================================
FICHIER_ETAT = "etat_contango.json"
SEUILS_CONTANGO = [0.25, 0.50, 1.00, 2.00, 3.00]
LOT_PAR_PALIER_IC = 0.20             # Taille par palier sur IC Markets (0.20 lot)
# ==============================================================================

CODES_MOIS_FUTURES = {
    1: "F", 2: "G", 3: "H", 4: "J", 5: "K", 6: "M",
    7: "N", 8: "Q", 9: "U", 10: "V", 11: "X", 12: "Z"
}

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
    return {"paliers_actifs": [], "dernier_bilan_matin": "", "dernier_bilan_soir": ""}

def sauvegarder_etat(etat):
    with open(FICHIER_ETAT, "w", encoding="utf-8") as f:
        json.dump(etat, f, indent=2)

def generer_prochains_tickers_vx():
    maintenant = datetime.now(timezone.utc)
    annee = maintenant.year
    mois = maintenant.month
    candidats = []
    for i in range(4):
        m = ((mois - 1 + i) % 12) + 1
        a = annee + ((mois - 1 + i) // 12)
        sym = f"VX{CODES_MOIS_FUTURES[m]}{str(a)[-2:]}.CBF"
        candidats.append(sym)
    return candidats

def recuperer_m1_m2_futures():
    # 1. Lecture directe des contrats Futures VX via Ticker().history()
    candidats = generer_prochains_tickers_vx()
    contrats_valides = []
    for sym in candidats:
        try:
            hist = yf.Ticker(sym).history(period="5d")
            if not hist.empty and "Close" in hist.columns:
                closes = hist["Close"].dropna()
                if not closes.empty and float(closes.iloc[-1]) > 0:
                    contrats_valides.append((sym, float(closes.iloc[-1])))
        except Exception:
            continue
        if len(contrats_valides) == 2:
            break

    if len(contrats_valides) >= 2:
        (s1, p1), (s2, p2) = contrats_valides[0], contrats_valides[1]
        return p1, p2, f"{s1} vs {s2}"

    # 2. Secours via VIX Central avec session et en-tetes navigateur complets
    try:
        sess = requests.Session()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "http://" + "https://vixcentral.com"
        }
        sess.get("http://" + "https://vixcentral.com", headers=headers, timeout=10)
        r = sess.get("http://" + "https://vixcentral.com", headers=headers, timeout=15)
        if r.status_code == 200:
            data = r.json()
            prix_futures = data[2] if len(data) > 2 else []
            if len(prix_futures) >= 2 and float(prix_futures[0]) > 0 and float(prix_futures[1]) > 0:
                return float(prix_futures[0]), float(prix_futures[1]), "VIX Central Live F1/F2"
    except Exception as e:
        print("Info VIX Central :", e)

    # 3. Secours ultime : Future continu M1 (VX=F) vs Indice 3 mois (^VIX3M)
    try:
        h_vxf = yf.Ticker("VX=F").history(period="5d")["Close"].dropna()
        h_v3m = yf.Ticker("^VIX3M").history(period="5d")["Close"].dropna()
        if not h_vxf.empty and not h_v3m.empty:
            m1 = float(h_vxf.iloc[-1])
            v3 = float(h_v3m.iloc[-1])
            m2 = round(m1 + (v3 - m1) * 0.45, 2)
            return m1, m2, "Proxy VX=F / VIX3M"
    except Exception as e:
        print("Info Proxy VX=F :", e)

    return None, None, None

def verifier_contango():
    etat = charger_etat()
    maintenant_utc = datetime.now(timezone.utc)
    date_jour = maintenant_utc.strftime("%Y-%m-%d")

    est_bilan_matin = (5 <= maintenant_utc.hour <= 10 and etat.get("dernier_bilan_matin", "") != date_jour)
    est_bilan_soir = (19 <= maintenant_utc.hour <= 22 and etat.get("dernier_bilan_soir", "") != date_jour)

    m1, m2, source = recuperer_m1_m2_futures()
    if m1 is None or m2 is None:
        print("Impossible de recuperer M1 et M2.")
        if est_bilan_matin or est_bilan_soir:
            envoyer_telegram("⚠️ CONTANGO VIX : Donnees Futures temporairement indisponibles (le robot tourne bien).")
            if est_bilan_matin:
                etat["dernier_bilan_matin"] = date_jour
            if est_bilan_soir:
                etat["dernier_bilan_soir"] = date_jour
        sauvegarder_etat(etat)
        return

    ecart = round(m2 - m1, 2)
    actifs_precedents = set(etat.get("paliers_actifs", []))
    print(f"Lecture Contango : M1={m1:.2f} | M2={m2:.2f} | Ecart={ecart:+.2f} pt ({source})")

    # 1. UNIQUE CONDITION DE SORTIE : STOP BACKWARDATION (M2 - M1 < 0)
    if ecart < 0:
        if len(actifs_precedents) > 0 or est_bilan_matin or est_bilan_soir:
            lots_fermes = round(len(actifs_precedents) * LOT_PAR_PALIER_IC, 2)
            envoyer_telegram(
                f"🚨 STOP BACKWARDATION — FERMEZ TOUT (0 POSITION)\n\n"
                f"• Ecart M2 - M1 : {ecart:+.2f} pt (M1={m1:.2f}, M2={m2:.2f} — {source})\n"
                f"• Action IC Markets : Cloturez toutes vos positions Contango ({len(actifs_precedents)} parts = {lots_fermes} lot) !"
            )
        etat["paliers_actifs"] = []
        if est_bilan_matin:
            etat["dernier_bilan_matin"] = date_jour
        if est_bilan_soir:
            etat["dernier_bilan_soir"] = date_jour
        sauvegarder_etat(etat)
        return

    # 2. REGIME CONTANGO (>= 0) : LES PALIERS OUVERTS RESTENT OUVERTS JUSQU'A < 0
    nouveaux_franchis = [s for s in SEUILS_CONTANGO if ecart >= s and s not in actifs_precedents]
    paliers_cumules = sorted(list(actifs_precedents.union(nouveaux_franchis)))
    nb_total = len(paliers_cumules)
    lots_total = round(nb_total * LOT_PAR_PALIER_IC, 2)

    if len(nouveaux_franchis) > 0 or est_bilan_matin or est_bilan_soir:
        detail_paliers = ", ".join([f"+{s:.2f}" for s in paliers_cumules]) if paliers_cumules else "Aucun (< +0.25)"
        if len(nouveaux_franchis) > 0:
            entete = "📈 NOUVEAU PALIER — CONTANGO VIX"
        elif est_bilan_matin:
            entete = "☀️ POINT MATIN — CONTANGO VIX"
        else:
            entete = "🌙 POINT SOIR — CONTANGO VIX"

        if nb_total == 0:
            action_txt = "0 part ouverte (en attente du palier +0.25 pt)."
        elif len(nouveaux_franchis) > 0 and len(actifs_precedents) == 0:
            action_txt = f"Ouvrez {nb_total} part(s) en SELL soit {lots_total} lot au total."
        elif len(nouveaux_franchis) > 0:
            ajout_lots = round(len(nouveaux_franchis) * LOT_PAR_PALIER_IC, 2)
            action_txt = f"Ajoutez +{len(nouveaux_franchis)} part(s) en SELL (+{ajout_lots} lot) pour atteindre {nb_total}/5 parts ({lots_total} lot)."
        else:
            action_txt = f"Conservez vos {nb_total}/5 part(s) ouvertes ({lots_total} lot) jusqu'a Backwardation (< 0)."

        envoyer_telegram(
            f"{entete} : {nb_total} / 5 PARTS ({lots_total} LOT)\n\n"
            f"• Ecart M2 - M1 : {ecart:+.2f} pt (M1={m1:.2f}, M2={m2:.2f} — {source})\n"
            f"• Paliers en portefeuille : {detail_paliers}\n"
            f"• Action IC Markets : {action_txt}"
        )

    etat["paliers_actifs"] = paliers_cumules
    if est_bilan_matin:
        etat["dernier_bilan_matin"] = date_jour
    if est_bilan_soir:
        etat["dernier_bilan_soir"] = date_jour
    sauvegarder_etat(etat)

if __name__ == "__main__":
    verifier_contango()
