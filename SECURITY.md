# Security and privacy

This utility tests compatibility. It is **not a sandbox, a security scanner or a certification**.

## Trust boundaries

* `doctor` reads a configuration file. A command or URL in that file is data, not permission to execute or connect.
* `compare` works on saved reports. When reviewing someone's contribution, prefer static files and local inert fixtures.
* `probe` launches the exact local program you supply. A server can execute code during startup, before it advertises a single tool. The explicit trust flag is an acknowledgement, not isolation. Use a pinned, already-installed program you have reviewed. Do not use somebody else's command line or run a server from an unreviewed pull request on a privileged runner.
* Selected environment variables can be forwarded; pass names only for a known purpose. Removing most environment variables is not the same as denying filesystem or network access. Use a disposable unprivileged environment with no credentials, sensitive mounts or outbound access when needed.
* Reports can contain implementation details, tool/property names and schema literals. Review output before sharing or committing it. Do not share real config files, access tokens, customer data or raw session logs.

## CI

Use read-only repository permissions and avoid secret-bearing or privileged workflows for unreviewed changes. Test only repository-owned fixture code under the same code-review rules as the build. Pin released tools and GitHub actions by immutable revision. A successful probe says nothing about whether the server's exposed tools are safe to call.

## Report a problem

If private vulnerability reporting is available, use the repository's **Security → Report a vulnerability** control. If it is not available, request a private reporting channel from a maintainer without posting sensitive details publicly. Include the release or commit, platform and the smallest sanitized fixture that reproduces the unexpected behavior. For protocol semantics or an upstream client's behavior, use that upstream project's reporting policy instead.
