import os
import requests
import yfinance as yf
import pandas as pd

# ==============================================================================
# 1. PARAMETRES (LES TOKENS SONT LUS DEPUIS TES SECRETS GITHUB)
# ==============================================================================
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_TOKEN", "VOTRE_TOKEN_ICI")
TELEGRAM_CHAT_ID   = os.environ.get("TELEGRAM_CHAT_ID", "VOTRE_CHAT_ID_ICI")

SYMBOLE_NASDAQ     = "NQ=F"   # Future Nasdaq-100 ("NQ=F")
UNITE_TEMPS        = "1m"     # Bougies 1 minute
PERIODE_ATR        = 14       # ATR(14)
SEUIL_ATR          = 16.0     # Seuil de croisement haussier (> 16 pts)
NB_BOUGIES_SCAN    = 6        # Verifie les 6 dernieres bougies 1m a chaque passage
# ==============================================================================


def envoyer_telegram(texte: str):
    domaine = "api.telegram" + ".org"
    url = f"https://{domaine}/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": texte}, timeout=10)


def calculer_atr_wilder(df: pd.DataFrame, periode: int) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    close_prev = df["Close"].shift(1)
    tr = pd.concat([
        high - low,
        (high - close_prev).abs(),
        (low - close_prev).abs()
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / periode, min_periods=periode, adjust=False).mean()


def main():
    df = yf.download(
        tickers=SYMBOLE_NASDAQ,
        period="1d",
        interval=UNITE_TEMPS,
        progress=False,
        auto_adjust=False
    )
    if df is None or df.empty:
        print("Aucune donnee recue (marche ferme ou indisponible).")
        return

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df.dropna(subset=["High", "Low", "Close"])
    if len(df) < PERIODE_ATR + NB_BOUGIES_SCAN + 2:
        print("Historique insuffisant pour calculer l'ATR.")
        return

    df["ATR"] = calculer_atr_wilder(df, PERIODE_ATR)

    # On ignore la derniere bougie (-1) en cours de formation et on scanne les dernieres cloturees
    df_cloture = df.iloc[:-1]
    fenetre = df_cloture.tail(NB_BOUGIES_SCAN + 1)

    for i in range(1, len(fenetre)):
        atr_prev = float(fenetre["ATR"].iloc[i - 1])
        atr_curr = float(fenetre["ATR"].iloc[i])
        prix_curr = float(fenetre["Close"].iloc[i])
        heure_bougie = fenetre.index[i]

        # Detection stricte du croisement a la hausse (<= 16.0 -> > 16.0)
        if atr_prev <= SEUIL_ATR and atr_curr > SEUIL_ATR:
            msg = (
                f"[ALERTE VOLATILITE NASDAQ M1]\n"
                f"Croisement haussier ATR({PERIODE_ATR}) > {SEUIL_ATR:.1f} pts !\n"
                f"Bougie (UTC) : {heure_bougie}\n"
                f"ATR precedent : {atr_prev:.2f} pts\n"
                f"ATR actuel    : {atr_curr:.2f} pts\n"
                f"Cours {SYMBOLE_NASDAQ} : {prix_curr:.2f}"
            )
            envoyer_telegram(msg)
            print("Alerte envoyee :", msg)
            break


if __name__ == "__main__":
    main()
