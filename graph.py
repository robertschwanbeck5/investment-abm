"""Ownership ledger: who holds which shares.

The graph records holders, issuers and share counts. It never touches cash or
prices. An edge ``firm -> issuer`` carries the number of ``shares`` the firm
holds, where the issuer is an asset or another firm. Outside investors are
implicit: they hold every share that no firm holds.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from typing import TYPE_CHECKING

import networkx as nx
import numpy as np

if TYPE_CHECKING:
    from agents import Asset, Firm

    Issuer = Asset | Firm

# Holdings at or below this size count as zero, and their edge is removed.
EPS = 1e-9


class OutsideInvestors:
    """Everyone outside the model.

    Outside investors hold every share that no firm holds. ``cash`` is the net
    cash flow to them, so every trade and revenue payment has two sides. It
    can be negative.
    """

    def __init__(self) -> None:
        self.cash = 0.0


class OwnershipGraph:
    """Equity holdings of firms in assets and in each other, as a directed graph.

    Args:
        assets: The economy's assets.
        firms: The economy's firms. Matrix rows and columns follow this order.
        outside: The economy's outside investors.
    """

    def __init__(
        self,
        assets: Iterable[Asset],
        firms: Iterable[Firm],
        outside: OutsideInvestors,
    ) -> None:
        self.assets = tuple(assets)
        self.firms = tuple(firms)
        self.outside = outside
        self.firm_index = {firm: i for i, firm in enumerate(self.firms)}
        self.g = nx.DiGraph()
        self.g.add_nodes_from(self.assets)
        self.g.add_nodes_from(self.firms)

    def shares(self, holder: Firm | OutsideInvestors, issuer: Issuer) -> float:
        """Return the shares of ``issuer`` held by ``holder``."""
        if holder is self.outside:
            return self.outside_shares(issuer)
        return self.g.get_edge_data(holder, issuer, default={"shares": 0.0})["shares"]

    def outside_shares(self, issuer: Issuer) -> float:
        """Return the shares of ``issuer`` held by outside investors."""
        return issuer.total_shares - sum(shares for _, shares in self.holders(issuer))

    def holdings(self, holder: Firm) -> Iterator[tuple[Issuer, float]]:
        """Yield ``(issuer, shares)`` for every issuer that ``holder`` holds."""
        for issuer, data in self.g.succ[holder].items():
            yield issuer, data["shares"]

    def holders(self, issuer: Issuer) -> Iterator[tuple[Firm, float]]:
        """Yield ``(firm, shares)`` for every firm that holds ``issuer``."""
        for holder, data in self.g.pred[issuer].items():
            yield holder, data["shares"]

    def move_shares(
        self,
        issuer: Issuer,
        seller: Firm | OutsideInvestors,
        buyer: Firm | OutsideInvestors,
        quantity: float,
    ) -> None:
        """Move shares of ``issuer`` from ``seller`` to ``buyer``.

        The caller makes sure the seller holds the shares.

        Args:
            issuer: The asset or firm whose shares move.
            seller: The selling firm, or outside investors.
            buyer: The buying firm, or outside investors.
            quantity: Number of shares to move.
        """
        for holder, change in ((seller, -quantity), (buyer, quantity)):
            if holder is self.outside:
                continue
            shares = self.shares(holder, issuer) + change
            if shares > EPS:
                self.g.add_edge(holder, issuer, shares=shares)
            elif self.g.has_edge(holder, issuer):
                self.g.remove_edge(holder, issuer)

    def cross_holdings(self) -> np.ndarray:
        """Return C, where ``C[i, j]`` is the fraction of firm j held by firm i."""
        return self._fractions_held(self.firms)

    def asset_holdings(self) -> np.ndarray:
        """Return D, where ``D[i, k]`` is the fraction of asset k held by firm i."""
        return self._fractions_held(self.assets)

    def _fractions_held(self, issuers: Sequence[Issuer]) -> np.ndarray:
        """Return the fraction of each issuer (columns) held by each firm (rows)."""
        fractions = np.zeros((len(self.firms), len(issuers)))
        for j, issuer in enumerate(issuers):
            for holder, shares in self.holders(issuer):
                fractions[self.firm_index[holder], j] = shares / issuer.total_shares
        return fractions

    def circularity(self) -> float:
        """Return the share of cross-holding weight that lies on ownership cycles.

        An edge lies on a cycle exactly when both of its ends are in the same
        strongly connected component, so no cycles need to be listed.
        """
        firm_graph = self.g.subgraph(self.firms)
        component = {
            firm: i
            for i, members in enumerate(nx.strongly_connected_components(firm_graph))
            for firm in members
        }
        total = cyclic = 0.0
        for holder, issuer, data in firm_graph.edges(data=True):
            weight = data["shares"] / issuer.total_shares
            total += weight
            if component[holder] == component[issuer]:
                cyclic += weight
        return cyclic / total if total else 0.0
