# Choose a skill or tool

Use a **setup skill** to change the installation, an **agent skill** to guide a task and an **MCP tool** to request data. BioClaw has 189 agent skills. A fully configured installation also has 189 MCP tools. The two counts are independent.

| What you want to do | Where to start |
| --- | --- |
| Connect a channel or diagnose the service | Run `/setup` or `/debug` in Claude Code from the BioClaw checkout. See [setup skills](../.claude/skills). |
| Plan a literature review | Ask the agent in your registered chat to use the [systematic literature review skill](../container/skills/systematic-literature-reviewer/SKILL.md). Specify the question and selection criteria. |
| Review a paper or draft a report | Check the [peer review](../container/skills/peer-review/SKILL.md) and [scientific writing](../container/skills/scientific-writing/SKILL.md) instructions. |
| Retrieve a publication record | Configure [PubMed](servers.md#add-one-server) and check its [available tools](index.html). |

## Check what a skill needs

Open the skill’s folder in the [agent skill directory](../container/skills) and read `SKILL.md`. Some folders include recipes or scripts. Check the inputs, dependencies, provider terms and output paths before using them. A skill can describe a task that needs a server you have not installed.

For example, ask the agent to summarise a public abstract by its PubMed ID. Ask it to return the title, identifier and source link and to say whether it read the abstract or the full text. Check the source before relying on the summary.

If the agent cannot find a tool, check the [server configuration](servers.md) and [test the relevant suite](testing.md). For a missing command in Claude Code, check that you opened the BioClaw checkout and that the corresponding setup skill is installed.
