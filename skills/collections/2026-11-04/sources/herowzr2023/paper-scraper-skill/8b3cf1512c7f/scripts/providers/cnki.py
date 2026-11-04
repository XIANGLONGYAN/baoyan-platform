from .base import Provider, ProviderSpec

PROVIDER = Provider(
    ProviderSpec(
        name="cnki",
        domains=("cnki.net", "cnki.com.cn"),
        doi_prefixes=("10.3969/",),
        pdf_patterns=(r"download", r"pdf", r"下载"),
        si_patterns=(r"附件", r"补充", r"supplement", r"supporting"),
    )
)
