# openclaw-ephemeral

Environment-driven Python runtime for OpenClaw. It rebuilds the complete
`openclaw.json` from the current process environment without reading or merging
an older JSON file.

The repository is centered on the executable `openclaw-ephemeral.py`, the
`openclaw_ephemeral` package, and their tests. Container packaging is optional
and isolated below `container/`.

Ephemeral does not download, patch, build, or replace OpenClaw's `dist`
directory. Fedora's 2026.11.1 cascade inherits standard OpenClaw from Core-pre;
Core adds Ephemeral and the Brave, Codex, MAI and Speaches plugins. Older
Deterministic installations remain supported as optional runtime inputs.

Models come from OpenClaw's discovered catalog and explicit provider/model
configuration. Discovery checks the installed local model catalog even without API keys.
When both deterministic routes are discovered, the existing NOTE
default applies; when only `dummy/dummy` is discovered it is the fallback.
Without those routes, Ephemeral leaves the primary model to OpenClaw unless
`OPENCLAW_MODEL` or a custom-provider default selects one. An explicit
`OPENCLAW_NOTE_FULL_MODE` / `NOTE_FULL_MODE` request still takes precedence.

## Python runtime

```text
openclaw-ephemeral.py configure
openclaw-ephemeral.py run
openclaw-ephemeral.py restart
openclaw-ephemeral.py schedule
openclaw-ephemeral.py cron
openclaw-ephemeral.py init-webhooks
openclaw-ephemeral.py webhook --webhook WEBHOOK_URL
```

- `configure` writes a fresh configuration and applies the trusted runtime
  policy. OpenClaw's synchronized exec-policy preset updates both the config
  and its canonical approval store in one command.
- `run` configures OpenClaw, executes the lifecycle hooks, and starts the
  gateway.
- `restart` configures OpenClaw and requests a gateway restart.
- `schedule` reconciles the runtime-owned OpenClaw cron jobs and then runs the
  selected one-time init hooks.
- `cron` reconciles recurring jobs. `init-webhooks` dispatches the selected startup hooks.
- `webhook` posts to one configured HTTP URL; the cron command contains only its environment variable name.

Every configuration rebuild scans available `openclaw.plugin.json` manifests
under the conventional `/opt/safrano9999`, global state-extension, and
workspace-extension roots. Additional roots can be supplied through the
path-list/CSV variable `OPENCLAW_PLUGIN_ROOTS`; the established single-root
`OPENCLAW_PLUGINS_DIR` is also honored. Missing roots and an image with no
contributed plugins are valid. Discovered plugins are enabled through explicit
load paths and entries; duplicate plugin ids keep the first root in discovery
order. This final-image scan also sees plugins contributed by the topmost image
layer.

On OpenClaw 2026.9.2 and later, managed npm/ClawHub plugin paths are also read from the
SQLite installed-plugin ledger. Only its recorded package roots are scanned;
unrelated `node_modules` trees are not searched. The ledger is not copied into
`openclaw.json`. Native provider discovery carries the discovered
provider plugin paths into its isolated temporary configuration.

Images may supply public install records in
`/usr/local/share/openclaw/image-plugin-installs.json`. Before discovery,
configuration reconciles those records with an older persistent ledger when the
installed package version matches the image. Installations at other paths,
custom plugin records, and unrelated persistent state are preserved. This
prevents an image upgrade from retaining obsolete Codex plugin metadata.
For an empty volume, a native linked install of an existing image plugin initializes
the database and client credential store before public image records are restored.
This bootstrap does not download or copy plugin code. Codex
keeps its native installation origin.

Persist `state/` and `client/` together, alongside agent and workspace data.
Do not persist `openclaw.json`: it is generated from ENV at every start.
Images must not ship generated instance databases or client identities. Existing
mismatched credentials are not deleted or rebound automatically; restore their
matched data backup before starting the instance.

Generated configurations use keyed `agents.entries`, an explicitly unrestricted
`agents.defaults.modelPolicy.allow: []`, and `tools.exec.mode=full`. All generated
agents inherit that model policy; per-model preferences do not limit access.
The model metadata catalog and selected primary remain available, including
bare model names resolved through configured provider catalogs. Multi-agent
configurations retain `main` as the owner of system work and Talk, with the
existing Telegram account routes and a `main` fallback. Session stores remain
scoped to their agents.

