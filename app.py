import streamlit as st
import yfinance as yf
import pandas as pd
import urllib.request
from operator import itemgetter
from datetime import datetime, timedelta

st.set_page_config(page_title="Nasdaq Quant Pro", page_icon="📈", layout="centered")

st.markdown("""
<style>
    .feu-vert { background-color: #14532d; color: #ffffff; padding: 14px; border-radius: 8px; font-weight: bold; margin-bottom: 12px; border: 1px solid #22c55e; }
    .feu-rouge { background-color: #7f1d1d; color: #ffffff; padding: 14px; border-radius: 8px; font-weight: bold; margin-bottom: 12px; border: 1px solid #ef4444; }
    div.stButton > button:first-child { background-color: #2962ff; color: white; border: none; font-weight: bold; padding: 0.6rem 1rem; border-radius: 6px; }
    div.stButton > button:first-child:hover { background-color: #1e53e5; color: white; }
</style>
""", unsafe_allow_html=True)

VIVIER_SECOURS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "AVGO", "TSLA", "COST", "NFLX",
    "ASML", "AMD", "AZN", "LIN", "PEP", "ADBE", "CSCO", "TMUS", "QCOM", "INTU",
    "TXN", "AMAT", "ISRG", "AMGN", "HON", "BKNG", "VRTX", "PANW", "ADP", "ADI",
    "MU", "LRCX", "KLAC", "MELI", "SNPS", "CDNS", "CRWD", "REGN", "MDLZ", "PYPL",
    "PLTR", "APP", "ARM", "MRVL", "ORLY", "CTAS", "MAR", "CSX", "FTNT", "WDAY",
    "ABNB", "TEAM", "DDOG", "ROP", "NXPI", "STX", "WDC", "MSTR", "SHOP"
]

@st.cache_data(ttl=86400)
def obtenir_nasdaq_100_en_ligne():
    try:
        url = "https://wikipedia.org"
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

VIVIER_NASDAQ_100 = obtenir_nasdaq_100_en_ligne()

st.title("📈 Nasdaq Momentum Pro")

profil = st.radio(
    "Profil de risque :",
    ["DYNAMIQUE (Levier 2.0x)", "SECURISE (Levier adaptatif 0.8x-2.0x)"],
    horizontal=True
)
est_dynamique = profil.startswith("DYNAMIQUE")

with st.expander("⚙️ Paramètres de la stratégie", expanded=False):
    c1, c2 = st.columns(2)
    capital = c1.number_input("Votre Capital Réel ($)", value=5000.0, step=500.0)
    levier_dyn = c2.number_input("Levier Dyn.", value=2.0, step=0.1)
    nb_actions = c1.number_input("Nb Actions", value=4, min_value=1, max_value=10)
    taille_panier = c2.number_input("Panier Cap", value=30, min_value=10, max_value=80)
    stop_pct = c1.number_input("Trailing Stop (%)", value=10.0, step=0.5) / 100.0
    jours_q = c2.number_input("Quarantaine (j)", value=15, step=1)
    prix_min = c1.number_input("Prix min ($)", value=10.0, step=1.0)
    vol_cible = c2.number_input("Vol Cible (%)", value=22.0, step=1.0)

def calculer_levier_securise(qqq_closes, date_ref, vol_cible_pct):
    hist = qqq_closes.loc[:date_ref].tail(22)
    if len(hist) < 20:
        return 1.5
    rends = hist.pct_change().dropna()
    vol_ann = float(rends.std() * (252 ** 0.5))
    if vol_ann <= 0:
        return 2.0
    lev = (vol_cible_pct / 100.0) / vol_ann
    return round(max(0.8, min(2.0, lev)), 2)

