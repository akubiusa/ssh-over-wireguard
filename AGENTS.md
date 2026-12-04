# AGENTS.md

Guidance for AI coding agents and contributors. `CLAUDE.md` imports this file, and `.github/copilot-instructions.md` adds the review checklist.

## Language

- All deliverables are written in **English**: commit messages, PR/Issue titles and bodies, review comments, code comments, and documentation (`README.md`, `AGENTS.md`, etc.).
- `README-ja.md` is an intentionally kept Japanese translation of `README.md`. Keep it in sync with `README.md`.
- Exceptions (keep as is): quotations, technical identifiers, generated files, and external source text.
- Runtime messages (logs, errors) are English.
- Do not rewrite Git history to change the language of past commits.

## Overview

`book000/ssh-over-wireguard` is a GitHub composite action. It brings up a WireGuard tunnel on the runner (`wg-quick up` on a uniquely named interface, configured from a uniquely named file in `/etc/wireguard`), then runs an SSH command or an SCP transfer over it, and tears everything down in a final `if: always()` step. There is no application source code: all logic is Bash in `runs.steps` of `action.yml`.

## Commands

Run `python -m unittest discover -s tests` for the unit tests (input validation, work-step selection, cleanup, known_hosts handling, input transport, ShellCheck of every `run` script, and a real SSH/SCP run against an unprivileged `sshd` with disposable keys); they require PyYAML, and the last two need `shellcheck` and `sshd` locally or they are skipped. The same command runs in CI (`.github/workflows/ci.yml`) on every pull request and on pushes to `master`, where `REQUIRE_TOOLS=1` turns a missing `shellcheck` or `sshd` into a failure instead of a skip. Verify integration changes by running the action from a GitHub Actions workflow on a Linux runner (the steps use `sudo` and `apt-get`). The CI `integration` job runs the action end to end against a WireGuard peer and `sshd` in a network namespace.

## Structure

- `action.yml`: inputs and the composite steps (validate inputs, install WireGuard, write the WireGuard config to a uniquely named file in `/etc/wireguard`, start VPN, write the SSH key, an action-owned SSH config (used with `ssh -F` / `scp -F`) and `known_hosts`, optional ping, SSH or SCP, cleanup).
- `tests/test_operation_selection.py`: input validation and work-step selection tests.
- `tests/test_forwarding_cleanup.py`: cleanup and IPv4 forwarding restore tests.
- `tests/test_wireguard_config.py`: WireGuard config creation (exclusive, mode 0600, unique name in `/etc/wireguard`) and ownership-aware removal.
- `tests/helpers.py`: loads `action.yml`, runs a step script the way the runner does, and skips or fails (with `REQUIRE_TOOLS=1`) when a required tool is missing.
- `tests/test_action_metadata.py`: metadata checks (no `${{` in `run` scripts, kebab-case inputs, required inputs, step output references, `Cleanup` with `if: always()`).
- `tests/test_shellcheck.py`: ShellCheck of every `run` script.
- `tests/test_known_hosts.py`: port-qualified `known_hosts` entries, strict host key checking in the SSH config, and ownership-aware removal.
- `tests/test_input_transport.py`: inputs reach `ssh` and `scp` as literal arguments.
- `tests/test_ssh_transport.py`: real SSH and SCP against an unprivileged `sshd` on a non-default port.
- `.github/workflows/ci.yml`: runs the tests and the WireGuard `integration` job on pull requests and on pushes to `master`.
- `README.md`: usage, input tables and examples. `README-ja.md`: its Japanese translation.

## Conventions

- Inputs use kebab-case (e.g. `ssh-host-ip`). Every `run` step sets `shell: bash`.
- When you add, change or remove an input in `action.yml`, update the input tables and examples in both `README.md` and `README-ja.md`.
- Keep host key verification: the SSH host key from `ssh-host-key` is written to `known_hosts`; never disable `StrictHostKeyChecking`.
- Keep the `Cleanup` step with `if: always()` so the VPN, the WireGuard config, the SSH private key, the SSH config and the SSH temporary directory are removed even on failure.
- Never touch `~/.ssh/config`, and never use a fixed interface name such as `wg0`: the action must not overwrite or delete state it did not create.
- The only file the action may create in `/etc/wireguard/` is its own `wgsow<hex>.conf` (the runner's AppArmor profiles only let `wg` and `wg-quick` read configuration there).
- Create that file exclusively (`set -C`, mode 0600) so an existing file is never overwritten, and never read, modify or delete any other file in `/etc/wireguard/`.
- Record its path in the `wg-config` step output only after creation succeeded.
- `Cleanup` removes only a path of exactly the shape `$WG_CONFIG_DIR/wgsow` + 8 lowercase hex + `.conf` (with `WG_CONFIG_DIR` set to `/etc/wireguard` in the step `env:`), and runs `wg-quick down` only if this invocation brought the interface up (`wg-started`).
- `Cleanup` removes only paths recorded in this invocation's step outputs.
- Create the SSH private key with `umask 077` inside a `mktemp -d` directory; never write it to a fixed path such as `/tmp/id_rsa`.
- Failing to install the full `wireguard` package and continuing with `wireguard-tools` only is intentional (container-like runners).
- Never put keys in the repository or print them to logs; callers pass them through GitHub Secrets.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/); branches follow [Conventional Branch](https://conventional-branch.github.io) short form (`feat/...`, `fix/...`).
- Do not commit to Renovate PRs.