`OPENCLAW_CODEX_CLOUD_APPS` defaults to `1`. Set it to `0` or `false` to
disable connected ChatGPT apps in the Codex runtime. This sets both OpenClaw's
native Codex app policy and the app-server's `features.apps` flag. OAuth model
access and explicitly configured MCP servers remain available. The setting is
applied to every agent when configuration is rebuilt; restart the gateway to
replace existing app-server processes.

Every configuration rebuild sets `browser.noSandbox=true` so Chromium can run
as root inside the container.

Each Telegram account can set `OPENCLAW_TELEGRAM_HEARTBEAT_MINUTES` (and
`_02`, `_03`, etc. for repeated accounts). The setup preset and runtime default
are `0`, which disables scheduled heartbeats using OpenClaw's `every: "0m"`.
Set a positive whole number of minutes, such as `360` for six hours, to enable
that agent's heartbeat. An omitted or blank value also disables it. The main
agent remains disabled when it has no configured Telegram account. This
replaces the previous fixed six-hour interval; set `360` explicitly to retain
that interval when regenerating an existing configuration.

Images using OpenClaw's automation-based heartbeat schema set
`OPENCLAW_HEARTBEAT_AUTOMATIONS=1`. The generator omits the retired per-agent
heartbeat key. Operators with active legacy intervals should migrate their
existing configuration with OpenClaw Doctor, verify the resulting automation
jobs and then clear the legacy interval variables. Disabled intervals require
no job provisioning.

On Podman, `OPENCLAW_EPHEMERAL_RECOVER_LOCK` defaults to `1`. To enable
supervisor-assisted recovery on a rootless Quadlet, install
[`quadlet/gateway-owner.py`](quadlet/gateway-owner.py) as
`~/.local/libexec/openclaw-gateway-owner` (executable) and install
[`quadlet/gateway-owner.conf.example`](quadlet/gateway-owner.conf.example) as
`~/.config/containers/systemd/<name>.container.d/gateway-owner.conf`. The
example uses the service basename as the container name. Adjust the helper's
container argument if the names differ. Use Podman's default unique hostname
and a dedicated local state volume per instance. Reload the user systemd manager
after installing the drop-in.

At startup the host records the container ID, hostname, and PID namespace. On
replacement it verifies Podman removed that exact container before issuing a
read-only receipt. Before configuration, Ephemeral matches every reported Gateway
lock holder to a receipt and confirms the fingerprint from the same inspection.
A changed lock, an unknown owner, or an unsupported inspection response requires
manual inspection. A lock left before the helper first recorded its owner also
requires manual recovery. Set the variable to `0` to leave recovery to the
operator. Without a supervisor mount, native OpenClaw lock handling applies.

Existing state must complete OpenClaw's explicit Doctor migrations before
startup. In particular, retired `exec-approvals.json` blocks approval commands
until `openclaw doctor --fix` imports or reconciles it with SQLite. This runtime
does not run Doctor automatically. The trusted policy command continues to
update OpenClaw's canonical approval store; inspect its effective behavior with
`openclaw exec-policy show --json`.

With a separate persistent `OPENCLAW_STATE_DIR`, image-owned npm plugins stay
in the image. Bootstrap links the state's `npm` root to that image tree and
reconciles only the matching image install records to the active path. This
keeps OpenClaw's registry ownership checks and image-version updates consistent.
An existing operator-owned npm tree or a link to another installation is never
replaced. Keep `OPENCLAW_CONFIG_PATH` on the ephemeral generated configuration.

Only `run` scans runtime hooks:

```text
/usr/local/share/openclaw-ephemeral/runtime.d/pre-config.d   before configure
/usr/local/share/openclaw-ephemeral/runtime.d/post-config.d  after configure and trusted policy
/usr/local/share/openclaw-ephemeral/runtime.d/pre-gateway.d  immediately before gateway exec
```

