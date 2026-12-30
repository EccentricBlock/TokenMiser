# Documentation map

Start with the smallest relevant document. Runtime templates and management references are independent of this navigation; do not preload this directory.

| Purpose | Documents |
|---|---|
| Install/upgrade/manage | [User guide](user-guide.md), [operator setup](operator-setup.md), [chat management](management.md), [troubleshooting](troubleshooting.md) |
| Role selection/verification | [Routing](specialist-routing.md), [Investigator](investigator.md), [Engineer](engineering.md), [advanced Engineer](engineer-advanced.md), [Diagnostics](diagnostics.md), [advanced Diagnostics](diagnostics-advanced.md), [Reviewer](reviewer.md), [advanced Reviewer](reviewer-advanced.md), [Documentarian](documentarian.md), [Task-Clerk](task-clerk.md), [shell profiles](readonly-shell.md) |
| Planning roles (`tasks` group) | [Coordinator](coordinator.md), [Create-Plan](create-plan.md), [Build-Plan](build-plan.md) |
| Planning and task workflow | [Task workflow](task-workflow.md), [Task-Clerk](task-clerk.md), [security model planning section](security-model.md#planning-and-task-agents) |
| Retrieval/evidence | [Large documents](document-investigation.md), [corpus planner](corpus-planner.md), [evidence verification](evidence-verification.md), [source example](example-output.md), [KB example](kb-example-output.md), [MCP integration](codebase-memory-mcp.md), [extensions](extensions.md) |
| CBM | [Architecture](cbm-architecture.md), [installation](cbm-installation.md), [harness integration](cbm-harness-integration.md), [projects](cbm-project-management.md), [operations](cbm-operations.md), [security](cbm-security.md), [compatibility](cbm-compatibility.md), [validation](cbm-validation.md) |
| Managed knowledge | [Architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [curation](knowledge-review-and-curation.md), [schemas](knowledge-schema.md), [security](knowledge-security.md), [upstream](knowledge-upstream.md), [validation](knowledge-validation.md) |
| Recording and evaluation | [Recorder](recorder.md), [observability](observability.md), [observability acceptance](observability-acceptance.md), [evaluation](evaluation.md), [Task Clerk validation](task-clerk-validation.md), [offline bridge](../evals/README.md) |
| Maintenance/security | [Agent entry point](../agent-start-here.md), [maintenance](maintenance.md), [security model](security-model.md), [incidents](agent-diagnostics.md), [runtime acceptance](runtime-validation.md), [limitations](limitations.md) |
| Historical requirements/provenance (not routine reading) | [Design contracts](specifications/README.md), [knowledge traceability](knowledge-traceability.md), [vendored OKF provenance](../vendor/okf/PROVENANCE.md), [changelog](../CHANGELOG.md) |

The operator CLI and current source take precedence for descriptions of implemented behaviour. Original requirements retain their normative status unless explicitly superseded; unresolved requirements are not converted into implemented claims. Runtime role instructions remain self-contained.

For retrieval changes see [optional retrieval recipes](../references/retrieval.md) and [offline evaluation](evaluation.md).

- [Capability validation](capability-validation.md): effective tooling, MCP, skills, known-positive fixtures and live probes.

- [Experimental runtime harness and release identity](evaluation-harness.md): implemented subset, safety boundary and commands. See also [evaluation security](evaluation-security.md).

- [Experimental runtime-harness management](runtime-harness-management.md): passive inventory, CBM reconciliation, native installer preview and routing observation.
