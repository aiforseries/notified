from __future__ import annotations

import logging
from datetime import date

from ..models import Item

log = logging.getLogger(__name__)


class Source:
    """Base class for one regulator feed.

    Subclasses set the class attributes and implement fetch(). fetch() must:
      * return Items dated on/after `since` (items with unknown date may be included),
      * stop paginating once it passes `since` (be polite to govt servers),
      * raise an exception on total failure (the runner records it per-source;
        one broken site never stops the others). An empty list means "I read the listing and nothing is in
        range"; a page without its listing is a failure, never an empty result,
      * call self.problem() when part of the source could not be read but the rest is worth keeping.
    """
    id: str = ""            # unique snake_case id, e.g. "sebi_circulars"
    regulator: str = ""     # short label shown in UI/Excel, e.g. "SEBI"
    name: str = ""          # human name, e.g. "SEBI - Circulars"
    group: str = ""         # UI group: "ICAI & Audit" | "MCA" | "Direct Tax" | "GST & Customs" | "SEBI" | "RBI" | "Labour" | "Data Protection"
    homepage: str = ""      # listing page, for the user to check manually if the adapter breaks
    enabled_by_default: bool = True  # False = shown in UI but unticked (e.g. high volume)
    # True for "What's New"-style lists whose posts carry no date: the first run keeps only undated items that
    # mention the current year and remembers the rest; later runs show undated items that are new since then.
    undated_baseline: bool = False
    note: str = ""          # a known limit of this source, shown beside it in the app

    def __init__(self):
        self.problems: list[str] = []   # parts the last fetch() could not read

    def problem(self, what: str, error: Exception | str = "") -> None:
        detail = f"{type(error).__name__}: {str(error)[:120]}" if isinstance(error, Exception) else error
        self.problems.append(f"{what}: {detail}" if detail else what)
        log.warning("%s incomplete: %s", self.id, self.problems[-1])

    def fetch(self, since: date) -> list[Item]:
        raise NotImplementedError

    def resolve_pdf(self, item: Item) -> str:
        """Called only when the user opted to download PDFs and item.pdf_url is empty.
        Override to fetch the detail page and return the PDF link (or "")."""
        return ""

    def item(self, **kw) -> Item:
        return Item(source_id=self.id, regulator=self.regulator, **kw)