@st.cache_data(ttl=900)
def charger_donnees_marche(taille_panier_val, prix_min_val):
    qqq = yf.download("QQQ", period="15mo", interval="1d", progress=False)
    if isinstance(qqq.columns, pd.MultiIndex):
        qqq.columns = qqq.columns.get_level_values(0)
    qqq_closes = qqq["Close"].dropna()

    infos_actions = []
    for t in VIVIER_NASDAQ_100:
        try:
            info = yf.Ticker(t).fast_info
            mcap = info.get("marketCap", 0)
            last_p = info.get("lastPrice", 0)
            if mcap and last_p and last_p > prix_min_val:
                infos_actions.append((t, float(mcap)))
        except Exception:
            continue

    infos_tries = sorted(infos_actions, key=itemgetter(1), reverse=True)[:taille_panier_val]
    dict_mcap = dict(infos_tries)
    tickers_retenus = list(dict_mcap.keys())

    raw_data = yf.download(tickers_retenus, period="8mo", interval="1d", progress=False)
    closes = raw_data["Close"]
    opens = raw_data["Open"]
    highs = raw_data["High"]
    lows = raw_data["Low"]
    if isinstance(closes.columns, pd.MultiIndex):
        closes.columns = closes.columns.get_level_values(0)
        opens.columns = opens.columns.get_level_values(0)
        highs.columns = highs.columns.get_level_values(0)
        lows.columns = lows.columns.get_level_values(0)

    return qqq_closes, dict_mcap, closes, opens, highs, lows

if st.button("🔄 ACTUALISER LES DONNÉES", type="primary", use_container_width=True):
    st.cache_data.clear()

with st.spinner("Analyse en direct du NASDAQ-100..."):
    qqq_closes, dict_mcap, closes, opens, highs, lows = charger_donnees_marche(int(taille_panier), float(prix_min))

sma200_series = qqq_closes.rolling(200).mean()
prix_qqq = float(qqq_closes.tail(1).item())
sma200_qqq = float(sma200_series.tail(1).item())
ecart_pct = ((prix_qqq - sma200_qqq) / sma200_qqq) * 100
tickers_retenus = list(dict_mcap.keys())

dates_dispo = closes.index
lundis_tous = [d for d in dates_dispo if d.weekday() == 0]
lundis_sim = [d for d in lundis_tous if dates_dispo.get_loc(d) >= 65][-12:]

portefeuille = {}
quarantaine = {}
journal_events = []
nom_profil = "DYNAMIQUE" if est_dynamique else "SECURISE"