Entries run in lexical filename order. Names must match
`[A-Za-z0-9][A-Za-z0-9._-]*`. Symlinks and non-regular entries abort startup,
non-executable regular files are ignored, and an unsuccessful hook prevents all
later phases and gateway execution.

## Environment contract

`OPENCLAW_GATEWAY_RELOAD_MODE` sets the Gateway's `gateway.reload.mode`.
The default is `off`. Set `hybrid` to enable OpenClaw's automatic configuration reload.
Explicit model discovery works in both modes. An importer can write provider-specific
capabilities to the generated descriptor's `catalogMetadataPath`. The plugin applies
them only to models returned by authenticated discovery at the matching endpoint.

Recognized model variables include:

```text
OPENCLAW_MODEL
OPENCLAW_MODEL_FAST_MODE
OPENCLAW_MODEL_THINKING
OPENCLAW_OPENAI_V1_DEFAULT_LLM
OPENAI_V1_PROVIDER
OPENAI_V1_URL
OPENAI_V1_PORT
OPENAI_V1_KEY
OPENAI_V1_API_KEY_ALIAS
OPENAI_V1_STREAM
OPENAI_V1_DISCOVERY_HEADERS
OPENAI_V1_MODELS
```

`configure` registers injected OpenAI-compatible providers through the generated
`ephemeral-openai-v1` plugin. Each provider keeps its own normalized base URL
and environment SecretRef. The plugin uses OpenClaw's public native catalog SDK
to query `models` relative to that URL; there are no model-name seeds for these
providers. Primary/fallback preferences are retained as selections, without
inventing catalog rows. Native chat-model projection, caching and strict failure
outcomes remain OpenClaw's responsibility. Extra discovery headers are read
from their group's environment variable at request time, never stored in the
plugin descriptor. Authorization cannot be overridden through extra headers.

Every injected provider uses the same native discovery path, regardless of its
name. Private-network access is restricted to that provider's configured host.
Other consumers of the Python discovery helper retain eager discovery by default.
Each injected provider has a `provider/*` discovery reference in the agent
defaults so the batch includes it even when it is not the selected primary.
These references contain no model-name seeds; `modelPolicy.allow: []` keeps
model access unrestricted for every agent.

The `openclaw-ephemeral-schedule.service` reconciles cron jobs. A separate
`openclaw-ephemeral-init-webhooks.service` dispatches startup hooks after gateway readiness. The former `ExecStartPre` refresh is commented
out: it was a workaround for an older OpenClaw bug. Normal catalog handling is
owned by OpenClaw; provider discovery failures no longer block this service.

The retained `openclaw-openai-refresh.py` helper is manual-only. On OpenClaw
**2026.11.3**, it enumerates `agents.list` and calls
the native `models.list` Gateway method with `refresh: true` and
`view: "provider-config"` for each agent. This reads provider discovery outcomes
instead of the selected account/runtime's projected catalog.
It rejects failed provider discovery. This avoids
loading the internal host publisher from a plugin capture, where worker assets
and SDK dependencies can be missing. Refreshes run sequentially; provider
acquisitions are not guaranteed to be shared across agents.

On **2026.9.4**, the helper retains the `ephemeral.models.refresh` method.
That method uses OpenClaw's native batch lifecycle to publish catalogs for every
configured agent and notify existing chat sessions. During that batch, injected
provider acquisitions are shared only for identical provider, URL, credential,
profile and header inputs. The batch cache is released on success or failure.
The old once-per-boot marker is no longer used, so the helper can also be invoked
for later updates without dispatching webhooks.

The legacy batch lifecycle entry point is internal to OpenClaw. The helper
accepts only **2026.9.4** and **2026.11.3**; this integration must be reviewed
when upgrading OpenClaw. The bridge does not modify the installed OpenClaw files.
`OPENAI_V1_MODELS` seeds apply only to that eager path. The generated plugin lives
under `OPENCLAW_STATE_DIR/generated-plugins/ephemeral-openai-v1` (or the normal
state-directory fallback), is registered with explicit load paths, and contains
only code, endpoints and environment variable names. It is regenerated from the
current groups. Discovery does not require `openclaw onboard`.

