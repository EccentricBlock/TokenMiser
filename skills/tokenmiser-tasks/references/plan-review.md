# Plan review

Part 1 is the checklist a Reviewer applies to a plan. Part 2 is what the main thread does with the verdict.

## Part 1: checklist for the Reviewer

You are commissioned with the plan path, the original objective and the decision IDs. Review read-only against current source, and answer each of these:
- Is every claim grounded in verified source, with exact paths, commands and settings?
- Is any scope, dependency or validation missing, the order wrong, or a cycle present?
- Could a fresh agent finish each task using only its own eight sections (Context, Goal, Constraints, Decisions, Risks, Acceptance Criteria, Open Questions, First Steps)?
- Can every acceptance criterion be tested, and are the risks and questions genuine?
- Does each `Docs:` criterion list every user and agent document that the change touches?
- Does anything contradict a higher source? From highest: owner input in the acting session; source code or live data; the rule files; the decision log; task records (briefs and declarations); plans; memory notes and mail. Owner words relayed in a brief but absent from the decision log rank as task records.
- Would a simpler design still meet every requirement?

A finding is blocking if it is: a wrong or missing path, command, setting, name, dependency, validation, scope boundary or piece of evidence; a design that fails a requirement; a security or data-loss risk; or a task that a fresh agent could not carry out. Everything else is optional.

Report the verdict (`satisfactory-for-scope`, `changes-required` or `incomplete`); the blocking findings, each with its place, evidence, consequence and correction; the optional findings; and any research that is missing. Do not execute the plan or its commands.

## Part 2: main thread

Commission a fresh Reviewer with the plan path, the original objective, the decision IDs and this file's path, `.claude/skills/tokenmiser-tasks/references/plan-review.md`. Do not include your own conclusions about the plan.

Verdicts:
- `changes-required`: save the report unedited under `.tokenmiser/handoff/` and brief the author once more with the plan path and `REVIEW REPORT: <path>`. Create-Plan revises its own plan in place. Build-Plan, with `MODE: normalise`, takes `PLAN` as its own earlier normalised plan and revises it in place, never creating another; for a plan the owner wrote it writes a revised copy and never edits the original, and the brief says which case it is. The author fixes each blocking finding, keeps `status: draft`, reruns `check` and returns `draft-ready`. The plan is then re-reviewed once; then stop and give the owner what is still open.
- `incomplete`: stop and report.
- `satisfactory-for-scope`: set `status: reviewed` and ask the owner to approve the plan. If the owner edits or rejects it, the author revises and the plan is reviewed again.

On approval:
1. Fill `backend`, `project` and `team` in the front matter, confirming each with the owner.
2. Set `status: approved`.
3. Run `python3 .claude/tokenmiser/plan_tool.py check <plan>` (it must exit 0), then `python3 .claude/tokenmiser/plan_tool.py digest <plan>`. The digest covers the body and every front-matter field except `status`, so a changed backend or project invalidates the approval.
4. Log the approval, with the owner's words and the digest. Approving the plan creates nothing: a project that does not exist yet is named in the preview, and the owner's approval of that preview authorises creating it.

Any later change to what the digest covers returns the plan to `draft`.
