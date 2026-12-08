import os
import json
from datetime import datetime, timezone
import requests
import yfinance as yf

# ==============================================================================
# PARAMETRES STRATEGIE CONTANGO VIX (+0.25 -> +3.00 + STOP BACKWARDATION)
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
    return {"paliers_actifs": [], "dernier_nb_cible": -1}

def sauvegarder_etat(etat):
    with open(FICHIER_ETAT, "w", encoding="utf-8") as f:
        json.dump(etat, f, indent=2)

def generer_prochains_tickers_vx():
    """Genere les 3 prochains contrats mensuels VX (ex: VXZ26.CBF, VXF27.CBF, VXG27.CBF)."""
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
    # 1. Lecture directe des vrais contrats Futures VX via Yahoo Finance (pas de blocage 403)
    candidats = generer_prochains_tickers_vx()
    contrats_valides = []
    for sym in candidats:
        try:
            df = yf.download(sym, period="5d", interval="1h", progress=False)["Close"].dropna()
            if not df.empty:
                val = float(df.iloc[-1].item() if hasattr(df.iloc[-1], "item") else df.iloc[-1])
                if val > 0:
                    contrats_valides.append((sym, val))
        except Exception:
            continue
        if len(contrats_valides) == 2:
            break

    if len(contrats_valides) >= 2:
        (s1, p1), (s2, p2) = contrats_valides[0], contrats_valides[1]
        return p1, p2, f"{s1} vs {s2}"

    # 2. Secours indices CBOE (^VIX et ^VIX3M) si les contrats CBF ne repondent pas
    try:
        vix = yf.download("^VIX", period="5d", interval="1h", progress=False)["Close"].dropna()
        vix3m = yf.download("^VIX3M", period="5d", interval="1h", progress=False)["Close"].dropna()
        if not vix.empty and not vix3m.empty:
            m1 = float(vix.iloc[-1].item() if hasattr(vix.iloc[-1], "item") else vix.iloc[-1])
            v3 = float(vix3m.iloc[-1].item() if hasattr(vix3m.iloc[-1], "item") else vix3m.iloc[-1])
            m2 = m1 + (v3 - m1) * 0.45
            return round(m1, 2), round(m2, 2), "Proxy VIX/VIX3M"
    except Exception as e:
        print("Info proxy :", e)

    return None, None, None

def verifier_contango():
    etat = charger_etat()
    m1, m2, source = recuperer_m1_m2_futures()
    if m1 is None or m2 is None:
        print("Impossible de recuperer M1 et M2.")
        sauvegarder_etat(etat)
        return

    ecart = round(m2 - m1, 2)
    actifs_precedents = set(etat.get("paliers_actifs", []))
    print(f"Lecture Contango : M1={m1:.2f} | M2={m2:.2f} | Ecart={ecart:+.2f} pt ({source})")

    # 1. Stop Backwardation (< 0)
    if ecart < 0:
        if len(actifs_precedents) > 0 or etat.get("dernier_nb_cible", -1) != 0:
            envoyer_telegram(
                f"🚨 STOP BACKWARDATION — 0 POSITION OUVERTE\n\n"
                f"• Ecart M2 - M1 : {ecart:+.2f} pt (M1={m1:.2f}, M2={m2:.2f} — {source})\n"
                f"• Position cible totale : 0 / 5 parts (0.00 lot)\n"
                f"• Action IC Markets : Fermez toutes vos positions Contango immediatement !"
            )
        etat["paliers_actifs"] = []
        etat["dernier_nb_cible"] = 0
        sauvegarder_etat(etat)
        return

    # 2. Calcul de l'exposition cible exacte a l'instant T (meme si on demarre le robot en cours de route)
    paliers_cibles = [s for s in SEUILS_CONTANGO if ecart >= s]
    nb_cible = len(paliers_cibles)
    lots_cible = round(nb_cible * LOT_PAR_PALIER_IC, 2)
    nouveaux = [s for s in paliers_cibles if s not in actifs_precedents]

    # Envoie une alerte des que le nombre de positions cibles change (ou au premier demarrage)
    if nb_cible != etat.get("dernier_nb_cible", -1) or len(nouveaux) > 0:
        detail_paliers = ", ".join([f"+{s:.2f}" for s in paliers_cibles]) if paliers_cibles else "Aucun (< +0.25)"
        if nb_cible == 0:
            action_txt = "Aucune position a ouvrir pour l'instant (ecart < +0.25 pt)."
        elif len(actifs_precedents) == 0:
            action_txt = f"Ouvrez {nb_cible} part(s) en SELL soit {lots_cible} lot au total."
        else:
            diff = nb_cible - len(actifs_precedents)
            if diff > 0:
                action_txt = f"Ajoutez +{diff} part(s) en SELL (+{round(diff * LOT_PAR_PALIER_IC, 2)} lot) pour atteindre {lots_cible} lot."
            else:
                action_txt = f"Maintenez vos {nb_cible} part(s) en SELL ({lots_cible} lot au total)."

        envoyer_telegram(
            f"📊 CONTANGO VIX — POSITION CIBLE : {nb_cible} / 5 PARTS ({lots_cible} LOT)\n\n"
            f"• Ecart M2 - M1 : {ecart:+.2f} pt (M1={m1:.2f}, M2={m2:.2f} — {source})\n"
            f"• Paliers actifs : {detail_paliers}\n"
            f"• Action IC Markets : {action_txt}"
        )

    etat["paliers_actifs"] = paliers_cibles
    etat["dernier_nb_cible"] = nb_cible
    sauvegarder_etat(etat)

if __name__ == "__main__":
    verifier_contango()
