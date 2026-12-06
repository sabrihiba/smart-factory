# Contribution Guidelines

## Branch Strategy

- `main`: stable and validated versions.
- `develop`: integration branch.
- `feature/*`: new features.
- `fix/*`: bug fixes.

Direct pushes to `main` should be avoided.

## Responsibilities

- Hiba: coordinator, orchestration, negotiation, shared MLOps and infrastructure.
- Houssam: simulation, datasets, machine learning, supervision agent and shared MLOps.
- Zakaria: optimization, planning agent, resource agent, backend, frontend and observability.

## Commit Convention

Use descriptive commit messages.

Examples:

- `feat: implement coordinator agent`
- `fix: correct invalid sensor values`
- `docs: update architecture documentation`
- `test: add negotiation tests`
- `chore: configure development environment`
- `ci: configure application workflow`

## Pull Requests

Before opening a pull request:

1. Update the feature branch.
2. Run the automated tests.
3. Run Ruff.
4. Document important changes.
5. Request a review from another team member.

## Shared Components

Changes to shared schemas, interfaces, environment configuration and infrastructure must be communicated to the team.

## Security

Never commit API keys, passwords, private keys or `.env` files.

## Integration

Components should be integrated progressively using agreed interfaces and automated tests.