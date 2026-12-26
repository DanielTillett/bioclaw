# Troubleshoot BioClaw

Start in the BioClaw checkout. Identify the first step that failed before changing credentials or rebuilding an image.

```sh
npm run setup -- --step verify
tail -n 40 logs/setup.log
```

The setup check reports the service, authentication and group configuration. It does not prove that every provider is reachable. Keep log contents private.

## The service does not start

Check `logs/nanoclaw.log` and `logs/nanoclaw.error.log`. If a build is missing, run `npm ci` and `npm run build`. Check the service that your setup installed.

| Installation | Check status | Restart after a change |
| --- | --- | --- |
| macOS launchd | `launchctl print gui/$(id -u)/com.nanoclaw` | `launchctl kickstart -k gui/$(id -u)/com.nanoclaw` |
| Linux user service | `systemctl --user status nanoclaw` | `systemctl --user restart nanoclaw` |
| Linux system service | `systemctl status nanoclaw` | `sudo systemctl restart nanoclaw` |

Run only the command that matches your installation. A restart can interrupt active requests. Avoid running a second copy of the service while you diagnose a problem.

## A message receives no reply

1. Confirm that the channel is connected and that the chat is registered. For WhatsApp, check linked devices on the phone. WhatsApp Desktop and BioClaw have separate sessions.
2. Check `ASSISTANT_NAME` and the group’s trigger rule. If a mention is required, start the message with `@Andy` or your configured name. Check the sender allowlist.
3. Check that the configured image exists in the active Docker context. Run `docker image ls` and `docker ps`. A container may exit before you inspect it.
4. If the agent starts but cannot authenticate, check the model settings selected during `/setup`. A signed-in desktop application alone does not configure a container.
5. If WhatsApp reports that the session is no longer linked, use `/setup` to link the account again. Keep the QR code and pairing code private.

## A tool is missing

Check the exact path in `.env` against the [server directory](servers.md#checkout-paths). For a Node.js server, check that `build/index.js` exists. For Patents, check the Python source directory. For DrugBank, check the [database requirements](drug-regulatory.md#drugbank-data).

After a change, rebuild the selected image or compile the host override. A mounted build takes priority over its bundled copy. Restart the service to reload settings and start a fresh session to check the new configuration.

## A tool returns an error

| Symptom | Next check |
| --- | --- |
| Missing or invalid argument | Read the tool’s `inputSchema` through `tools/list`. For a shared tool, check the exact `method` value. |
| No matching records | Check the identifier, dataset, dates, pagination and applied filters. |
| HTTP 403 or verification page | Check the provider’s access requirements. Treat access as unverified. |
| HTTP 429 | Pause requests and follow the provider’s retry advice. |
| DNS error, TLS reset or timeout | Compare network access from the host and the container. Record the failing hostname and time. Keep certificate verification enabled. |
| Partial response | Inspect warnings, per-item failures, missing periods and result limits before using the data. |

The EU Filings server retries temporary failures for `get_company_filings` and `get_country_companies`. Each list request has a shared 55-second deadline. Allow time for the retries before repeating the request.

For a reproducible report, record the image tag, server, tool, method, redacted inputs and [test outcome](testing.md#interpret-the-results). Exclude credentials, private messages and confidential queries.