Numbered OpenAI-v1 groups use `_2`, `_3`, and subsequent suffixes. Native
OpenClaw providers continue to use their established `*_API_KEY` variables.
The optional `OPENCLAW_MODEL_FAST_MODE` and `OPENCLAW_MODEL_THINKING` settings
apply only to the selected default model through its `params.fastMode` and
`params.thinking`. Their setup presets are `off` and `high`; unset or blank
values leave the corresponding parameter absent. Other models keep their own
defaults, and explicit session settings retain OpenClaw's normal precedence.
`OPENAI_V1_DISCOVERY_HEADERS` is an optional JSON object for endpoint-specific
catalog headers; it cannot replace the generated bearer authorization.
`OPENAI_V1_MODELS` accepts a JSON array or comma-separated model ids and is
merged with discovery results, or used as a fallback when `/models` is not
available. Neither option depends on a provider name.

### Memory embeddings

Optional `OPENCLAW_EMBEDDING_NAME`, `OPENCLAW_EMBEDDING_URL`,
`OPENCLAW_EMBEDDING_MODEL`, and `OPENCLAW_EMBEDDING_BEARER` groups configure
memory embeddings independently of chat providers. Repeated groups use `_2`,
`_3`, up to `_50`. A blank URL disables a group; an enabled group requires a
unique provider name and an explicit model. The URL is the API base including
`/v1` when required. The bearer is an optional token without the `Bearer` prefix.

```text
OPENCLAW_EMBEDDING_NAME=nous-embeddings
OPENCLAW_EMBEDDING_URL=https://inference-api.nousresearch.com/v1
OPENCLAW_EMBEDDING_MODEL=openai/text-embedding-3-small
OPENCLAW_EMBEDDING_BEARER=your-token
```

Every configuration rebuild emits one explicit model per embedding provider
and selects the first URL-enabled group for global `memory.search`. Tokens
remain environment SecretRefs. These endpoints are never queried for a chat
model catalog, and their models are excluded from the generated chat allowlist
and default-model selection. Names must differ from configured chat providers.
No additional embedding init hook is needed in images containing this support.

### Gateway and channels

`OPENCLAW_ALLOWED_HOSTNAMES` is the shared list of trusted DNS names and IP
addresses for OpenClaw network access: web_fetch, HTTP/SSE MCP, browser network
checks, and provider/tool requests that use OpenClaw's shared SSRF guard. Entries
are comma-separated, normalized, and deduplicated. URLs, ports, paths, and
wildcards are rejected. Each entry permits private and link-local access on all
ports of that exact hostname; it does not permit other redirect destinations.
Public destinations remain available under their existing policies. Separate
service blocklists and restrictive host policies still apply.

For example, inject `OPENCLAW_ALLOWED_HOSTNAMES=host.containers.internal,169.254.1.2`
for a deployment using that host alias. No deployment hostname or IP is built
into the runtime. Browser and web_fetch configuration receive the same list.
During `configure`, Ephemeral also installs a small compatibility adapter at the
shared hostname/DNS/dispatcher checks so native MCP and other guarded transports
honor it on OpenClaw 2026.11.10. The adapter reads the process environment and
applies exceptions separately to each requested hostname, including redirects.
An unsupported upstream guard layout stops configuration with an explicit error
instead of silently ignoring the list. Restart the gateway after changing it.

Unset or blank adds no exceptions; existing upstream and service-specific policies
remain in effect. The former `OPENCLAW_WEB_FETCH_ALLOWED_HOSTNAMES` is accepted as
a migration fallback only when the new variable is absent. An explicitly blank
new variable takes precedence. Rename existing deployment assignments to the new
name. This controls OpenClaw network checks, not firewall rules, DNS mappings,
or independent programs launched through shell tools.

Gateway and Telegram configuration use `OPENCLAW_GATEWAY_*` and
`OPENCLAW_TELEGRAMTOKEN`. `OPENCLAW_CONTROL_UI_ALLOWED_ORIGINS` supplies the
fixed base for `gateway.controlUi.allowedOrigins`; it accepts comma-separated
exact HTTP(S) origins without paths or wildcards. For example:

