# Python component fragmentation

**An experimental open-source framework for distributing Python applications with encrypted business-code fragments and an encrypted dependency description.** Designed for independent developers and small software teams who want to inspect, evaluate and improve this approach.

[Français](README.md) · [Multi-OS architecture](docs/MULTIOS.md) · [Security](SECURITY.md) · [Apache 2.0](LICENSE)

This is source-code protection at rest, with integrity checks and controlled loading. It is **not** a guarantee against a device owner, administrator, debugger or modified runtime. It is not an independently certified security product or a complete commercial licensing system.

## What it does

- Reads a multi-file Python project without importing or executing its business code during analysis/export.
- Reports statically detectable compatibility issues for macOS, Windows and Linux; warnings require approval for each target.
- Creates a separate package for each requested OS and CPU architecture.
- Encrypts compatible code fragments in random groups with independent keys; encrypts the dependency description separately.
- Signs indexes and native manifests; uses the operating system's credential store rather than distributing plaintext AES key files in the strict workflow.
- Compiles the engine with Nuitka on a matching target machine. Business code remains encrypted Python, loaded into memory when needed.
- Checks input/output authorization tokens while Python retains the original conditions and execution decisions. No LLM is involved.

## Platform status

| Target | Validation status |
|---|---|
| macOS ARM64 / Apple Silicon | Real engine/master builds, activation and a Flask demonstration application tested |
| Windows x86-64 / ARM64 | Implementation and mocked API contracts; native validation still needed |
| Linux x86-64 / ARM64 | Implementation and mocked API contracts; native validation still needed |
| macOS Intel | Configurable target; native validation still needed |

Static analysis is not a compatibility certificate. Native builds and application-specific tests are required on every target. Building on macOS does not produce a Windows or Linux executable automatically.

## Quick start

Tested interpreter: **Python 3.15.2**. Commands and detailed guides are currently in French.

```sh
git clone https://github.com/passisto/eclatement-des-composantes.git
cd eclatement-des-composantes
python3.15 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -B -m eclatement --help
.venv/bin/python -B -m eclatement analyser-compatibilite exemples/multios/portable --cible macos --cible windows --cible linux
```

On Windows, create the environment with `py -3.15 -m venv .venv` and use `.venv\Scripts\python.exe` instead of `.venv/bin/python`. Enter multi-line shell examples on one line in PowerShell.

Read [the multi-OS guide](docs/MULTIOS.md) before exporting real code. Output folders must be new. Keep publisher material outside the source project and outside every Git repository. macOS uses Keychain, Windows uses Credential Manager, Linux requires Secret Service/`secret-tool` and a D-Bus session. The strict workflow fails when its credential store is unavailable.

Nuitka belongs in a separate build environment. Native builds explicitly include static external imports referenced only inside encrypted fragments, including standard-library modules such as SQLite and zoneinfo. Dynamic imports and package-specific data still require review and target testing.

## Security boundaries

AES-256-GCM encrypts fragments; Ed25519 signs indexes and native inventories. Activation uses X25519, HKDF, AES-GCM and an Ed25519 signature. Verification requires a trusted external public key. A valid signature is not proof that the application itself is safe.

An authorized process decrypts code into memory. A sufficiently capable local attacker can observe or bypass it. The framework makes no quantified reverse-engineering-resistance claim. It does not provide hardware attestation, a non-exportable hardware key, complete expiring commercial licences or OS distribution signing/notarization.

The strict workflow does not silently retain unsupported business modules in plaintext. Older `extraire` and mixed `transformer` workflows remain available for development, with different confidentiality properties. In particular, the legacy mixed workflow can copy sensitive non-Python files present in its input. Review every output before sharing it.

Not every Python program is supported: dynamic code, introspection, generators, asynchronous code and some concurrency/callback patterns have limits. Compare the source and exported program against the application's own tests. HTML, CSS, SQL and other explicitly selected resources remain readable.

## Tests and publication checks

```sh
.venv/bin/python -B -m unittest discover -s tests -t . -v
.venv/bin/python -B outils/verifier_publication.py
.venv/bin/python -B outils/verifier_publication.py --index
```

The last command checks the actual staged Git contents. The local checker reports file names and categories without revealing detected values; it uses known patterns and does not replace manual review or an independent security audit. See [validation results](docs/VALIDATION.md).

Automated tests and examples use synthetic data and temporary folders. Client projects, real databases, activation material, publisher secrets, raw local reports and virtual environments are excluded from the public repository.

## Reuse and contributions

Licensed under [Apache 2.0](LICENSE); see [NOTICE](NOTICE). Your business application retains its own licence. When redistributing framework code or its runtime, include the required licence and notices alongside the signed application rather than modifying its signed inventory.

The implementation supports Python; the design may inspire independently developed ports for other languages. Native Windows/Linux testing, security review, unsupported Python cases and performance measurements are welcome. Never submit private client code, credentials or personal data. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
