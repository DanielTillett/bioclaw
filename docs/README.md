# BioClaw documentation

## Set up and use BioClaw

| Your task | Guide |
| --- | --- |
| Connect your first chat | [Quick start](../README.md#set-up-bioclaw) · [中文说明](../README_zh.md) |
| Check the software that you need | [Requirements](REQUIREMENTS.md) |
| Choose a server or find a method | [Server setup and repositories](servers.md) · [Searchable HTML directory](index.html) |
| Configure FDA or DrugBank | [Drug and regulatory setup](drug-regulatory.md) |
| Check network access on macOS | [Apple Container networking](APPLE-CONTAINER-NETWORKING.md) |
| Decide who can use a group or see its files | [Permissions and data handling](SECURITY.md) |
| Diagnose a failed request | [Troubleshooting](DEBUG_CHECKLIST.md) · [Test results](testing.md#interpret-the-results) |

Download `index.html` and open it locally to search all 491 operations by server, tool or method. The directory works without a network connection. Repository links require internet access.

## Maintain the installation

- [Architecture and data flow](SPEC.md) explains how a message reaches a container and how the service returns the reply.
- [Skills and tools](skills.md) explains which instructions run inside the container and which change your installation.
- [Development checks](testing.md), [contribution rules](../CONTRIBUTING.md) and [change history](../CHANGELOG.md) cover changes to the code and guides.
- [FDA guide](../container/fda-mcp/docs/fda-guide.md) covers the included server. See also the [book implementation](../container/fda-mcp/docs/orange-purple-book-implementation.md) and [database schema](../container/fda-mcp/docs/orange-purple-book-schema.md).

## Background and proposals

The following documents record earlier decisions and ideas. For current behaviour, use the guides above.

- [Earlier skills proposal](nanorepo-architecture.md) · [Upstream skills architecture](nanoclaw-architecture-final.md) · [Earlier SDK internals](SDK_DEEP_DIVE.md)

- [Reverse-Engineered: 116-Marker Peptide Pharmacogenomics Panel](116-marker-panel-reverse-engineered.md)
- [Personal Biomarker Dashboard Agent](personal-biomarker-dashboard-agent.md)
- [Pharma BD Intelligence Skill Design](pharma-bd-intelligence-skill-design.md)
- [Pharma CI Monitor Skill Design](pharma-ci-monitor-skill-design.md)
- [Pharma Intelligence Platform Expansion](pharma-intelligence-platform-expansion.md)
- [Pharma Market Sizing & Epidemiology Skill Design](pharma-market-sizing-skill-design.md)
- [Pharma Persona Gap Analysis](pharma-persona-gap-analysis.md)
- [Proteomics + AI Thesis — What We Can Build](proteomics-thesis-brainstorm.md)
- [Wearable Integrations for Biomarker Dashboard Agent](wearable-integrations.md)
