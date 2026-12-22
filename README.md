# URA · DocuSign envelope tracker

Send a batch of PDFs for signature and track each envelope independently, even when two contracts go to the same person. URA pairs a Python CLI with an AWS pipeline and a read-only dashboard.

[Try the interactive demo](https://v1nometrics.github.io/docusign-ura/) · [AWS setup](DEPLOYMENT.md) · [Security](SECURITY.md)

[![URA dashboard showing seven sample envelopes and their signature status](docs/demo-1280.png)](https://v1nometrics.github.io/docusign-ura/)

## Try it locally

With Python 3.13, the dashboard runs without installing packages or configuring accounts.

```sh
git clone https://github.com/v1nometrics/docusign-ura.git
cd docusign-ura
python3 -m ura.dashboard
```

Open [127.0.0.1:8765](http://127.0.0.1:8765). Search for **Maya Chen** to see two separate agreements, open the design license, then simulate a new envelope and mark it completed. The demo keeps fictional records in browser memory. Reload to reset.

## Prepare a batch

Put a UTF-8 CSV next to the PDFs. Each row represents one PDF and one signer. Place the searchable text `/sn1/` where the signature belongs.

```csv
file,name,email,title
nda.pdf,Ada Souza,ada@example.com,Mutual NDA
license.pdf,Ada Souza,ada@example.com,Design license
```

```sh
python3 -m ura upload batch.csv
```

This checks the entire batch locally before any upload. It checks paths, required fields, basic email syntax, duplicate rows, PDF headers and size (5 MiB per file, 100 rows maximum). Review the document contents, anchor and recipients yourself. Only adding `--bucket` triggers uploads and potential emails.

## How a signature travels

1. The CLI writes a PDF and its recipient metadata to a private, versioned S3 bucket. Repeating the same batch skips existing objects.
2. A Lambda reads **that object version**, reserves it in DynamoDB and asks DocuSign to email the signer. Each envelope gets its own record.
3. DocuSign Connect posts a signed event to API Gateway. A second Lambda verifies the raw body and account, then applies the status by envelope ID. Late events cannot reopen a completed, declined or voided envelope.
4. The dashboard reads a snapshot from DynamoDB. An optional command exports that snapshot to a dedicated Google Sheets tab.

If a submission times out, URA leaves it pending for reconciliation instead of risking another email. See the [operator guide](DEPLOYMENT.md#recovery).

The dashboard uses the [v1torres.dev](https://v1torres.dev) identity: Geist and Geist Mono (SIL Open Font License, [docs/OFL.txt](docs/OFL.txt)), paper and grafite tones, and status marked by shape and word rather than color.

**Scope.** This is a reference implementation for small batches. Tests exercise simulated AWS services and mocked DocuSign responses. Verify a sandbox signature before using real documents. The new stack replaces the legacy Flask endpoints, file-name parsing and embedded signing links. It requires a fresh deployment.

## Development

```sh
uv venv --python 3.13
source .venv/bin/activate
uv pip install -r requirements-dev.txt
ruff check ura tests
ruff format --check ura tests
python -m unittest -v
playwright install chromium
python -m ura.dashboard  # run python -m tests.browser in a second activated shell
```

The [checks workflow](.github/workflows/checks.yml) also packages the Linux Lambda archive and validates Terraform. To refresh the Lambda dependencies, run `uv pip compile requirements.txt --python-version 3.13 -o requirements.lock` and review the resulting pins.

URA is an independent project. DocuSign accounts and AWS resources are managed separately.
