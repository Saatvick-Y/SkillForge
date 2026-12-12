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
| Direct ASI:One URL | https://asi1.ai/ai/agent1qg66rm5xmwr9emtpqfflz8z96umm25n266kxle39p6gehm0457z92rvup5h |
| Public first version / change from feedback | Fill from the actual release and peer feedback after live testing. |

The event portal's account-specific submission screen was unavailable for independent inspection. Check the live form for additional fields before submitting. Submit opens after the feedback gate. Event close is 20 December 2026 at 13:29 IST. [Builder rules](https://merryshipmas.com/rules)

## Evidence on 12 December 2026

- Fetch's public Almanac API returned the exact address, active status, two protocol digests and the Agentverse mailbox submission endpoint. The worker logged successful publication of AgentChatProtocol. The mailbox endpoint is advertised before the account owner creates a mailbox.
- The worker initially reported a missing mailbox. After the owner's account connection, the signed mailbox probe returned HTTP 200 and confirmed the expected address and active registration. The profile URL is derived from the registered address. The handle and a timed real ASI:One reply remain unverified. The estimated indexing window from the project brief is 8–24 hours.
- Agentverse showed the agent as Active and ASI Available and provided the address-based ASI:One URL above through its Chat with Agent button. The link loaded the SkillForge page while signed out and prompted visitors to sign in to chat. The local worker was reachable at the expected address.
- The first ASI:One reply shared by the owner confirmed live delivery. It included the routing address among the search terms and returned no verified matches. The same worker code returned three repositories and two verified skills for the PDF prompt in a live GitHub probe with local delivery (2.171 seconds of discovery time).
- The demo worker previously ran the release based on `8936e5e` with the routing-address fix. The signed mailbox check returned HTTP 200 after the switch. The release passed 41 tests and two authenticated live GitHub probes of address-prefixed ecommerce prompts returned three repositories and three verified skills each in 3.140 and 2.907 seconds, measured locally.
- The owner received a live ASI:One reply for an RPG world search. It returned three repository links, no verified skills, and the `partial` status, with 2.656 seconds of agent-reported processing time. The worker logged inbound chat on the updated release. Browser round-trip latency and dashboard telemetry remain unverified.
- Eleven automated tests passed, covering controlled HTTP behavior, HMAC format, error and timeout handling, follow-up context, license filtering, skill file validation and caching. An additional actual protocol handler probe used local message delivery and live GitHub. It verified an acknowledgement for a control frame without a usage ping.
- The standalone live PDF query returned three repositories and two verified skills in 2.359 seconds. The local handler probe recorded 0.2 ms to acknowledge and 2.205 s to send its cold reply. The cached run measured 0.9 ms and 0.043 s respectively. These are individual measurements. Public ASI:One round-trip latency is pending.
- Ingestion configuration is present locally. The HMAC test uses a synthetic key and intercepts HTTP. The event dashboard must show a successful ping from a genuine text turn to confirm production telemetry.
- A second, independent run from the committed project passed all 11 tests and measured 1.935 s cold and 0.051 s cached. The signed mailbox probe returned HTTP 404 before account connection. The committed worker was started locally and logged successful manifest publication and API registration.
- A fresh verification after mailbox connection passed all 11 tests in 3.895 seconds. For "Find Python PDF extraction repos and skills for offline use", the real chat handler with live GitHub and local message delivery acknowledged in 0.5 ms and replied in 1.9453 seconds cold; the cached run acknowledged in 0.4 ms and replied in 0.0256 seconds. Both replies completed and passed checks for repository and SKILL.md links. The control frame received only an acknowledgement. Production telemetry was disabled for this probe. A separate signed mailbox check again returned HTTP 200, and exactly one process was listening on the local worker port. These results do not establish a real ASI:One reply or dashboard telemetry.
- The owner confirmed a `READY` reply under the Codex heading in the live ASI:One chat after enabling the private bridge. The bridge also returned a live GitHub discovery result in a local test, and the mailbox probe returned HTTP 200. The ASI:One round-trip duration and a real install from ASI:One remain unverified.
- The local machine hosts the worker. An always-on deployment and restart policy have not been verified. No usage, review, peer-driven change or submission is claimed here.

## Peer testing and feedback

1. Publish a working first version and save its live URL in the project dashboard. Verify the agent can reply from a separate ASI:One session.
2. In the app, test two other teams' live projects for at least two minutes each using the provided tester links. Submit a concrete note about an observed outcome and a specific improvement.
3. Have two builders try SkillForge through their tester links. Ask them to run the example, open a skill file and refine the task with a license constraint. Record where the results helped or the workflow broke down.
4. Pick one actual observation, make a targeted change, repeat the same query, and publish the new version. Add the release reference, paraphrased feedback and before/after evidence to the version entry. Put sponsor-specific friction in the private sponsor feedback field.
5. Check the live feedback gate and submit with the tested direct link. Outside-user counts should come from the event dashboard. Peer tests and local smoke tests do not establish outside traction.

Feedback log is empty. For each genuine note record the version, task, observed behavior, change, verification and release reference.

