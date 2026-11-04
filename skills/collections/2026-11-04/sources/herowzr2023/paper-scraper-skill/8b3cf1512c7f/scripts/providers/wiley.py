from .base import Provider, ProviderSpec

PROVIDER = Provider(
    ProviderSpec(
        name="wiley",
        domains=("onlinelibrary.wiley.com", "wiley.com"),
        extra_download_domains=("wiley.com", "wileyusercontent.com"),
        doi_prefixes=("10.1002/", "10.1111/"),
        pdf_templates=(
            "https://onlinelibrary.wiley.com/doi/pdfdirect/{doi}?download=true",
        ),
        pdf_patterns=(
            r"/doi/pdfdirect/",
            r"/doi/(?:pdf|epdf)/",
            r"\.pdf(?:[?#]|$)",
            r"download pdf",
        ),
        si_patterns=(r"supporting information", r"supinfo", r"supplement"),
    )
)
