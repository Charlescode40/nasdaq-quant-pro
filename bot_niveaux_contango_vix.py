import os
import json
import requests
import yfinance as yf

# ==============================================================================
# PARAMETRES STRATEGIE CONTANGO VIX (+0.25 -> +3.00 + STOP BACKWARDATION)
# ==============================================================================
FICHIER_ETAT = "etat_contango.json"
SEUILS_CONTANGO = [0.25, 0.50, 1.00, 2.00, 3.00]
LOT_PAR_PALIER_IC = 0.20             # Taille suggeree par palier sur IC Markets
# ==============================================================================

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
    return {"paliers_actifs": []}

def sauvegarder_etat(etat):
    with open(FICHIER_ETAT, "w", encoding="utf-8") as f:
        json.dump(etat, f, indent=2)

def recuperer_m1_m2_cboe():
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        cboe_url = "https://" + "https://cboe.com"
        r = requests.get(cboe_url, headers=headers, timeout=15)
        if r.status_code == 200:
            data = r.json().get("data", [])
            mensuels = []
            for c in data:
                sym = c.get("symbol", "")
                last = c.get("last_trade_price") or c.get("settlement_price") or c.get("prev_day_close")
                exp = c.get("expiration_date", "")
                if sym.startswith("VX/") and last and float(last) > 0:
                    mensuels.append((exp, sym, float(last)))
            mensuels.sort(key=lambda x: x[0])
            if len(mensuels) >= 2:
                return mensuels[0][2], mensuels[1][2], f"{mensuels[0][1]} vs {mensuels[1][1]}"
    except Exception as e:
        print("Info CBOE :", e)

    try:
        vix = yf.download("^VIX", period="5d", interval="1h", progress=False)["Close"].dropna()
        vix3m = yf.download("^VIX3M", period="5d", interval="1h", progress=False)["Close"].dropna()
        if not vix.empty and not vix3m.empty:
            m1 = float(vix.iloc[-1].item() if hasattr(vix.iloc[-1], "item") else vix.iloc[-1])
            v3 = float(vix3m.iloc[-1].item() if hasattr(vix3m.iloc[-1], "item") else vix3m.iloc[-1])
            m2 = m1 + (v3 - m1) * 0.45
            return round(m1, 2), round(m2, 2), "CBOE Index Proxy"
    except Exception as e:
        print("Info Yahoo :", e)

    return None, None, None

def verifier_contango():
    etat = charger_etat()
    m1, m2, source = recuperer_m1_m2_cboe()
    if m1 is None or m2 is None:
        print("Impossible de recuperer M1 et M2 (marches fermes).")
        sauvegarder_etat(etat)
        return

    ecart = round(m2 - m1, 2)
    actifs = set(etat.get("paliers_actifs", []))
    print(f"Lecture Contango : M1={m1:.2f} | M2={m2:.2f} | Ecart={ecart:+.2f} pt ({source})")

    # 1. Stop Backwardation (< 0)
    if ecart < 0:
        if len(actifs) > 0:
            lots_total = round(len(actifs) * LOT_PAR_PALIER_IC, 2)
            envoyer_telegram(
                f"🚨 STOP BACKWARDATION — FERMEZ TOUT LE CONTANGO\n\n"
                f"• Ecart M2 - M1 : {ecart:+.2f} pt (M1={m1:.2f}, M2={m2:.2f})\n"
                f"• Action IC Markets : Cloturez immediatement vos {len(actifs)} paliers ({lots_total} lot au total) !"
            )
            etat["paliers_actifs"] = []
        sauvegarder_etat(etat)
        return

    # 2. Ouverture des nouveaux paliers franchis
    nouveaux = [s for s in SEUILS_CONTANGO if ecart >= s and s not in actifs]
    if nouveaux:
        for s in nouveaux:
            actifs.add(s)
        liste_txt = ", ".join([f"+{s:.2f}" for s in nouveaux])
        lots_ajout = round(len(nouveaux) * LOT_PAR_PALIER_IC, 2)
        lots_total = round(len(actifs) * LOT_PAR_PALIER_IC, 2)
        envoyer_telegram(
            f"📉 SIGNAL CONTANGO VIX — VENDRE {len(nouveaux)} PART(S)\n\n"
            f"• Ecart M2 - M1 : {ecart:+.2f} pt (M1={m1:.2f}, M2={m2:.2f} — {source})\n"
            f"• Palier(s) franchi(s) : {liste_txt}\n"
            f"• Action IC Markets : Ajoutez SELL {lots_ajout} lot (Total actif : {len(actifs)}/5 parts = {lots_total} lot)."
        )

    etat["paliers_actifs"] = sorted(list(actifs))
    sauvegarder_etat(etat)

if __name__ == "__main__":
    verifier_contango()
