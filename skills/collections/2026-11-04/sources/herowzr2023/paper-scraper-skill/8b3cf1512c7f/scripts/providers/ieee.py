from __future__ import annotations

import re

from .base import Provider, ProviderSpec


class IEEEProvider(Provider):
    def derived_pdf_candidates(self, doi: str, landing_url: str) -> list[str]:
        values = super().derived_pdf_candidates(doi, landing_url)
        match = re.search(r"/document/(\d+)", landing_url, re.IGNORECASE)
        if match:
            values.insert(
                0,
                f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={match.group(1)}",
            )
        return values


PROVIDER = IEEEProvider(
    ProviderSpec(
        name="ieee",
        domains=("ieeexplore.ieee.org", "ieee.org"),
        doi_prefixes=("10.1109/",),
        pdf_patterns=(
            r"stampPDF/getPDF",
            r"/stamp/stamp\.jsp",
            r"\.pdf(?:[?#]|$)",
            r"download pdf",
        ),
        si_patterns=(r"multimedia", r"supplement", r"additional file"),
    )
)