for idx_l, date_lundi in enumerate(lundis_sim):
    pos_debut = dates_dispo.get_loc(date_lundi)
    pos_fin = dates_dispo.get_loc(lundis_sim[idx_l + 1]) if idx_l + 1 < len(lundis_sim) else len(dates_dispo)

    q_val = float(qqq_closes.asof(date_lundi))
    s_val = float(sma200_series.asof(date_lundi))

    if q_val < s_val:
        for sym in list(portefeuille.keys()):
            pos = portefeuille.pop(sym)
            p_out = float(opens[sym].iloc[pos_debut]) if not pd.isna(opens[sym].iloc[pos_debut]) else float(closes[sym].iloc[pos_debut])
            p_sem = ((p_out - pos["prix_lundi_debut"]) / pos["prix_lundi_debut"]) * 100
            p_tot = ((p_out - pos["prix_achat"]) / pos["prix_achat"]) * 100
            journal_events.append((date_lundi, "VENTE", sym, f"{pos['levier']:.2f}x", f"{p_out:.2f}$", "Bear Market (< SMA200)", f"{p_sem:+.2f}%", f"{p_tot:+.2f}%"))
        journal_events.append((date_lundi, "REFUGE", "SHV", "1.00x", "-", "100% Cash / SHV", "0.00%", "0.00%"))
    else:
        lev_sem = float(levier_dyn) if est_dynamique else calculer_levier_securise(qqq_closes, date_lundi, float(vol_cible))
        scores_l = []
        for t in tickers_retenus:
            if t not in closes.columns or (t in quarantaine and date_lundi < quarantaine[t]):
                continue
            ser = closes[t].iloc[:pos_debut + 1].dropna()
            if len(ser) >= 21:
                sub = ser.tail(65)
                p1, p0 = float(sub.tail(1).item()), float(sub.head(1).item())
                roc = ((p1 - p0) / p0) * 100
                if roc > 0 and p1 > prix_min:
                    scores_l.append((t, roc))

        elus_l = [t for t, _ in sorted(scores_l, key=itemgetter(1), reverse=True)[:int(nb_actions)]]

        for sym in list(portefeuille.keys()):
            if sym not in elus_l:
                pos = portefeuille.pop(sym)
                p_out = float(opens[sym].iloc[pos_debut]) if not pd.isna(opens[sym].iloc[pos_debut]) else float(closes[sym].iloc[pos_debut])
                p_sem = ((p_out - pos["prix_lundi_debut"]) / pos["prix_lundi_debut"]) * 100
                p_tot = ((p_out - pos["prix_achat"]) / pos["prix_achat"]) * 100
                journal_events.append((date_lundi, "VENTE", sym, f"{pos['levier']:.2f}x", f"{p_out:.2f}$", "Sortie Top 4", f"{p_sem:+.2f}%", f"{p_tot:+.2f}%"))

        for sym in elus_l:
            p_in = float(opens[sym].iloc[pos_debut]) if not pd.isna(opens[sym].iloc[pos_debut]) else float(closes[sym].iloc[pos_debut])
            if sym not in portefeuille:
                portefeuille[sym] = {"date_achat": date_lundi, "prix_achat": p_in, "prix_lundi_debut": p_in, "plus_haut": p_in, "levier": lev_sem}
                journal_events.append((date_lundi, "ACHAT", sym, f"{lev_sem:.2f}x", f"{p_in:.2f}$", f"Entree Top {int(nb_actions)}", "-", "-"))
            else:
                portefeuille[sym]["prix_lundi_debut"] = p_in
                portefeuille[sym]["levier"] = lev_sem

    for d_idx in range(pos_debut, pos_fin):
        jour_courant = dates_dispo[d_idx]
        for sym in list(portefeuille.keys()):
            pos = portefeuille[sym]
            h_val, l_val, c_val = float(highs[sym].iloc[d_idx]), float(lows[sym].iloc[d_idx]), float(closes[sym].iloc[d_idx])
            if pd.isna(c_val):
                continue
            if not pd.isna(h_val) and h_val > pos["plus_haut"]:
                pos["plus_haut"] = h_val
            seuil_st = pos["plus_haut"] * (1.0 - stop_pct)
            if c_val <= seuil_st or (not pd.isna(l_val) and l_val <= seuil_st):
                p_sortie = min(c_val, seuil_st) if not pd.isna(l_val) else c_val
                p_sem = ((p_sortie - pos["prix_lundi_debut"]) / pos["prix_lundi_debut"]) * 100
                p_tot = ((p_sortie - pos["prix_achat"]) / pos["prix_achat"]) * 100
                portefeuille.pop(sym)
                quarantaine[sym] = jour_courant + timedelta(days=int(jours_q))
                journal_events.append((jour_courant, "VENTE", sym, f"{pos['levier']:.2f}x", f"{p_sortie:.2f}$", f"Stop -{stop_pct*100:.0f}% (Quar. {int(jours_q)}j)", f"{p_sem:+.2f}%", f"{p_tot:+.2f}%"))

maintenant = dates_dispo[-1]
levier_lundi = float(levier_dyn) if est_dynamique else calculer_levier_securise(qqq_closes, maintenant, float(vol_cible))

if prix_qqq < sma200_qqq:
    st.markdown(f"<div class='feu-rouge'>🔴 BEAR MARKET : QQQ ({prix_qqq:.2f}$) < SMA 200 ({sma200_qqq:.2f}$ | {ecart_pct:+.2f}%)<br>ORDRE : 0 ACTION -> 100% CASH / SHV ({capital:,.2f} $)</div>", unsafe_allow_html=True)
else:
    st.markdown(f"<div class='feu-vert'>🟢 BULL MARKET ({nom_profil}) : QQQ ({prix_qqq:.2f}$) > SMA 200 ({sma200_qqq:.2f}$ | {ecart_pct:+.2f}%)<br>Levier Lundi Prochain : {levier_lundi:.2f}x</div>", unsafe_allow_html=True)

