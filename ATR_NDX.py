import os
import requests
import yfinance as yf
import pandas as pd

# ==============================================================================
# 1. PARAMETRES (LES SECRETS SONT LUS DEPUIS VOTRE REPO GITHUB)
# ==============================================================================
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get("CHAT_ID", "")

UNITE_TEMPS        = "1m"     # Bougies 1 minute
PERIODE_ATR        = 14       # ATR(14)
SEUIL_ATR          = 12.8     # Equivaut exactement au franchissement de 15.0 pts sur Tradovate MNQ
NB_BOUGIES_SCAN    = 15       # Scanne les 15 dernieres bougies 1m cloturees
# ==============================================================================

def envoyer_telegram(texte: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[ERREUR] Token ou Chat ID Telegram vide !")
        return

    domaine = "api.telegram" + ".org"
    url = f"https://{domaine}/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    resp = requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": texte}, timeout=10)
    print(f"[TELEGRAM] Statut HTTP : {resp.status_code} | Reponse : {resp.text}")

def calculer_atr_tradovate(df: pd.DataFrame, periode: int) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    close_prev = df["Close"].shift(1)
    tr = pd.concat([
        high - low,
        (high - close_prev).abs(),
        (low - close_prev).abs()
    ], axis=1).max(axis=1)
    # Moyenne simple (SMA) sur 14 bougies identique au calcul par defaut de Tradovate
    return tr.rolling(window=periode).mean()

def obtenir_ratio_ndx_qqq() -> float:
    try:
        ndx = yf.Ticker("^NDX").history(period="5d", interval="1d")
        qqq = yf.Ticker("QQQ").history(period="5d", interval="1d")
        if not ndx.empty and not qqq.empty:
            ratio = float(ndx["Close"].iloc[-1]) / float(qqq["Close"].iloc[-1])
            if 35.0 < ratio < 50.0:
                return ratio
    except Exception as e:
        print(f"[INFO] Utilisation ratio par defaut ({e})")
    return 41.14

def main():
    print(f"Verification secrets : Token present={bool(TELEGRAM_BOT_TOKEN)} | ChatID present={bool(TELEGRAM_CHAT_ID)}")

    ticker_qqq = yf.Ticker("QQQ")
    df = ticker_qqq.history(period="2d", interval=UNITE_TEMPS, prepost=False)

    if df is None or df.empty:
        print("[INFO] Aucune donnee 1m recue (marche US ferme ou indisponible).")
        return

    df = df.dropna(subset=["High", "Low", "Close"])
    if len(df) < PERIODE_ATR + NB_BOUGIES_SCAN + 2:
        print(f"[INFO] Historique insuffisant ({len(df)} bougies).")
        return

    ratio_ndx = obtenir_ratio_ndx_qqq()
    df["ATR_NDX"] = calculer_atr_tradovate(df, PERIODE_ATR) * ratio_ndx
    df["Prix_NDX_Estime"] = df["Close"] * ratio_ndx

    # Bougies cloturees uniquement (on exclut la bougie en cours -1)
    df_cloture = df.iloc[:-1]
    fenetre = df_cloture.tail(NB_BOUGIES_SCAN + 1)

    print(f"--- Dernieres valeurs ATR({PERIODE_ATR}) 1m Nasdaq-100 (ratio={ratio_ndx:.2f} | Seuil={SEUIL_ATR} pts) ---")
    for idx, row in fenetre.iterrows():
        print(f"  {idx} | NDX~{row['Prix_NDX_Estime']:.1f} | ATR={row['ATR_NDX']:.2f} pts")

    alerte_envoyee = False
    for i in range(1, len(fenetre)):
        atr_prev = float(fenetre["ATR_NDX"].iloc[i - 1])
        atr_curr = float(fenetre["ATR_NDX"].iloc[i])
        prix_curr = float(fenetre["Prix_NDX_Estime"].iloc[i])
        heure_bougie = fenetre.index[i]

        if atr_prev <= SEUIL_ATR and atr_curr > SEUIL_ATR:
            msg = (
                f"[ALERTE VOLATILITE NASDAQ-100 M1]\n"
                f"ATR({PERIODE_ATR}) vient de franchir l'equivalent de 15.0 pts sur Tradovate !\n"
                f"Bougie : {heure_bougie}\n"
                f"ATR precedent (QQQ/NDX) : {atr_prev:.2f} pts\n"
                f"ATR actuel (QQQ/NDX)    : {atr_curr:.2f} pts\n"
                f"Niveau NDX estime       : ~{prix_curr:.1f} pts"
            )
            envoyer_telegram(msg)
            alerte_envoyee = True
            break

    if not alerte_envoyee:
        print(f"[INFO] Aucun croisement haussier > {SEUIL_ATR} pts sur les {NB_BOUGIES_SCAN} dernieres bougies.")

if __name__ == "__main__":
    main()