```text
OPENCLAW_CONTROL_UI_ALLOWED_ORIGINS=http://127.0.0.1:18789,http://localhost:18789,http://127.0.0.1:20789
```

The example configuration is the sole source of that fixed preset; the runtime
does not carry a second hard-coded list. The example also presets
`OPENCLAW_CONTROL_UI_ALLOWED_ORIGINS_AUTO=1`. At `1`, the runtime appends a
missing Cloudflare origin derived from `CITADEL_CLOUDFLARE_DOMAIN` when
Cloudflare is enabled, plus current Tailscale DNS/IP origins for the internal
and published gateway ports. At `0`, the CSV list remains exact.
Unavailable or invalid automatic sources are silently skipped.

OpenClaw 2026.9.2 removed the Control UI device-auth bypass settings. Browser
clients use normal device pairing; the generated allowed origins still control
which origins may connect. Open the Control UI and approve its pairing request
through OpenClaw.
The gateway token remains supported through `OPENCLAW_GATEWAY_TOKEN`.

`OPENCLAW_TRUSTED_PROXIES` supplies `gateway.trustedProxies` as comma-separated
proxy IP addresses or CIDRs, not URLs or browser origins. For Tailscale Serve
forwarding locally to the gateway, `config.conf_example` presets:

```text
OPENCLAW_TRUSTED_PROXIES=127.0.0.1,::1
```

The generator normalizes and deduplicates entries. An unset or blank variable
omits `trustedProxies`; there is no hard-coded runtime default. Specify only
the actual proxy peers, which must overwrite or safely rebuild forwarded
client headers. This setting does not enable trusted-proxy authentication or
replace the gateway token and browser device pairing.

`OPENCLAW_ALLOW_REAL_IP_FALLBACK=1` additionally enables
`gateway.allowRealIpFallback`. It is omitted by default and when set to `0`.
Enable it only when a trusted proxy overwrites `X-Real-IP` with its observed
client address, for example Caddy's `header_up X-Real-IP {remote_host}`, and the
forwarded client chain cannot identify the client. Behind NAT, this may identify
the NAT peer rather than the original visitor. Gateway authentication remains
unchanged.

For older images, copy `init/OPENCLAW/10-real-ip.py` into the container's mounted
`init/OPENCLAW/` directory. Its init runner must run after `openclaw-config.service`
and before `openclaw.service`, with the same injected environment. The standalone
patch preserves other settings; unset skips it, and explicit `0` removes the fallback.

`OPENCLAW_MCP_TIMEOUT_SECONDS` sets the request timeout for all configured
OpenClaw MCP servers, including tool discovery. It defaults to 10 seconds when
unset or blank and is written as `requestTimeoutMs` in milliseconds. Set it to
`30` to allow up to 30 seconds; successful requests return immediately.

Optional HTTP MCP servers use repeatable groups:

```text
MCP_SERVER_NAME=
MCP_SERVER_URL=
MCP_SERVER_BEARER=
MCP_SERVER_ALLOW_PRIVATE=0
OPENCLAW_ALLOW=*
HERMES_ALLOW=*
OPENCODE_ALLOW=*

MCP_SERVER_NAME_02=
MCP_SERVER_URL_02=
MCP_SERVER_BEARER_02=
MCP_SERVER_ALLOW_PRIVATE_02=0
OPENCLAW_ALLOW_02=main,goldesel
HERMES_ALLOW_02=none
OPENCODE_ALLOW_02=none
```

