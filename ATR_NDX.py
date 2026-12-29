import time
import requests
import yfinance as yf
import pandas as pd
from datetime import datetime

# ==============================================================================
# 1. PARAMETRES UTILISATEUR (A COMPLETER AVEC VOS IDENTIFIANTS TELEGRAM)
# ==============================================================================
TELEGRAM_BOT_TOKEN = "VOTRE_TOKEN_BOT_TELEGRAM"
TELEGRAM_CHAT_ID   = "VOTRE_CHAT_ID_TELEGRAM"

SYMBOLE_NASDAQ     = "NQ=F"   # Future Nasdaq-100 ("NQ=F") ou Indice ("^NDX")
UNITE_TEMPS        = "5m"     # Unite de temps ("1m", "5m", "15m", "1h")
PERIODE_ATR        = 14       # Periode standard de l'ATR (14 bougies)
SEUIL_ATR          = 16.0     # Seuil de croisement a la hausse (en points)
INTERVALLE_SCAN_S  = 60       # Verification toutes les 60 secondes
# ==============================================================================


def envoyer_message_telegram(texte: str):
    url = f"https://telegram.org{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": texte
    }
    try:
        resp = requests.post(url, data=payload, timeout=10)
        if resp.status_code != 200:
            print(f"[ERREUR TELEGRAM] Code {resp.status_code} : {resp.text}")
    except Exception as e:
        print(f"[ERREUR RESEAU TELEGRAM] {e}")


def calculer_atr_wilder(df: pd.DataFrame, periode: int) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    close_prev = df["Close"].shift(1)

    tr1 = high - low
    tr2 = (high - close_prev).abs()
    tr3 = (low - close_prev).abs()

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    # Moyenne lissee de Wilder (identique a TradingView et MetaTrader 5)
    atr = tr.ewm(alpha=1.0 / periode, min_periods=periode, adjust=False).mean()
    return atr


def recuperer_donnees_nasdaq(symbole: str, intervalle: str) -> pd.DataFrame:
    df = yf.download(
        tickers=symbole,
        period="5d",
        interval=intervalle,
        progress=False,
        auto_adjust=False
    )
    if df is None or df.empty:
        return pd.DataFrame()

    # Nettoyage des colonnes MultiIndex eventuelles de yfinance
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df.dropna(subset=["High", "Low", "Close"])
    return df


def main():
    print(f"Demarrage surveillance ATR({PERIODE_ATR}) sur {SYMBOLE_NASDAQ} [{UNITE_TEMPS}] | Seuil > {SEUIL_ATR} pts")
    envoyer_message_telegram(
        f"[BOT ATR NASDAQ DEMARRE]\n"
        f"Actif : {SYMBOLE_NASDAQ} ({UNITE_TEMPS})\n"
        f"Condition : Croisement haussier ATR({PERIODE_ATR}) > {SEUIL_ATR} pts"
    )

    etait_sous_seuil = None  # None a l'initialisation, True si <= 16, False si > 16
    derniere_bougie_traitee = None

    while True:
        try:
            df = recuperer_donnees_nasdaq(SYMBOLE_NASDAQ, UNITE_TEMPS)
            if len(df) >= PERIODE_ATR + 5:
                atr_series = calculer_atr_wilder(df, PERIODE_ATR)

                # On lit l'avant-derniere ligne (-2) pour travailler uniquement sur bougie CLOTUREE
                horodatage_bougie = df.index[-2]
                prix_cloture = float(df["Close"].iloc[-2])
                atr_precedent = float(atr_series.iloc[-3])
                atr_actuel = float(atr_series.iloc[-2])

                if derniere_bougie_traitee != horodatage_bougie:
                    derniere_bougie_traitee = horodatage_bougie
                    heure_locale = datetime.now().strftime("%H:%M:%S")
                    print(f"[{heure_locale}] Bougie {horodatage_bougie} | Prix={prix_cloture:.2f} | ATR({PERIODE_ATR})={atr_actuel:.2f} pts")

                    # Initialisation de l'etat au premier tour
                    if etait_sous_seuil is None:
                        etait_sous_seuil = (atr_actuel <= SEUIL_ATR)

                    # Detection stricte du croisement a la hausse (<= 16 -> > 16)
                    if etait_sous_seuil and atr_actuel > SEUIL_ATR:
                        message = (
                            f"[ALERTE VOLATILITE NASDAQ - SCALPING]\n"
                            f"ATR({PERIODE_ATR}) [{UNITE_TEMPS}] vient de croiser a la hausse {SEUIL_ATR:.1f} pts !\n"
                            f"Valeur precedente : {atr_precedent:.2f} pts\n"
                            f"Valeur actuelle   : {atr_actuel:.2f} pts\n"
                            f"Cours {SYMBOLE_NASDAQ} : {prix_cloture:.2f}"
                        )
                        print(">>> ENVOI ALERTE TELEGRAM <<<")
                        envoyer_message_telegram(message)
                        etait_sous_seuil = False

                    # Rearmement automatique des que l'ATR repasse sous ou egal a 16
                    elif atr_actuel <= SEUIL_ATR:
                        etait_sous_seuil = True

        except Exception as e:
            print(f"[ERREUR BOUCLE] {e}")

        time.sleep(INTERVALLE_SCAN_S)


if __name__ == "__main__":
    main()
