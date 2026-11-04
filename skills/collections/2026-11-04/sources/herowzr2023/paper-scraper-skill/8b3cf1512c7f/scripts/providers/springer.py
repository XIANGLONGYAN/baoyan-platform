from .base import Provider, ProviderSpec

PROVIDER = Provider(
    ProviderSpec(
        name="springer",
        domains=(
            "link.springer.com",
            "springer.com",
            "springernature.com",
            "nature.com",
        ),
        extra_download_domains=(
            "static-content.springer.com",
            "media.springernature.com",
        ),
        doi_prefixes=("10.1007/", "10.1038/"),
        pdf_templates=("https://link.springer.com/content/pdf/{doi}.pdf",),
        pdf_patterns=(r"/content/pdf/", r"\.pdf(?:[?#]|$)", r"download pdf"),
        si_patterns=(r"supplement", r"electronic supplementary", r"additional file"),
    )
)
