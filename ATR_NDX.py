import os
import requests
import yfinance as yf
import pandas as pd

# ==============================================================================
# 1. PARAMETRES (VERIFIEZ QUE LES NOMS DE SECRETS CORRESPONDENT A VOTRE REPO)
# ==============================================================================
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get("CHAT_ID", "")

SYMBOLE_NASDAQ     = "NQ=F"   # Future Nasdaq-100 ("NQ=F")
UNITE_TEMPS        = "1m"     # Bougies 1 minute
PERIODE_ATR        = 14       # ATR(14)
SEUIL_ATR          = 16.0     # Seuil de croisement haussier (> 16 pts)
NB_BOUGIES_SCAN    = 10       # Scanne les 10 dernieres bougies 1m cloturees
# ==============================================================================


def envoyer_telegram(texte: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[ERREUR] Token ou Chat ID Telegram vide ! Verifiez vos GitHub Secrets.")
        return

    domaine = "api.telegram" + ".org"
    url = f"https://{domaine}/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    resp = requests.post(url, data={"chat_id": TELEGRAM_CHAT_ID, "text": texte}, timeout=10)
    print(f"[TELEGRAM] Statut HTTP : {resp.status_code} | Reponse : {resp.text}")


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
    print(f"Verification secrets : Token present={bool(TELEGRAM_BOT_TOKEN)} | ChatID present={bool(TELEGRAM_CHAT_ID)}")

    df = yf.download(
        tickers=SYMBOLE_NASDAQ,
        period="2d",
        interval=UNITE_TEMPS,
        progress=False,
        auto_adjust=False
    )
    if df is None or df.empty:
        print("[INFO] Aucune donnee recue depuis Yahoo Finance.")
        return

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df.dropna(subset=["High", "Low", "Close"])
    if len(df) < PERIODE_ATR + NB_BOUGIES_SCAN + 2:
        print(f"[INFO] Historique insuffisant ({len(df)} bougies).")
        return

    df["ATR"] = calculer_atr_wilder(df, PERIODE_ATR)

    # Bougies cloturees uniquement (on exclut la bougie en cours -1)
    df_cloture = df.iloc[:-1]
    fenetre = df_cloture.tail(NB_BOUGIES_SCAN + 1)

    print("--- Dernieres valeurs ATR(14) 1m calculees ---")
    for idx, row in fenetre.iterrows():
        print(f"  {idx} | Close={row['Close']:.2f} | ATR={row['ATR']:.2f} pts")

    alerte_envoyee = False
    for i in range(1, len(fenetre)):
        atr_prev = float(fenetre["ATR"].iloc[i - 1])
        atr_curr = float(fenetre["ATR"].iloc[i])
        prix_curr = float(fenetre["Close"].iloc[i])
        heure_bougie = fenetre.index[i]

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
            alerte_envoyee = True
            break

    if not alerte_envoyee:
        print(f"[INFO] Aucun croisement haussier > {SEUIL_ATR} pts detecte sur les {NB_BOUGIES_SCAN} dernieres bougies.")


if __name__ == "__main__":
    main()
