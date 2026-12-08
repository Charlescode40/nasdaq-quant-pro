from AlgorithmImports import *

class QQQSimpleSMA200Algorithm(QCAlgorithm):

    def initialize(self):
        # ==============================================================================
        # 1. VARIABLES PARAMETRABLES (MODIFIEZ VOS REGLAGES ICI)
        # ==============================================================================
        self.date_debut = (2007, 1, 1)       # Date de debut du backtest
        self.date_fin = (2026, 6, 21)        # Date de fin du backtest
        self.capital_initial = 100000        # Capital de depart ($)

        self.actif = "QQQ"                   # "QQQ" (Nasdaq x1) ou "QLD" (Nasdaq x2)
        self.periode_sma = 200               # Moyenne mobile simple 200 jours
        self.exposition = 1.0                # 1.0 = 100% du capital investi
        # ==============================================================================

        self.set_start_date(*self.date_debut)
        self.set_end_date(*self.date_fin)
        self.set_cash(self.capital_initial)

        eq = self.add_equity(self.actif, Resolution.DAILY)
        self.sym = eq.symbol

        self.sma200 = self.sma(self.sym, self.periode_sma, Resolution.DAILY)
        self.set_warm_up(self.periode_sma + 5, Resolution.DAILY)

    def on_data(self, slice: Slice):
        if self.is_warming_up or not self.sma200.is_ready:
            return
        if not slice.bars.contains_key(self.sym):
            return

        prix_cloture = float(slice.bars[self.sym].close)
        valeur_sma = float(self.sma200.current.value)
        est_investi = self.portfolio[self.sym].invested

        # 1. ACHAT : Cloture au-dessus de la SMA 200
        if prix_cloture > valeur_sma and not est_investi:
            self.set_holdings(
                self.sym,
                self.exposition,
                tag=f"Achat {self.actif} ({prix_cloture:.2f}$ > SMA200 {valeur_sma:.2f}$)"
            )

        # 2. VENTE (CASH) : Cloture sous la SMA 200
        elif prix_cloture < valeur_sma and est_investi:
            self.liquidate(
                self.sym,
                tag=f"Vente Cash ({prix_cloture:.2f}$ < SMA200 {valeur_sma:.2f}$)"
            )