The first group has no `_01` suffix; later groups use `_02`, `_03`, and so on.
Only the URL activates a group. The name and bearer are optional, with a
missing name derived from the URL hostname. Servers advertise parallel tool calls
and use Codex approval mode `approve`. Optional `OPENCLAW_ALLOW[_NN]` contains CSV
OpenClaw agent ids. The generated per-agent tool policies hide this server's
tools from other agents, independently of the selected model or provider.
The same selection is also written to `codex.agents` for Codex-backed sessions.
Blank, omitted, or `*` makes the server available to every OpenClaw agent;
`none` omits it entirely. Explicit ids are trimmed, lowercased, and deduplicated.
These tool policies do not prevent the shared runtime from discovering servers.
`HERMES_ALLOW` and `OPENCODE_ALLOW` select profiles/agents in their respective
ephemeral configurators. All three selectors belong to the same repeated MCP
group. Rename existing `MCP_ALLOW[_NN]` assignments to `OPENCLAW_ALLOW[_NN]`
before rerunning `config.sh`. Existing deployments retain `MCP_ALLOW` as a
read fallback until migration; an explicitly supplied `OPENCLAW_ALLOW` wins.
Bearers are stored as environment placeholders such as
`Bearer ${MCP_SERVER_BEARER_02}`, never as resolved tokens.
Set the matching `MCP_SERVER_ALLOW_PRIVATE[_NN]` to `1` only for a trusted MCP
endpoint on loopback, a private network, or a link-local host alias.
Use the shared `OPENCLAW_ALLOWED_HOSTNAMES` list for current runtimes, including
link-local endpoints. Ephemeral preserves this per-server `allowPrivateNetwork` option for older
patched runtimes. Standard OpenClaw 2026.11.1 already trusts the exact origin
of an explicitly configured MCP URL, including private addresses. It does not
need the Deterministic patch, and `0` is not a private-network deny rule on
that release. Redirects to other private origins are still checked separately.
The integration job exercises discovery and a tool call against a loopback
MCP server with the actual installed OpenClaw runtime.

Secret values are represented through environment references in the generated
configuration. The runtime does not serialize resolved credentials into its
status output.

Generic webhook scheduling uses four optional fields per repeatable group:

```dotenv
WEBHOOK_URL=http://127.0.0.1:18789/plugins/welcome
WEBHOOK_BEARER=
WEBHOOK_TIMES=07:10,13:10,19:10
WEBHOOK_INIT=false
```

The existing `new`/`skip` setup repeats the fields with `_02`, `_03`, etc.
An empty URL disables the group. An empty bearer sends no Authorization header.
An empty time CSV means daily `00:00`. Times use `Europe/Vienna`, including
CET/CEST transitions; the previous `CET HH:MM` spelling remains accepted.
Each webhook/time has its own native OpenClaw command cron job, without an LLM
turn. Secrets are read from the environment when the command runs, not stored
in the cron payload. OpenClaw manages simultaneous scheduled jobs.

After the gateway starts, the startup webhook service fires the `WEBHOOK_INIT=true`
hooks in numeric group order, awaiting each response before the next. It continues
with the remaining hooks after a failure and reports the error. The cron service
runs independently. Restarting it reconciles schedules without dispatching startup
notifications. `OPENCLAW_CRON_CLI_TIMEOUT_SECONDS` sets the timeout for each cron
CLI call in seconds and defaults to 120.
The former repository-wide Fullrun jobs are removed during reconciliation.
Individual, unrelated cron jobs remain untouched.

Requests are generic HTTP POSTs with a 300-second timeout. Plain response text
is printed and sent to the configured main Telegram target. Module hooks already
send their own reports: JSON envelopes containing `delivered` are treated as
acknowledgements, avoiding duplicate messages. No module URLs are built in.

## Tests

The pairing-bridge test uses Node.js 24, matching the OpenClaw runtime.

```bash
python3 -m unittest discover -s tests -v
```

## Optional container image

