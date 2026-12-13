# Security verification and operating boundaries

| Boundary | Implementation and local evidence | Owner acceptance |
| --- | --- | --- |
| Owner access | Admin shell and API check signed Cloudflare Access JWTs and an owner email allowlist. Tests exercise valid and denied identities, issuer, audience, expiry and signature failures. | Set the real issuer, audience and allowlist. Enforce MFA and an Access policy on the console and API paths. Check the public hostname and direct-origin reachability. |
| User sessions and recovery | Real database tests cover registration, verification, session ownership, password recovery and queued notifications. Browser tests use an isolated outbox. | Verify Gmail delivery and recovery notices with owner-controlled addresses. |
| HTTP and rendering | Mutations require the application request header and same-origin policy. The browser receives a restrictive CSP and private pages use no-store. Template code escapes text inserted into HTML. API validation returns field names and error messages. | Check TLS, edge routing and final security headers on the real domain. |
| Database access | Server-generated query shapes, typed request fields, ownership predicates and transactional quota and payment updates constrain client input. Cross-session private downloads fail. | Verify database authentication, private networking and filesystem ownership in the Linux rehearsal. |
| Files and processing | Generated storage paths are checked against a private root. Upload validation, bounded subprocesses and expiry cleanup have fixture coverage. The production document engine has networking disabled and separate resource limits. | Exercise the Linux isolation and recovery workflow on the deployment image. |
| Provider requests | The inference client restricts the approved NVIDIA endpoint and tests consent, credential protection, throttling, invalid responses and service failures. | Use an owner-provided model and credential to validate quota and provider behavior. |
| Billing | A proof and UTR enter owner review. Tests exercise duplicate handling and explicit bank confirmation. Only the verified owner can approve an order. | Reconcile actual UPI payments through the receiving bank. |
| Source and artifacts | Include only the source tree in version control and Docker contexts. Actions use pinned references and read-only permissions by default. Test reports have limited retention and are uploaded only in private repositories. | Protect environments, tags and main. Set billing and repository access controls. |

## Dependency and secret checks

Owner authorization runs before the admin shell and API request handlers, including body validation. A verified identity is cached only for the lifetime of that request. The route-enumeration test checks that each documented admin API method denies requests without an assertion. Signed fixture tokens exercise the acceptance and rejection cases. Live Cloudflare policy and origin reachability still require an owner-controlled deployment.

The historical Windows OSV scan recorded zero matches for 62 Python runtime packages. On the Atlas branch, GitHub audited Python and npm dependencies, scanned Git history with Gitleaks and scanned the resolved runtime images with Trivy. The [verification report](VERIFICATION.md) records separate results for these checks. An unresolved HIGH or CRITICAL image finding prevents the security gate from passing. Debian currently lists the document engine's libxml2 package in both stable releases as affected by CVE-2026-6653. [Debian security tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653)

Keep provider tokens, SMTP credentials, MongoDB passwords and the application encryption key on the VPS. Preserve the encryption key during recovery. The protected deployment workflow runs directly on the existing VPS runner; restrict its group to approved repositories and workflows as described in [CI/CD](CI-CD.md). A database dump contains private records and must be stored with restricted permissions. The recovery record and associated documents are covered by the [recovery procedure](RECOVERY.md).

These checks exercise application controls with generated fixtures. They provide no independent penetration-test result, browser-wide XSS guarantee or assurance about an owner's edge configuration.
