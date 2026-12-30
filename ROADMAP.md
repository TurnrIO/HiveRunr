# Roadmap

What comes next for HiveRunr, most important first. Work happens from the top of **Now** downwards; every item becomes one or more pull requests. The order may change when something urgent turns up.

What is already finished is in the [changelog](CHANGELOG.md).

## The goal

HiveRunr should be a tool you can install in ten minutes and then trust: a flow that says *succeeded* did what it should, a flow that did not says so and why, and every page explains itself.

## Now: results you can trust

| | What | Why |
|---|---|---|
| 1 | **Release 0.4.0**, with an up-to-date changelog | Version 0.3.1 is far behind what is in `main`, so installs cannot tell what they run |
| 2 | **A step that fails counts as failed** | Several steps (Slack among them) report an error in their output, but the run still shows *succeeded* and no alert is sent |
| 3 | **Loops run exactly once per item** | The steps inside a loop run one extra time after the last item, and only the first two of them run for each item |
| 4 | **Mistakes in a flow are reported** | An invalid condition silently takes the "false" path, and a placeholder that cannot be filled in is sent as literal text |
| 5 | **Imported flows start switched off** | Importing a flow with a schedule starts that schedule at once |
| 6 | **A switched-off step stays off** | A Cron step that is disabled in the canvas still starts its flow |

## Next: a more complete product

| | What | Why |
|---|---|---|
| 7 | **First steps for a new install** | A short checklist on the Dashboard: set up email, add a credential, run an example, build a flow |
| 8 | **Help inside the step editor** | Help texts exist for most steps, but the editor does not show them |
| 9 | **Execution timeline** | After a run, show under each step how long it took compared to the others |
| 10 | **Sign-up that works, or none** | `ALLOW_SIGNUP` can be set, but new users still cannot sign up |
| 11 | **Workspaces that are finished** | Plan limits are shown but not applied, and the first owner is missing from the member list |
| 12 | **One kind of Python script** | "Python workflows" and "Scripts" do nearly the same and are managed in different places |
| 13 | **New webhook address on request** | An address that has leaked can only be replaced by making a new flow |
| 14 | **Faster recovery after a crash** | Runs that were waiting on a crashed worker can take up to an hour to continue |
| 15 | **Small things** | Copy buttons on installs without https; page totals for people who only see some flows; the canvas on phones |

## Later: ideas, not promises

- Backup and restore from the System page
- Keep flows in a Git repository, with changes reviewed like code
- Sign in with an existing account (single sign-on)
- Send alerts to Slack, Discord or Telegram as well as email and webhooks
- Compare two runs of the same flow side by side
- Install extra steps from a shared catalogue

## How this list is kept

- An item that ships leaves this list and gets a line in the changelog.
- New wishes go under **Later** until it is clear what they should do.
- Security problems do not belong here, as this file is public. Report them privately to the maintainer.