[![GHCR](https://img.shields.io/badge/GHCR-openclaw--ephemeral-0ea5e9)](https://github.com/users/safrano9999/packages/container/package/openclaw-ephemeral)
[![Image tags](https://img.shields.io/badge/image-tags-2563eb)](https://github.com/users/safrano9999/packages/container/package/openclaw-ephemeral)
[![Deterministic source](https://img.shields.io/badge/source-openclaw--deterministic--latest-111827)](https://github.com/safrano9999/openclaw-deterministic-latest)
[![Release overview](https://img.shields.io/badge/release-overview-7c3aed)](RELEASE.md)

The image definition and its build/runtime helpers live in `container/`. The
repository root remains the build context so the Containerfile can copy the
unchanged Python package and launcher.

The optional image target is
[`ghcr.io/safrano9999/openclaw-ephemeral`](https://github.com/users/safrano9999/packages/container/package/openclaw-ephemeral).
This migration does not build or publish it. Its pinned components are:

- `ghcr.io/openclaw/openclaw:2026.9.2`
- [NOTE release ZIP `2026.7.36`](https://github.com/safrano9999/NOTE/releases/tag/2026.7.36)
- this repository's environment-driven Python runtime

The NOTE archive is downloaded from its pinned release and verified by SHA-256.
Deterministic is not embedded by this image recipe. To use the deterministic
routes, compose the matching Deterministic archive into the OpenClaw base
before adding Ephemeral, as the Fedora Core recipe does. Otherwise configure a
native or OpenAI-v1 compatible model. No Deterministic release pin or installer
is maintained in this repository.

The container runs as `root`, matching the existing Safrano and Fedora
OpenClaw images.

## Historical image proof

The preserved recording compares an unavailable normal model with the
`dummy/dummy` route. Click either screenshot to open the corresponding MP4.

<table>
  <thead>
    <tr>
      <th width="50%">Unavailable model</th>
      <th width="50%">Deterministic reply</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>
        <a href="https://github.com/safrano9999/openclaw-deterministic/releases/download/2026.7.1-deterministic.1/deterministic-before.mp4">
          <img src="https://github.com/safrano9999/openclaw-deterministic/releases/download/2026.7.1-deterministic.1/deterministic-before.png" alt="Telegram before the deterministic patch">
        </a>
      </td>
      <td>
        <a href="https://github.com/safrano9999/openclaw-deterministic/releases/download/2026.7.1-deterministic.1/deterministic-after.mp4">
          <img src="https://github.com/safrano9999/openclaw-deterministic/releases/download/2026.7.1-deterministic.1/deterministic-after.png" alt="Telegram using the deterministic route">
        </a>
      </td>
    </tr>
  </tbody>
</table>

The recordings predate the `2026.7.1` port and demonstrate the routing concept,
not byte-exact current reply text. With `dummy/note`, NOTE can claim and store
an ordinary non-command message without an LLM request and return it through
`/note show`.

![NOTE full mode in Telegram](https://raw.githubusercontent.com/safrano9999/NOTE/2026.7.36/docs/full-mode.jpg)

The NOTE screenshot was captured on OpenClaw `2026.6.11` and illustrates the
workflow rather than the current pinned build.

## Pull the optional image after publication

```bash
docker pull ghcr.io/safrano9999/openclaw-ephemeral:latest
```

```bash
podman pull ghcr.io/safrano9999/openclaw-ephemeral:latest
```
# Voice presets

`env.example` exposes the five `SPEACHES_*` and five `MAI_TRANSCRIBE_*`
settings using the usual `config.sh` presets. `SPEACHES_BASE_URL` is the
speech server's API base (including `/v1`), not the OpenClaw gateway; it has
no image-specific hostname or port default. The gateway keeps its separate
`OPENCLAW_GATEWAY_PORT` setting.

Only installed plugins with matching schema fields receive these settings.
The MAI bearer stays an environment reference in generated JSON. Existing
Voice init hooks and their provider selection remain separate and unchanged.

### Externally managed generated configuration

Set `OPENCLAW_CONFIG_READONLY=1` to keep OpenClaw from replacing the generated
`openclaw.json` with an older backup when its size or content changes. The Gateway
also refuses runtime config writes in this mode; edit the deployment environment
and regenerate instead. Use `0` to retain OpenClaw's ordinary writable behavior.

The standalone `run` command grants its configure/policy/init phases a writable
child environment and restores the requested flag for the Gateway process.
The systemd `openclaw-config.service` (including Bridge `ExecStartPost`) and the
Fedora init-hooks drop-in explicitly use `OPENCLAW_CONFIG_READONLY=0`.
`openclaw.service` inherits the requested flag from the container. Keep these
service overrides when integrating the runtime; setting the flag globally without
writer overrides would block plugin initialization through `openclaw config set`.
The JSON stays ephemeral; persistent state and session mounts are unchanged.
