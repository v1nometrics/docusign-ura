# Security

Report vulnerabilities through [GitHub private reporting](https://github.com/v1nometrics/docusign-ura/security/advisories/new). Include a minimal reproduction with synthetic data. Keep credentials, contract contents, envelope links and personal information out of issues and logs.

Treat credentials from historical revisions as compromised. Disable affected keys, inspect CloudTrail and billing, replace credentials in dependent services, and verify revocation with the account administrator. Removing a file from the current branch does not revoke a key or erase earlier copies.

Use short-lived AWS identities and separate Secrets Manager secrets for the sender and listener. Restrict writes to the inbox to trusted operators. Write access can trigger email. Restrict reads of S3 versions, metadata, DynamoDB, exports, backups and failure queues to people authorized to handle signer data.

The dashboard is for a trusted local machine. It binds to loopback without user authentication. Do not expose it through port forwarding, proxies or a public interface. The public demo serves static files from docs only. Never put private data in that directory.
