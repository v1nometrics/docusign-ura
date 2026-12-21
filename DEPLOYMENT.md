# Operator guide

## Prepare an isolated stack

Start in a dedicated AWS sandbox with temporary credentials, Python 3.13, uv, Bash, zip and Terraform 1.12.2. AWS resources incur costs. Use fresh state and a unique bucket. Do not apply this configuration against legacy state. Resource addresses, document metadata and authentication have changed. Preserve existing buckets and records, and review any planned replacement before proceeding.

1. In a DocuSign developer account, configure [JWT impersonation](https://developers.docusign.com/platform/auth/jwt/) and grant the integration key consent for signature and impersonation. Use the API account ID and user GUID.
2. In [Connect](https://developers.docusign.com/platform/webhooks/connect/hmac/), generate an HMAC key. Use separate AWS Secrets Manager JSON secrets in the stack region, with the default Secrets Manager encryption key. Enter values directly in the console.
   - The processor needs `mode` (start with `demo`), `client` (integration key), `user`, `account` and `private_key` (RSA PEM with real line breaks after JSON decoding).
   - The listener needs `account` and `hmac` (the Connect key as issued).
3. From the repository root, build and review the stack. Supply secret ARNs only. Keep state encrypted and access-controlled.

```sh
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1
export TF_VAR_bucket=your-unique-inbox-name
export TF_VAR_processor_secret='REPLACE_WITH_PROCESSOR_ARN'
export TF_VAR_webhook_secret='REPLACE_WITH_LISTENER_ARN'
./infrastructure/build.sh
terraform -chdir=infrastructure init
terraform -chdir=infrastructure validate
terraform -chdir=infrastructure plan
terraform -chdir=infrastructure apply
terraform -chdir=infrastructure output -raw connect_url
```

4. Configure Connect for JSON SIM, HMAC signatures, acknowledgement and retries. Use the HTTPS URL above with envelope delivered, completed, declined and voided events. Limit notifications to the dedicated sender. Omit documents. Unrecognized envelope IDs return 503 to allow retries during the initial write.
5. Give the CLI identity only S3 PutObject on the inbox prefix. Dashboard and export identities need DynamoDB Scan on the ledger. The dashboard scans the whole table on each reload. Keep this deployment small.

## Sandbox acceptance

```sh
uv venv --python 3.13
source .venv/bin/activate
uv pip install -r requirements-cli.txt
export TABLE=ura-envelopes
python -m ura upload batch.csv
python -m ura upload batch.csv --bucket "$TF_VAR_bucket"
python -m ura.dashboard --aws
```

Use a controlled inbox and a non-sensitive test PDF with a single searchable /sn1/ anchor. The second command with a bucket initiates real delivery through the configured account. Check the recipient, document, anchor and envelope ID. Repeat the identical upload and verify it is skipped. Sign, refresh the dashboard and check that only the matching envelope changes. Verify unsigned requests return 401 and inspect Connect delivery logs and the ura-failed queue.

Production requires separate credentials, a production-enabled integration, consent, live Connect configuration, a separate stack/account and processor mode `live`. Establish monitoring, retention, access reviews and incident response before handling customer data.

## Optional Sheets snapshot

Configure [gspread service account credentials](https://docs.gspread.org/en/latest/oauth2.html) outside this repository. Share a restricted spreadsheet with the service account and create a dedicated **Envelopes** tab. Run `python -m ura export SHEET_ID`. This replaces columns A through F, including clearing stale rows. It writes literal values and excludes pending uploads. Rerun to refresh.

## Recovery

- Inspect the Lambda error count, throttles, Connect failures, and visible messages in the ura-failed SQS queue. The queue retains failed upload events for 14 days. Configure alerts for the operator responsible for these resources.
- A pending reservation records the object key and version. Check the exact S3 metadata and reconcile against DocuSign sent items before retrying. If an envelope exists, restore its ledger row using its provider ID, title, name, email, status, updated UTC timestamp and upload reservation ID. Mark the reservation processed with its envelope ID and retry any missed Connect notifications.
- Only after proving no envelope exists and stopping concurrent processing, remove the corresponding pending reservation and replay the original event. Never blindly re-upload a new version. Identical CLI submissions are deduplicated while the original object remains current.
- To pause delivery, revoke inbox writes and disable the S3 notification after draining events. Keep the listener active for outstanding envelopes. Roll back using the previous reviewed package and a reviewed Terraform plan. Preserve state, document versions and the ledger.
