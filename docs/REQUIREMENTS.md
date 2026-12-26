# Requirements

Use the smallest installation that covers your intended checks. You can test BioClaw locally before you link a chat.

| Task | What you need |
| --- | --- |
| Build the host service | macOS or Linux, Git, Node.js 26 or later and npm |
| Run interactive setup | Claude Code and a container runtime. Docker is the default. |
| Receive real replies | A registered chat, a connected channel and model credentials for the agent |
| Use FDA | Either agent image. The source is included in this checkout. |
| Add other servers | The corresponding [server checkouts](servers.md#checkout-paths), built locally |
| Run all suite tests | Python 3, the built sibling repositories and any dependencies that the individual tests require. Patents uses Python 3.15 and uv. |
| Run the full integration tests | Docker, a complete bundled image, internet access for public queries and the [fixture repositories](testing.md#check-a-complete-docker-image) for the method check |

## Check the host

```sh
node --version
npm --version
docker version
```

Check that Docker reports both a client and a server. If it reports only a client, start your Docker runtime and check the active context. If you use Apple Container, follow the [macOS notes](APPLE-CONTAINER-NETWORKING.md).

## Choose a deployment

Use the standard image for development when you want to mount local builds. Use the bundled image when you want to include selected builds in the image. Both modes need local storage for messages, sessions and group files. Database imports and the temporary DrugBank snapshot require additional disk space.

Start with the [setup guide](../README.md#set-up-bioclaw). Before you connect a shared chat, read [Permissions and data handling](SECURITY.md).
