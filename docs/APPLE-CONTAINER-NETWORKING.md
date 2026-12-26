# Apple Container networking

Use this guide if you selected Apple Container on macOS. BioClaw’s automated live MCP checks use Docker. A successful Docker test does not verify the Apple Container network.

## Identify the failing connection

1. Run `container system status`. If the runtime is stopped, start it with `container system start`.
2. Check the image name with `container image list`. Use the same image and network settings as the agent when you test connectivity.
3. Check name resolution from the host and then from a disposable container. This example uses the standard image and sends no credentials.

```sh
node -e "require('node:dns').lookup('api.fda.gov', console.log)"
container run --rm --entrypoint node nanoclaw-agent:latest -e "require('node:dns').lookup('api.fda.gov', console.log)"
```

## Interpret the result

If both lookups fail, check the host network and DNS settings first. If only the container fails, review the runtime’s network configuration and any VPN or managed network rules. If both lookups succeed but the request fails, record the TLS or HTTP error separately.

Avoid changing system forwarding settings or replacing firewall rules as a general troubleshooting step. Consult the [Apple Container project](https://github.com/apple/container) for the version that you installed. Return to [BioClaw troubleshooting](DEBUG_CHECKLIST.md) to check the service and tool configuration.
