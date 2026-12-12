# SkillForge · Merry Shipmas entry

## Ready to enter

| Field | Value |
| --- | --- |
| Project | SkillForge |
| Challenge | Fetch.ai · Get your agent hired |
| Pitch | Give SkillForge a coding task. It ranks public GitHub projects and links to verified SKILL.md files that match your requirements. |
| Project ID | esslope |
| Agent address | `agent1qg66rm5xmwr9emtpqfflz8z96umm25n266kxle39p6gehm0457z92rvup5h` |
| Agentverse profile URL | https://agentverse.ai/agents/details/agent1qg66rm5xmwr9emtpqfflz8z96umm25n266kxle39p6gehm0457z92rvup5h/profile |
| Example prompt | Find Python PDF extraction repos and skills for offline use. |
| Direct ASI:One handle / URL | Pending a claimed handle and a successful direct chat. Enter the confirmed handle and its tested URL. |
| Public first version / change from feedback | Fill from the actual release and peer feedback after live testing. |

The event portal's account-specific submission screen was unavailable for independent inspection. Check the live form for additional fields before submitting. Submit opens after the feedback gate. Event close is 20 December 2026 at 13:29 IST. [Builder rules](https://merryshipmas.com/rules)

## Evidence on 12 December 2026

- Fetch's public Almanac API returned the exact address, active status, two protocol digests and the Agentverse mailbox submission endpoint. The worker logged successful publication of AgentChatProtocol. The mailbox endpoint is advertised before the account owner creates a mailbox.
- The worker initially reported a missing mailbox. The profile URL is derived from the registered address. The owner must connect the mailbox, confirm the handle and time a real ASI:One reply. The estimated indexing window from the project brief is 8–24 hours. Address-directed testing can start as soon as mailbox delivery works.
- Eleven automated tests passed, covering controlled HTTP behavior, HMAC format, error and timeout handling, follow-up context, license filtering, skill file validation and caching. An additional actual protocol handler probe used local message delivery and live GitHub. It verified an acknowledgement for a control frame without a usage ping.
- The standalone live PDF query returned three repositories and two verified skills in 2.359 seconds. The local handler probe recorded 0.2 ms to acknowledge and 2.205 s to send its cold reply. The cached run measured 0.9 ms and 0.043 s respectively. These are individual measurements. Public ASI:One round-trip latency is pending.
- Ingestion configuration is present locally. The HMAC test uses a synthetic key and intercepts HTTP. The event dashboard must show a successful ping from a genuine text turn to confirm production telemetry.
- A second, independent run from the committed project passed all 11 tests and measured 1.935 s cold and 0.051 s cached. The signed mailbox probe returned HTTP 404 before account connection. The committed worker was started locally and logged successful manifest publication and API registration.
- The local machine hosts the worker. An always-on deployment and restart policy have not been verified. No usage, review, peer-driven change or submission is claimed here.

## Peer testing and feedback

1. Publish a working first version and save its live URL in the project dashboard. Verify the agent can reply from a separate ASI:One session.
2. In the app, test two other teams' live projects for at least two minutes each using the provided tester links. Submit a concrete note about an observed outcome and a specific improvement.
3. Have two builders try SkillForge through their tester links. Ask them to run the example, open a skill file and refine the task with a license constraint. Record where the results helped or the workflow broke down.
4. Pick one actual observation, make a targeted change, repeat the same query, and publish the new version. Add the release reference, paraphrased feedback and before/after evidence to the version entry. Put sponsor-specific friction in the private sponsor feedback field.
5. Check the live feedback gate and submit with the tested direct link. Outside-user counts should come from the event dashboard. Peer tests and local smoke tests do not establish outside traction.

Feedback log is empty. For each genuine note record the version, task, observed behavior, change, verification and release reference.