tab1, tab2, tab3, tab4 = st.tabs(["💼 Portefeuille", "📅 Ordres Lundi", "🏆 Classement", "📜 Historique"])

with tab1:
    if len(portefeuille) == 0:
        st.info("Aucune action en portefeuille actuellement (100% Cash / SHV).")
    else:
        lignes_ptf = []
        for sym, pos in portefeuille.items():
            p_act = float(closes[sym].dropna().tail(1).item())
            p_achat = pos["prix_achat"]
            ph = max(pos["plus_haut"], p_act)
            st_act = ph * (1.0 - stop_pct)
            perf_a = ((p_act - p_achat) / p_achat) * 100
            etat = "🔴 <= -8%" if perf_a <= -8.0 else ("🟠 -5% à -8%" if perf_a <= -5.0 else "🟢 Sain")
            lignes_ptf.append({
                "Action": sym, "État": etat, "Levier": f"{pos['levier']:.2f}x",
                "Achat": f"{p_achat:.2f}$", "Actuel": f"{p_act:.2f}$", "Stop": f"{st_act:.2f}$", "Perf": f"{perf_a:+.2f}%"
            })
        st.dataframe(pd.DataFrame(lignes_ptf), use_container_width=True, hide_index=True)

with tab2:
    scores_j = []
    for t in tickers_retenus:
        if t not in closes.columns:
            continue
        ser = closes[t].dropna()
        if len(ser) >= 21:
            sub = ser.tail(65)
            p_act, p_deb = float(sub.tail(1).item()), float(sub.head(1).item())
            roc = ((p_act - p_deb) / p_deb) * 100
            en_q = (t in quarantaine and maintenant < quarantaine[t])
            fin_q = quarantaine[t].strftime("%d/%m") if en_q else ""
            if p_act > prix_min:
                scores_j.append((t, dict_mcap[t], p_act, roc, en_q, fin_q))

    classement = sorted(scores_j, key=itemgetter(3), reverse=True)
    elus = []
    lignes_lundi = []
    for t, mcap, prix, roc, en_q, fin_q in classement:
        if roc <= 0:
            continue
        if en_q:
            lignes_lundi.append({"Action": t, "Perf 65j": f"{roc:+.1f}%", "Statut": f"⛔ Quarantaine ({fin_q})", "Fonds Propres": "0 $", "Ordre IBKR": "0 $", "Qté": 0})
        elif len(elus) < int(nb_actions):
            elus.append((t, prix, roc))

    ordre_ibkr_u = (capital * levier_lundi) / max(1, len(elus))
    fonds_propres_u = capital / max(1, len(elus))
    for t, prix, roc in elus:
        qte_ent = int(round(ordre_ibkr_u / prix))
        lignes_lundi.append({
            "Action": t,
            "Perf 65j": f"{roc:+.1f}%",
            "Statut": f"✅ À ACHETER ({levier_lundi:.2f}x)",
            "Fonds Propres": f"{fonds_propres_u:,.0f} $",
            "Ordre IBKR": f"{ordre_ibkr_u:,.0f} $",
            "Qté": qte_ent
        })

    st.dataframe(pd.DataFrame(lignes_lundi), use_container_width=True, hide_index=True)

with tab3:
    lignes_cl = [{"#": i + 1, "Action": t, "Cap.": f"{mcap/1e9:,.0f} Md$", "Perf 65j": f"{roc:+.2f}%"} for i, (t, mcap, prix, roc, en_q, fin_q) in enumerate(classement)]
    st.dataframe(pd.DataFrame(lignes_cl), use_container_width=True, hide_index=True)

with tab4:
    lignes_h = [{"Date": d.strftime("%d/%m"), "Op.": op, "Action": s, "Lev.": lv, "Motif": m, "Sem.": ps, "Tot.": pt} for d, op, s, lv, px, m, ps, pt in reversed(journal_events)]
    st.dataframe(pd.DataFrame(lignes_h), use_container_width=True, hide_index=True)
