"""Ownership ledger: the single source of truth for who holds which shares.

Ground rules for this module:
- It knows holders, issuers and share counts. It never touches cash or prices.
- It never imports agents at runtime (avoids circular imports); node kinds are
  stored as node attributes instead.
- Every mutation goes through ``set_shares`` / ``move_shares``, which enforce
  the accounting invariants (no negative holdings, never more than issued).
- Outside investors are implicit: they hold whatever firms do not.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, Literal

import networkx as nx
import numpy as np

if TYPE_CHECKING:
    from agents import Asset, Firm

    Issuer = Asset | Firm

Kind = Literal["asset", "firm"]
EPS = 1e-9


class OutsideInvestors:
    """Everyone outside the model.

    Holds every share that no firm holds, and keeps a cash account so every
    trade has a paying side and a receiving side. ``cash`` is the net flow to
    the outside sector and can be negative.
    """

    def __init__(self) -> None:
        self.cash = 0.0

    def __repr__(self) -> str:
        return "OutsideInvestors()"


class OwnershipGraph:
    """Equity holdings among firms and assets, stored as a directed graph.

    An edge ``holder -> issuer`` carries ``shares``. Whether it is an asset
    stake or a cross-holding is read from the issuer's node ``kind``.
    Later layers (debt, supply contracts) should be separate DiGraphs held
    by this class, so each layer keeps one edge per pair and one weight.
    """

    def __init__(
        self,
        assets: Iterable[Asset],
        firms: Iterable[Firm],
        outside: OutsideInvestors,
    ) -> None:
        self.outside = outside
        self.assets: tuple[Asset, ...] = tuple(assets)
        self.firms: tuple[Firm, ...] = tuple(firms)
        # Stable orderings used for every matrix this class exports.
        self.asset_index = {asset: i for i, asset in enumerate(self.assets)}
        self.firm_index = {firm: i for i, firm in enumerate(self.firms)}
        self.g = nx.DiGraph()
        self.g.add_nodes_from(self.assets, kind="asset")
        self.g.add_nodes_from(self.firms, kind="firm")

    # ------------------------------------------------------------------ queries
    def kind(self, node: object) -> Kind:
        if node not in self.g:
            raise ValueError(f"{node!r} is not in the ownership graph.")
        return self.g.nodes[node]["kind"]

    def shares(self, holder: object, issuer: Issuer) -> float:
        """Shares of ``issuer`` held by ``holder`` (outside investors included)."""
        if holder is self.outside:
            return self.outside_shares(issuer)
        data = self.g.get_edge_data(holder, issuer)
        return 0.0 if data is None else data["shares"]

    def holdings(
        self, holder: Firm, kind: Kind | None = None
    ) -> Iterator[tuple[Issuer, float]]:
        """Yield ``(issuer, shares)`` for everything ``holder`` holds."""
        for issuer, data in self.g.succ[holder].items():
            if kind is None or self.g.nodes[issuer]["kind"] == kind:
                yield issuer, data["shares"]

    def holders(self, issuer: Issuer) -> Iterator[tuple[Firm, float]]:
        """Yield ``(firm, shares)`` for every firm holding ``issuer``."""
        for holder, data in self.g.pred[issuer].items():
            yield holder, data["shares"]

    def held_shares(self, issuer: Issuer) -> float:
        """Shares of ``issuer`` held by firms."""
        return sum(shares for _, shares in self.holders(issuer))

    def outside_shares(self, issuer: Issuer) -> float:
        """Shares of ``issuer`` held by outside investors."""
        return issuer.total_shares - self.held_shares(issuer)

    # ---------------------------------------------------------------- mutation
    def set_shares(self, holder: Firm, issuer: Issuer, shares: float) -> None:
        """Set a firm's holding. Use for setup and tests; trades use move_shares."""
        if self.kind(holder) != "firm":
            raise ValueError("Only firms hold shares on the graph.")
        self.kind(issuer)  # validates membership
        if holder is issuer:
            raise ValueError("Firms cannot hold their own shares.")
        if abs(shares) < EPS:
            shares = 0.0
        if shares < 0.0:
            raise ValueError("Share quantities cannot be negative.")
        others = self.held_shares(issuer) - self.shares(holder, issuer)
        if others + shares > issuer.total_shares + EPS:
            raise ValueError("Holdings cannot exceed the shares an issuer has issued.")
        if shares == 0.0:
            if self.g.has_edge(holder, issuer):
                self.g.remove_edge(holder, issuer)
        else:
            self.g.add_edge(holder, issuer, shares=float(shares))

    def move_shares(
        self, issuer: Issuer, seller: object, buyer: object, quantity: float
    ) -> None:
        """Move shares between two holders; either side may be outside investors."""
        if quantity <= 0.0:
            raise ValueError("Quantity must be positive.")
        # Decrease first so the issued-shares check never sees a transient overshoot.
        if seller is not self.outside:
            self.set_shares(seller, issuer, self.shares(seller, issuer) - quantity)
        if buyer is not self.outside:
            self.set_shares(buyer, issuer, self.shares(buyer, issuer) + quantity)

    # ---------------------------------------------------------------- matrices
    def cross_holdings(self) -> np.ndarray:
        """EGJ's C: ``C[i, j]`` is the fraction of firm j held by firm i."""
        C = np.zeros((len(self.firms), len(self.firms)))
        for j, firm in enumerate(self.firms):
            for holder, shares in self.holders(firm):
                C[self.firm_index[holder], j] = shares / firm.total_shares
        return C

    def asset_holdings(self) -> np.ndarray:
        """EGJ's D: ``D[i, k]`` is the fraction of asset k held by firm i."""
        D = np.zeros((len(self.firms), len(self.assets)))
        for k, asset in enumerate(self.assets):
            for holder, shares in self.holders(asset):
                D[self.firm_index[holder], k] = shares / asset.total_shares
        return D

    # ----------------------------------------------------------------- metrics
    def circularity(self) -> float:
        """Share of cross-holding weight that sits on directed ownership cycles.

        An edge u -> v lies on a cycle iff u and v share a strongly connected
        component, so this costs one SCC pass rather than cycle enumeration.
        """
        firm_graph = self.g.subgraph(self.firms)
        component = {}
        for cid, nodes in enumerate(nx.strongly_connected_components(firm_graph)):
            for node in nodes:
                component[node] = cid
        total = cyclic = 0.0
        for u, v, data in firm_graph.edges(data=True):
            weight = data["shares"] / v.total_shares
            total += weight
            if component[u] == component[v]:
                cyclic += weight
        return cyclic / total if total else 0.0
