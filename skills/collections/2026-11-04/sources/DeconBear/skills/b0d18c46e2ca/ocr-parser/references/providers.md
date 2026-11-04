# Provider reference

One section per supported OCR provider. The script's defaults are at the top of each section — override per call with `--model`, `--base`, or `--key`.

**Default Qwen model: `qwen3.5-ocr`.**

## Quick verification commands

```bash
python scripts/ocr_parser.py --help
python scripts/qwen_pdf_package.py --help
```

---

## qwen — Alibaba Cloud DashScope (default: `qwen3.5-ocr`)

- **Auth**: `Authorization: Bearer $DASHSCOPE_API_KEY`
- **Default model**: **`qwen3.5-ocr`**
- **Env vars**: `DASHSCOPE_API_KEY`
- **Override**: `--model <id>`, `--key <key>`, `--base <url>`

### PDF (recommended)

- **API**: OpenAI-compatible **Response API**  
  `POST https://dashscope.aliyuncs.com/compatible-mode/v1/responses`
- **Task**: `ocr_options.task = document_parsing`
- **Limits**: ≤50 pages and ≤100 MB per request (longer PDFs are auto-split)
- **Packaging**: `scripts/qwen_pdf_package.py`

```bash
python scripts/qwen_pdf_package.py ./paper.pdf --out-dir ./ref/paper
python scripts/ocr_parser.py --provider qwen ./paper.pdf --package-dir ./ref/paper
```

### PDF package layout (QM/reference style)

```text
<name>/
  <name>.pdf
  <name>.md          # image refs: images/...
  images/
  _pages/            # ≤50-page chunks
  _ocr_raw/          # optional
  _ocr_meta.json
```

### Image

- Chat completions endpoint:  
  `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions`
- If `qwen3.5-ocr` returns empty on chat, the script falls back to `qwen-vl-plus`.

### Docs

<https://help.aliyun.com/zh/model-studio/qwen-vl-ocr>

---

## volcano — Volcano Engine Ark / 火山方舟 (sync image → text)

- **API style**: OpenAI-compatible chat completions.
- **Endpoint**: `https://ark.cn-beijing.volces.com/api/v3/chat/completions`
- **Auth**: `Authorization: Bearer $VOLCANO_API_KEY`
- **Input**: image — local file or `http(s)://` URL.
- **Default model**: `doubao-1.5-vision-pro-32k`
- **Env vars**: `VOLCANO_API_KEY`
- **Override**: `--model <id>`, `--key <key>`, `--base <url>`

> Verify the model id against current Ark docs before relying on this provider.

---

## unisound — Unisound (云知声) U1 OCR (async 4-step PDF → markdown)

- **Endpoint base**: `https://maas-api.hivoice.cn`
- **Auth**: `Authorization: Bearer $UNISOUND_API_KEY`
- **Input**: PDF only (≤100 MB)
- **Default model**: `u1-ocr`
- Prefer **qwen3.5-ocr** + `qwen_pdf_package.py` unless the user asks for Unisound.

```bash
python scripts/ocr_parser.py --provider unisound --images-dir ./imgs paper.pdf -o paper.md
```

---

## Adding a new provider

1. Add `<name>_ocr(...)` in `scripts/ocr_parser.py`.
2. Register in `PROVIDERS`.
3. Add the env var to `.env.example`.
4. Document it here.
