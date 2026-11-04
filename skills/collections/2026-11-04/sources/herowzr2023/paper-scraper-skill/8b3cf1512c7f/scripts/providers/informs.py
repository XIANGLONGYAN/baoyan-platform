from .base import Provider, ProviderSpec

PROVIDER = Provider(
    ProviderSpec(
        name="informs",
        domains=("pubsonline.informs.org", "informs.org"),
        doi_prefixes=("10.1287/",),
        pdf_templates=("https://pubsonline.informs.org/doi/pdf/{doi}?download=true",),
        pdf_patterns=(r"/doi/pdf/", r"/doi/epdf/", r"\.pdf(?:[?#]|$)", r"download pdf"),
        si_patterns=(r"supplement", r"supporting information", r"additional file"),
    )
)
