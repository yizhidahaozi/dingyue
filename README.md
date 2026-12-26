# Subscription automation

Runs every 6 hours (or manually) and publishes generated files to
[yizhidahaozi/free-vpn-subscriptions](https://github.com/yizhidahaozi/free-vpn-subscriptions).

## One-time setup

In **Settings → Secrets and variables → Actions**, add:

- Name: `OUTPUT_REPO_TOKEN`
- Value: a fine-grained GitHub token for `yizhidahaozi/free-vpn-subscriptions`
  with **Contents: Read and write** permission.

Then open **Actions → Update public VPN subscriptions → Run workflow**.

The collector fetches public URI lists, removes duplicates, and performs a TCP
connection check before exporting Clash YAML, sing-box JSON, and a Base64 list.
A TCP check is not a full proxy handshake, speed test, privacy audit, or guarantee
that a node works. Public free nodes may log or inspect traffic; do not use them
for accounts, payments, or sensitive data.
