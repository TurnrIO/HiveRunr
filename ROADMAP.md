# Roadmap

What comes next for HiveRunr, most important first. Work happens from the top of **Now** downwards; every item becomes one or more pull requests. The order may change when something urgent turns up.

What is already finished is in the [changelog](CHANGELOG.md).

## The goal

HiveRunr should be a tool you can install in ten minutes and then trust: a flow that says *succeeded* did what it should, a flow that did not says so and why, and every page explains itself.

## Now: a more complete product

| | What | Why |
|---|---|---|
| 1 | **Steps for working with data** | Edit fields, sort, remove duplicates, split and group lists, read JSON, XML, HTML and Markdown, hashes and encoding, answer a webhook. Now this takes a Python expression |
| 2 | **AI steps** | Claude, Gemini and local models with Ollama, and ready-made steps to sort text into groups and take fields out of it. Now there are only OpenAI and services that work the same way |
| 3 | **iCloud mail and calendar** | Read and send iCloud mail with an app-specific password, and list, add and change events |
| 4 | **Examples to learn from** | Small flows that run at once without an account, one idea each: Switch, sub-flows, errors, merge, approval, webhooks |
| 5 | **One kind of Python script** | "Python workflows" and "Scripts" do nearly the same and are managed in different places |
| 6 | **New webhook address on request** | An address that has leaked can only be replaced by making a new flow |
| 7 | **Faster recovery after a crash** | Runs that were waiting on a crashed worker can take up to an hour to continue |
| 8 | **PDF step** | It is ready, but a package it needs (Pillow) has a known problem, CVE-2026-137940. Add the package when a fixed version is out |
| 9 | **Small things** | Copy buttons on installs without https; page totals for people who only see some flows; the canvas on phones |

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
